"""Local Markdown reports, no filenames or user-provided titles."""
from . import __version__
from .evaluation import summary
from .diagnostics import paired, detail


def fmt(v):
    return "—" if v is None else f"{v:.3f}"


def report(path, rows, targets, fs, step):
    lines = [
        f"# mmWaveLab {__version__} · A/B 评估",
        "",
        f"采样率 {fs:g} Hz，窗长 {rows[0].end_s:.4g} 秒，步长 {round(step*fs)/fs:.4g} 秒。速率单位为次/min。",
        "",
        "| 观测 | 节点 | 目标 | 估计器 | 参考 | 有效 / 总窗 | 覆盖率 | MAE | RMSE |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for j, t in enumerate(targets):
        part = rows[j::2]
        n, mae, rmse = summary(part)
        r = part[0]
        lines.append(
            f"| {r.pin} | {r.node} | {t.kind} | {t.method} | {t.slot} | {n}/{len(part)} | {n/len(part):.1%} | {fmt(mae)} | {fmt(rmse)} |"
        )
    lines += [
        "",
        "## 误差诊断",
        "",
        "| 观测 | 平均偏差 | 绝对误差 P95 | 最大绝对误差 | 最差窗起点 / s | 缺估计 | 无参考值 |",
        "|---|---|---|---|---|---|---|",
    ]
    for j in range(2):
        d = detail(rows[j::2])
        lines.append(
            f"| {'AB'[j]} | {fmt(d.bias)} | {fmt(d.p95)} | {fmt(d.worst)} | {fmt(d.worst_start)} | {d.no_estimate} | {d.no_reference} |"
        )
    match = paired(rows, targets)
    if match:
        lines += ["", match.describe(), "", "仅比较相同目标、同一参考和共同有效的窗口。重叠窗并非独立样本。"]
    lines += [
        "",
        "误差为估计减参考，缺失不计分。谐波为候选倍数。耗时为同一窗口两路合计。仅供研究。",
        "",
        "| 区间 / s | 观测 | 估计 | 参考 | 误差 | 谐波 | 耗时 / ms |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r.start_s:.3f} – {r.end_s:.3f} | {r.pin} | {fmt(r.estimate)} | {fmt(r.reference)} | {fmt(r.error)} | {r.harmonic or '—'} | {r.elapsed_ms:.2f} |"
        )
    with open(path, "x", encoding="utf8") as file:
        file.write("\n".join(lines) + "\n")
