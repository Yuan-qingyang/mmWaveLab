"""Subject-level selection and descriptive agreement analysis for fixed A/B pipelines."""
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass
import csv, json
import numpy as np
from scipy import stats
from .recording import Recording
from .imports import Capture, Profile
from .events import read_events
from .reference import read_table, Track
from .evaluation import evaluate, Target
from .pipeline import Pipeline


@dataclass(frozen=True)
class Record:
    subject: str
    radar: Path | None
    reference: Path | None
    profile: Path | None = None
    events: Path | None = None
    scene: str = ""
    posture: str = ""
    distance_m: str = ""
    angle_deg: str = ""
    split: str = "dev"
    offset: float = 0
    ppm: float = 0


def manifest(path):
    path = Path(path)
    records = []
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):

            def resolve(key):
                item = (row.get(key) or "").strip()
                return (path.parent / item).resolve(strict=True) if item else None

            radar = resolve("radar")
            ref = resolve("reference")
            subject = row["subject"].strip()
            if not radar or not ref or not subject or radar in seen:
                raise ValueError("须提供匿名编号、雷达文件和参考文件，雷达文件不可重复")
            seen.add(radar)
            r = Record(
                subject,
                radar,
                ref,
                resolve("profile"),
                resolve("events"),
                *(row.get(k, "") for k in ("scene", "posture", "distance_m", "angle_deg")),
                row.get("split") or "dev",
                float(row.get("offset") or 0),
                float(row.get("ppm") or 0),
            )
            if (
                r.split not in ("dev", "test")
                or not np.isfinite(r.offset)
                or not -50000 <= r.ppm <= 50000
            ):
                raise ValueError("检查 split、offset、ppm")
            records.append(r)
    return records


def folds(records, mode, k):
    groups = {r.subject for r in records}
    test = {r.subject for r in records if r.split == "test"}
    dev = {r.subject for r in records if r.split == "dev"}
    if dev & test:
        raise ValueError("同一被试不能同时用于开发和测试")
    if mode == "holdout":
        if not test or not dev:
            raise ValueError("独立测试需要 split=dev 与 test")
        return [(sorted(dev), sorted(test))]
    if test:
        raise ValueError("清单含保留测试集，请选择独立测试，或仅载入开发集")
    if mode == "loso":
        k = len(groups)
    if not 2 <= k <= len(groups):
        raise ValueError("独立被试数须不少于折数且至少两人")
    return [(sorted(groups - set(ids)), ids.tolist()) for ids in np.array_split(sorted(groups), k)]


def synthetic(index):
    fs = 20
    t = np.arange(900) / fs
    br = 0.19 + 0.02 * index
    hr = 1.01 + 0.067 * index
    rng = np.random.default_rng(index)
    phase = (
        2.2 * np.sin(2 * np.pi * br * t)
        + 0.17 * np.sin(2 * np.pi * hr * t)
        + 0.026 * rng.standard_normal(len(t))
    )
    src = Recording(None, "numpy")
    src.count = len(t)
    src.reader = lambda i: np.full((12, 20), np.exp(1j * phase[i]))
    return src, {"br": 60 * br, "hr": 60 * hr}


def observations(records, pipe, pins, kind, methods, window, step, cancel, progress):
    data = []
    for i, rec in enumerate(records):
        if cancel():
            return []
        if rec.radar is None:
            src, truth = synthetic(i)
            track = Track(kind, np.arange(46), np.full(46, truth[kind]))
        else:
            capture = Capture([rec.radar], Profile.load(rec.profile) if rec.profile else Profile())
            if capture.tail:
                raise ValueError(f"第 {i+1} 条记录存在不完整帧")
            src = Recording(capture)
            if rec.events:
                src.events = read_events(rec.events, src)
            track = read_table(rec.reference, kind, kind, "time_s")
            track.offset, track.ppm = rec.offset, rec.ppm
        pipe.check_rate(src.hz)
        targets = [Target(kind, track, slot="reference", method=m) for m in methods]
        rows = evaluate(
            src,
            pipe,
            pins,
            targets,
            window,
            step,
            cancel,
            lambda j, n: progress(i + 1, len(records), j, n),
        )
        for a, b in zip(rows[::2], rows[1::2]):
            data.append(
                (
                    rec.subject,
                    i + 1,
                    rec.scene,
                    rec.posture,
                    rec.distance_m,
                    rec.angle_deg,
                    a.start_s,
                    a.end_s,
                    a.reference,
                    a.estimate,
                    b.estimate,
                )
            )
    return data


def metrics(samples):
    data = np.asarray(samples, float)
    y, p = data.T
    diff = p - y
    bias = diff.mean()
    width = 1.96 * diff.std(ddof=1) if len(y) > 1 else np.nan
    ok = len(y) > 1 and np.ptp(y) > 0 and np.ptp(p) > 0
    return [
        len(y),
        abs(diff).mean(),
        np.sqrt(np.mean(diff**2)),
        bias,
        bias - width,
        bias + width,
        np.corrcoef(y, p)[0, 1] if ok else np.nan,
        stats.spearmanr(y, p)[0] if ok else np.nan,
    ]


def compare(records, data, partitions):
    shared = defaultdict(list)
    total = defaultdict(int)
    coverage = defaultdict(lambda: [0, 0])
    for row in data:
        subject = row[0]
        total[subject] += 1
        y, a, b = row[-3:]
        for j, value in enumerate((a, b)):
            coverage[subject][j] += int(y is not None and value is not None)
        if None not in (y, a, b):
            shared[subject].append((y, a, b))
    by_subject = {}
    for s in sorted({r.subject for r in records}):
        if not shared[s]:
            raise ValueError(f"被试 {s} 没有共同有效窗，请检查输入、时钟与目标")
        y, a, b = np.asarray(shared[s]).T
        by_subject[s] = [np.abs(y - a).mean(), np.abs(y - b).mean()]
    decisions = []
    samples = []
    subjects = []
    for fold, (train, test) in enumerate(partitions, 1):
        if set(train) & set(test):
            raise ValueError("被试分组重叠")
        train_mae = np.mean([by_subject[s] for s in train], axis=0)
        chosen = int(np.argmin(train_mae))
        for s in test:
            a, b = by_subject[s]
            subjects.append(
                [
                    s,
                    fold,
                    total[s],
                    *coverage[s],
                    len(shared[s]),
                    a,
                    b,
                    "AB"[chosen],
                    by_subject[s][chosen],
                ]
            )
            samples.extend([[s, y, x, z, (x, z)[chosen]] for y, x, z in shared[s]])
        decisions.append(
            [
                fold,
                ",".join(train),
                ",".join(test),
                *train_mae,
                "AB"[chosen],
                np.mean([by_subject[s][chosen] for s in test]),
            ]
        )
    if not subjects:
        raise ValueError("无可评估被试")
    errors = np.asarray([[r[6], r[7], r[9]] for r in subjects])
    delta = errors[:, 1] - errors[:, 0]
    lo = hi = pvalue = None
    if len(delta) > 1:
        rng = np.random.default_rng(42)
        means = [rng.choice(delta, len(delta), replace=True).mean() for _ in range(2000)]
        lo, hi = np.percentile(means, [2.5, 97.5])
        pvalue = float(stats.wilcoxon(delta).pvalue) if np.any(delta) else 1.0
    summary = [
        [label, float(errors[:, j].mean()), *metrics([(r[1], r[j + 2]) for r in samples])]
        for j, label in enumerate(["A", "B", "Selected"])
    ]
    return {
        "subjects": subjects,
        "folds": decisions,
        "samples": samples,
        "scores": summary,
        "contrast": [[len(delta), delta.mean(), lo, hi, pvalue]],
        "windows": data,
    }


HEADERS = {
    "subjects": "subject fold windows valid_A valid_B common mae_A mae_B selected mae_selected",
    "folds": "fold train_subjects test_subjects train_A train_B selected test_macro_mae",
    "samples": "subject reference A B selected",
    "scores": "method macro_MAE n_windows MAE RMSE bias LoA_low LoA_high Pearson Spearman",
    "contrast": "subjects mean_B_minus_A bootstrap_low bootstrap_high Wilcoxon_p",
    "windows": "subject record scene posture distance_m angle_deg start_s stop_s reference A B",
}


def plots(result):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = Figure(figsize=(11, 6.1), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(2, 3).ravel()
    y, a, b, selected = np.array([r[1:] for r in result["samples"]]).T
    palette = ["#00796f", "#ba492e"]
    for pred, name, color in zip((a, b), "AB", palette):
        d = pred - y
        axes[0].scatter(y, pred, s=10, color=color, alpha=0.6, label=name)
        axes[1].scatter((y + pred) / 2, d, s=9, color=color, alpha=0.55)
        for sign in (0, -1, 1):
            if sign and len(y) < 2:
                continue
            axes[1].axhline(
                d.mean() + (sign * 1.96 * d.std(ddof=1) if sign else 0),
                lw=1,
                ls="--" if sign else "-",
                color=color,
            )
        axes[2].step(np.sort(abs(d)), np.arange(1, len(d) + 1) / len(d), where="post", color=color)
        axes[5].plot(np.arange(11), [np.mean(abs(d) <= v) for v in range(11)], "o-", ms=3, color=color)
    axes[0].legend()
    axes[0].plot([min(y), max(y)], [min(y), max(y)], ":", color="gray")
    subj = np.array([r[6:8] for r in result["subjects"]])
    axes[3].boxplot(subj)
    for j, v in enumerate(subj.T, 1):
        if np.ptp(v) > 0:
            axes[4].violinplot(v, [j], showmeans=True)
        axes[4].scatter(np.full(len(v), j), v, color=palette[j - 1], s=14)
    for ax in axes[3:5]:
        ax.set_xticks([1, 2], ["A", "B"])
    for ax, title, x, ylabel in zip(
        axes,
        [
            "Agreement",
            "Bland–Altman",
            "Empirical CDF",
            "Subject MAE",
            "Subject distribution",
            "Success rate",
        ],
        ["Reference", "Mean", "Absolute error", "Method", "Method", "Tolerance"],
        ["Estimate", "Estimate − reference", "Fraction", "MAE", "MAE", "Fraction"],
    ):
        ax.set(title=title, xlabel=x, ylabel=ylabel)
        ax.grid(alpha=0.2)
        ax.tick_params(labelsize=8)
    return fig


def export(folder, result, fig, config):
    from openpyxl import Workbook
    from .figures import render

    folder = Path(folder)
    folder.mkdir()
    book = Workbook(write_only=True)

    def cell(v):
        if isinstance(v, (float, np.floating)) and not np.isfinite(v):
            return None
        if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + v
        return v

    for name, header in HEADERS.items():
        sheet = book.create_sheet(name)
        with (folder / (name + ".csv")).open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            sheet.append(header.split())
            writer.writerow(header.split())
            for row in result[name]:
                values = [cell(v) for v in row]
                sheet.append(values)
                writer.writerow(values)
    book.save(folder / "results.xlsx")
    (folder / "settings.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf8"
    )
    for fmt in ("pdf", "svg"):
        (folder / ("statistics." + fmt)).write_bytes(render(fig, fmt, 200))
    with (folder / "scores.tex").open("x", encoding="utf8") as f:
        print(r"\begin{tabular}{lrrrr}", file=f)
        print(r"Method & Macro MAE & MAE & RMSE & Bias \\", file=f)
        for row in result["scores"]:
            print(row[0] + " & " + " & ".join(f"{row[j]:.3f}" for j in (1, 3, 4, 5)) + r" \\", file=f)
        print(r"\end{tabular}", file=f)
