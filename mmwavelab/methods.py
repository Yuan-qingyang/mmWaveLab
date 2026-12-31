"""Deterministic research baselines. Operations are bounded to one processing window."""
import numpy as np
from scipy import signal, linalg, interpolate

IQ = {"circle", "iqmean", "dacm", "exact_dacm", "pca", "ica", "weighted"}


def circle(z):
    z = np.asarray(z, complex)
    design = np.column_stack((2 * z.real, 2 * z.imag, np.ones(len(z))))
    fit, _, rank, _ = np.linalg.lstsq(design, abs(z) ** 2, rcond=None)
    if rank < 3:
        return None
    center = complex(fit[0], fit[1])
    radius = np.sqrt(max(0, fit[2] + abs(center) ** 2))
    return center, radius, float(np.std(abs(z - center)) / max(radius, 1e-15))


def iq_phase(kind, cube, params):
    z = cube if cube.ndim == 1 else cube[:, params["channel"], params["bin"]]
    if not np.iscomplexobj(z):
        raise ValueError("此算法需要原始 IQ 或复数距离谱")
    if kind in ("pca", "ica", "weighted"):
        if cube.ndim != 3:
            raise ValueError("融合需要多通道距离谱")
        data = cube[:, :, params["bin"]]
        x = np.unwrap(np.angle(data), axis=0)
        x = x - x.mean(axis=0)
        if kind == "weighted":
            weights = np.mean(abs(data), axis=0)
            return x @ (weights / max(weights.sum(), 1e-12))
        if len(x) < 3 or not np.any(x):
            return x[:, 0]
        eig, v = np.linalg.eigh(x.T @ x / len(x))
        y = x @ v[:, -1]
        if kind == "ica":
            take = eig > max(1e-12, eig[-1] * 1e-7)
            if take.any():
                white = x @ v[:, take] / np.sqrt(eig[take])
                w = np.ones(white.shape[1]) / np.sqrt(white.shape[1])
                for _ in range(80):
                    g = np.tanh(white @ w)
                    new = white.T @ g / len(g) - (1 - g * g).mean() * w
                    if np.linalg.norm(new) < 1e-10:
                        break
                    new /= np.linalg.norm(new)
                    done = abs(new @ w) > 1 - 1e-6
                    w = new
                    if done:
                        break
                y = white @ w
        anchor = x[:, params["channel"]]
        return y * (anchor @ y) / max(y @ y, 1e-15)
    if kind == "circle":
        fit = circle(z)
        return np.angle(z - fit[0] if fit else z)
    if kind == "iqmean":
        return np.angle(z - z.mean())
    cross = z[1:] * z[:-1].conj()
    d = np.angle(cross) if kind == "exact_dacm" else cross.imag / np.maximum(abs(z[:-1]) ** 2, 1e-16)
    return np.r_[np.angle(z[0]), np.angle(z[0]) + np.cumsum(d)]


def kalman(x, fs, ratio):
    y = x.copy()
    variance = 1.0
    for i in range(1, len(x)):
        variance += ratio
        gain = variance / (1 + variance)
        y[i] = y[i - 1] + gain * (x[i] - y[i - 1])
        variance *= 1 - gain
    return y


def wavelet(x, fs, strength):
    import pywt

    if len(x) < 16:
        return x
    coeff = pywt.wavedec(x.copy(), "db4", level=min(4, pywt.dwt_max_level(len(x), 8)))
    sigma = np.median(abs(coeff[-1])) / 0.6745
    threshold = strength * sigma * np.sqrt(2 * np.log(len(x)))
    if not threshold:
        return x
    return pywt.waverec([coeff[0]] + [pywt.threshold(c, threshold) for c in coeff[1:]], "db4")[: len(x)]


def ssa(x, fs, rank):
    if len(x) < 8:
        return x
    n = min(48, len(x) // 2)
    a = np.lib.stride_tricks.sliding_window_view(x, n).copy()
    _, v = np.linalg.eigh(a.T @ a)
    basis = v[:, -rank:]
    low = (a @ basis) @ basis.T
    y = np.zeros(len(x))
    for i, col in enumerate(low.T):
        y[i : i + len(col)] += col
    return y / np.convolve(np.ones(n), np.ones(len(a)))


def imfs(x, count=4):
    residual = x.copy()
    t = np.arange(len(x))
    for _ in range(count):
        h = residual.copy()
        for j in range(10):
            high = signal.find_peaks(h)[0]
            low = signal.find_peaks(-h)[0]
            if min(len(high), len(low)) < 2:
                break

            def envelope(idx):
                return interpolate.CubicSpline(
                    np.r_[0, idx, len(x) - 1], np.r_[h[idx[0]], h[idx], h[idx[-1]]], bc_type="natural"
                )(t)

            mean = (envelope(high) + envelope(low)) / 2
            h -= mean
            if np.linalg.norm(mean) < 0.04 * np.linalg.norm(h):
                break
        if min(len(high), len(low)) < 2:
            return
        yield h
        residual -= h


def emd(x, fs, component):
    modes = list(imfs(x, component))
    return modes[-1] if len(modes) == component else np.zeros_like(x)


def eemd(x, fs, component):
    rng = np.random.default_rng(41)
    series = []
    for _ in range(4):
        noise = rng.normal(size=len(x)) * 0.1 * x.std()
        series.extend(emd(x + s * noise, fs, component) for s in (-1, 1))
    return np.mean(series, axis=0)


def vmd(x, fs, component, penalty):
    # Three one-sided modes, zero dual step (noise-tolerant variant).
    if len(x) < 8:
        return x
    pad = len(x) // 2
    mirrored = np.pad(x, pad, mode="reflect")
    y = np.fft.rfft(mirrored)
    f = np.fft.rfftfreq(len(mirrored))
    modes = np.zeros((3, len(f)), complex)
    centers = np.array([0.25, 1.25, min(3.0, fs * 0.45)]) / fs
    for _ in range(80):
        old = modes.copy()
        for i in range(3):
            modes[i] = (y - modes.sum(axis=0) + modes[i]) / (1 + penalty * (f - centers[i]) ** 2)
            p = abs(modes[i]) ** 2
            if p.sum() > 0:
                centers[i] = p @ f / p.sum()
        if np.linalg.norm(modes - old) < 1e-5 * (np.linalg.norm(modes) + 1e-12):
            break
    return np.fft.irfft(modes[np.argsort(centers)[component - 1]], len(mirrored))[pad : pad + len(x)]


def harmonics(x, fs, order):
    from .evaluation import estimate

    if len(x) < fs * 8:
        return x
    rate = estimate(x, fs, "br")
    if rate is None:
        return x
    phase = 2 * np.pi * rate / 60 * np.arange(len(x)) / fs
    design = np.column_stack(
        [fn(k * phase) for k in range(2, order + 1) if k * rate / 60 < fs / 2 for fn in (np.sin, np.cos)]
    )
    return x - design @ np.linalg.lstsq(design, x, rcond=None)[0]


def rate(x, fs, kind, method):
    from .evaluation import BANDS

    if len(x) < 12 or not np.ptp(x):
        return None
    y = signal.detrend(x)
    lo, hi = BANDS[kind]
    f = np.linspace(lo, hi, 301)
    if method == "welch":
        freq, p = signal.welch(y, fs, nperseg=min(len(x), int(fs * 12)), nfft=4096)
        power = np.interp(f, freq, p)
    elif method == "czt":
        power = abs(signal.zoom_fft(y * np.hanning(len(x)), [lo, hi], len(f), fs=fs, endpoint=True)) ** 2
    elif method == "ar":
        ac = signal.correlate(y, y)[len(y) - 1 :][: min(25, len(y) // 3)]
        if ac[0] <= 0:
            return None
        ac[0] *= 1.00001
        coeff = linalg.solve_toeplitz(ac[:-1], -ac[1:])
        power = abs(signal.freqz([1], np.r_[1, coeff], worN=f, fs=fs)[1]) ** 2
    else:
        n = min(48, len(x) // 3)
        a = np.lib.stride_tricks.sliding_window_view(y, n)
        _, v = np.linalg.eigh(a.T @ a)
        steer = np.exp(2j * np.pi * np.outer(f, np.arange(n)) / fs)
        power = 1 / np.maximum(1e-12, (abs(steer @ v[:, :-2]) ** 2).sum(axis=1))
    idx = int(np.argmax(power))
    if power[idx] <= 0 or not np.isfinite(power[idx]) or idx in (0, len(f) - 1):
        return None
    return float(60 * f[idx])


def register(api):
    for key, name in zip(
        ("circle", "iqmean", "dacm", "exact_dacm", "pca", "ica", "weighted"),
        ("IQ 圆拟合校正", "IQ 去均值", "差分交乘 DACM", "相邻复相角累积", "PCA 通道融合", "ICA 单分量融合", "幅度加权融合"),
    ):
        api.algorithm(key, name, lambda x, fs: x, glyph="radar")
    api.algorithm("kalman", "标量 Kalman", kalman, {"ratio": ("过程噪声 / 观测噪声", 0.1, 0.01, 5.0, 0.01)})
    api.algorithm("wavelet", "小波软阈值", wavelet, {"strength": ("阈值倍数", 1.0, 0.1, 3.0, 0.1)})
    api.algorithm("ssa", "奇异谱分析 SSA", ssa, {"rank": ("保留秩", 4, 1, 12, 1)})
    for key, fn in (("emd", emd), ("eemd", eemd)):
        api.algorithm(key, key.upper() + " 分解", fn, {"component": ("IMF 序号", 1, 1, 5, 1)})
    api.algorithm(
        "vmd",
        "VMD 三模态",
        vmd,
        {"component": ("分量序号", 2, 1, 3, 1), "penalty": ("带宽惩罚", 2000, 100, 10000, 100)},
    )
    api.algorithm("harmonics", "呼吸谐波回归", harmonics, {"order": ("最高倍频", 3, 2, 5, 1)})
    for key, name in (("welch", "Welch"), ("ar", "自回归 AR"), ("music", "MUSIC 单频"), ("czt", "CZT 局部频谱")):
        api.estimator(key, name, lambda x, fs, kind, k=key: rate(x, fs, kind, k))
