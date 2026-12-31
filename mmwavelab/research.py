"""Experiment engine. All edits are made on independent pipeline snapshots."""
from itertools import product
import numpy as np
from scipy import signal
from .pipeline import Pipeline, OPS
from .evaluation import BANDS
from .events import blocked

MODES = ["参数扫描", "消融实验", "距离单元", "时频分析", "论文绘图"]
WINDOW = "window_s"


def ancestors(pipe, pin):
    ids = []
    while pin:
        ids.append(pin)
        pin = pipe.nodes[pin].parent
    return ids[::-1]


def values(text):
    nums = list(dict.fromkeys(float(v) for v in text.replace("，", ",").split(",")))
    if not 1 <= len(nums) <= 20 or not np.isfinite(nums).all():
        raise ValueError("每个轴支持 1–20 个有限数值")
    return nums


def variant(pipe, change):
    p = Pipeline(pipe.export())
    for key, v in change.items():
        if key == WINDOW:
            continue
        if key == "off":
            p.nodes[v].enabled = False
            continue
        i, name = key.split(".", 1)
        n = p.nodes[int(i)]
        if type(OPS[n.kind][2][name][1]) is int:
            if int(v) != v:
                raise ValueError(f"{key} 需要整数")
            v = int(v)
        n.params[name] = v
    p.validate()
    return p


def variants(pipe, pin, cfg, single):
    mode = cfg["mode"]
    ids = ancestors(pipe, pin)
    if mode == 1:
        changes = [{"off": i} for i in ids if i != 1 and pipe.nodes[i].enabled]
    elif mode == 2:
        if single:
            raise ValueError("单通道相位 / IQ 没有距离维度，请载入 ADC 或距离谱")
        changes = [{"1.bin": i} for i in range(20)]
    else:
        x, y = cfg["x"], cfg["y"]
        if x == y:
            raise ValueError("横轴与纵轴请选不同参数")
        allowed = {
            f"{i}.{key}"
            for i in ids
            if pipe.nodes[i].enabled and not (single and i == 1)
            for key in pipe.nodes[i].params
        }
        if not {x, y} <= allowed | {WINDOW}:
            raise ValueError("参数不属于当前观测支路")
        changes = [{x: a, y: b} for b, a in product(values(cfg["ys"]), values(cfg["xs"]))]
    if not changes:
        raise ValueError("所选观测上游没有可消融的已启用节点")
    return [{}] + changes


def concentration(x, fs, kind):
    # Fraction of band power within one native frequency bin of its largest peak.
    freq, power = signal.periodogram(x, fs, window="hann", detrend="linear")
    lo, hi = BANDS[kind]
    band = power[(freq >= lo) & (freq <= hi)]
    if len(band) < 4 or not band.sum() > 0:
        return None
    k = int(band.argmax())
    return float(band[max(0, k - 1) : k + 2].sum() / band.sum())


def run_trials(src, pipe, pin, target, cfg, cancel, progress):
    if src.paths and target.synthetic:
        raise ValueError("文件输入不可使用合成真值")
    fs = src.hz
    changes = variants(pipe, pin, cfg, src.single)
    plans = []
    for ch in changes:
        seconds = ch.get(WINDOW, cfg["window"])
        if not 5 <= seconds <= 30:
            raise ValueError("窗长须在 5–30 秒内")
        p = variant(pipe, ch)
        p.check_rate(fs)
        plans.append((p, round(seconds * fs)))
    width = max(n for p, n in plans)
    hop = round(cfg["step"] * fs)
    if width > src.count or hop < 1:
        raise ValueError("记录不足最长评估窗，或步长无效")
    ends = range(width - 1, src.count, hop)
    # Keep only current-window outputs. Statistics grow with variants, not duration.
    stats = np.zeros((len(plans), 9))
    kept = 0
    for j, end in enumerate(ends):
        if cancel():
            return
        if blocked(src.events, (end + 1 - width) / fs, (end + 1) / fs):
            continue
        kept += 1
        result = src.run(pipe, end, cfg["window"], cancel, clean=True)
        if not result:
            return
        base, cube = result[:2]
        refs = {}
        base_err = None
        for k, (p, n) in enumerate(plans):
            if cancel():
                return
            if n not in refs:
                refs[n] = target.rate((end + 1 - n) / fs, (end + 1) / fs)
            ref = refs[n]
            x = (base if k == 0 else p.evaluate(cube, fs=fs))[pin][-n:]
            rate = target.predict(x, fs)
            q = concentration(x, fs, target.kind)
            s = stats[k]
            if q is not None:
                s[0] += q
                s[1] += 1
            if rate is not None:
                s[2] += 1
            if rate is not None and ref is not None:
                err = abs(rate - ref)
                s[3] += 1
                s[4] += err
                s[5] += err**2
                if k == 0:
                    base_err = err
                if base_err is not None and n == plans[0][1]:
                    s[6] += err - base_err
                    s[7] += 1
            if not src.single:
                channel, idx = (p.nodes[1].params[key] for key in ("channel", "bin"))
                s[8] += abs(cube[-1, channel, idx])
        progress(j + 1, len(ends))
    if not kept:
        raise ValueError("所有窗口均与排除区间重叠")
    rows = []
    for ch, (_, n), s in zip(changes, plans, stats):
        rows.append(
            dict(
                change=ch,
                seconds=n / fs,
                windows=kept,
                estimated=int(s[2]),
                paired=int(s[3]),
                mae=float(s[4] / s[3]) if s[3] else None,
                rmse=float(np.sqrt(s[5] / s[3])) if s[3] else None,
                delta=float(s[6] / s[7]) if s[7] else None,
                common=int(s[7]),
                focus=float(s[0] / s[1]) if s[1] else None,
                magnitude=float(s[8] / kept) if not src.single else None,
            )
        )
    return rows


def transform(x, fs, method, kind, seconds, start):
    import pywt

    lo, hi = BANDS[kind]
    x = signal.detrend(np.asarray(x, dtype=float))
    if method in ("HHT", "SST"):
        from .methods import imfs

        f = np.linspace(lo, hi, 96)
        if method == "HHT":
            modes = list(imfs(x))
            if not modes:
                raise ValueError("未检测到可用 IMF")
            z = signal.hilbert(np.asarray(modes))
            t = np.arange(len(x)) / fs
        else:
            n = round(fs * seconds)
            if len(x) < n + 2:
                raise ValueError("重分配需要至少一个分析窗和两帧额外样本")
            if (len(x) - n + 1) * (n // 2 + 1) > 4_000_000:
                raise ValueError("请缩短重分配分析段")
            bins, t, z = signal.stft(x, fs, nperseg=n, noverlap=n - 1, boundary=None, padded=False)
            z = z[(bins >= max(0, lo - 2 / seconds)) & (bins <= hi + 2 / seconds)]
        freq = np.angle(z[:, 1:] * z[:, :-1].conj()) * fs / (2 * np.pi)
        t = (t[1:] + t[:-1]) / 2
        power = np.zeros((len(f), len(t)))
        rows, cols = np.nonzero((freq >= lo) & (freq <= hi))
        bins = np.rint((freq[rows, cols] - lo) / (hi - lo) * (len(f) - 1)).astype(int)
        np.add.at(power, (bins, cols), abs(z[rows, cols]) ** 2)
    elif method == "STFT":
        n = round(fs * seconds)
        if n > len(x):
            raise ValueError("分析段短于 STFT 窗，请加长分析段或减小窗长")
        f, t, z = signal.stft(
            x,
            fs,
            nperseg=n,
            noverlap=n - max(1, round(fs * 0.25)),
            nfft=max(n, round(fs * 100)),
            boundary=None,
            padded=False,
        )
        mask = (f >= lo) & (f <= hi)
        f, power = f[mask], abs(z[mask]) ** 2
    else:
        f = np.linspace(lo, hi, 96)
        scales = pywt.frequency2scale("cmor1.5-1.0", f / fs)
        z, _ = pywt.cwt(x, scales, "cmor1.5-1.0", sampling_period=1 / fs, method="fft")
        power = abs(z) ** 2 / scales[:, None]
        t = np.arange(len(x)) / fs
    peak = power.max(axis=0)
    ridge = f[power.argmax(axis=0)].copy()
    ridge[peak <= max(1e-20, peak.max() * 1e-6)] = np.nan
    db = 10 * np.log10(np.maximum(power / max(1e-20, power.max()), 1e-6))
    return t + start, f, db, ridge


def analyze(src, pipe, pins, target, cfg, cancel, progress):
    pipe.check_rate(src.hz)
    pin = pins[cfg["pin"]]
    if cfg["mode"] < 3:
        rows = run_trials(src, pipe, pin, target, cfg, cancel, progress)
        if not rows or cancel():
            return
        return {"rows": rows}
    pos = cfg["pos"]
    result = src.run(pipe, pos, cfg["window"], cancel)
    if not result:
        return
    n = min(len(result[1]), round(src.hz * cfg["window"]))
    if n < round(src.hz * 2):
        raise ValueError("请将播放位置移至至少 2 秒后")
    start = (pos + 1 - n) / src.hz
    if cfg["mode"] == 3:
        t, f, z, r = transform(
            result[0][pin][-n:], src.hz, cfg["method"], target.kind, cfg["segment"], start
        )
        return dict(t=t, f=f, z=z, ridge=r)
    return dict(t=start + np.arange(n) / src.hz, signals=[result[0][i][-n:] for i in pins])
