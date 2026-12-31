"""Local reference data. Keep native samples and distinguish events from waveforms."""
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .imports import array_data, variables


class EmptyTrack(ValueError):
    """No usable values remain after validation."""


TYPES = {
    "resp": ("呼吸波形", "counts"),
    "ecg": ("ECG 心电", "mV"),
    "ppg": ("PPG 脉搏波", "a.u."),
    "hr": ("心率", "bpm"),
    "br": ("呼吸率", "次/min"),
    "pr": ("脉率", "bpm"),
    "spo2": ("SpO₂", "%"),
    "ibi": ("心搏间期", "ms"),
    "motion": ("体动", "g"),
    "other": ("其他信号", "a.u."),
}


def vector(x):
    x = np.asarray(x)
    if x.dtype.kind not in "iuf" or x.squeeze().ndim > 1 or not x.size:
        raise ValueError("请选择一维实数列")
    return x.reshape(-1).astype(float)


@dataclass
class Track:
    kind: str
    time: np.ndarray
    values: np.ndarray
    unit: str = ""
    origin: str = ""
    offset: float = 0.0
    ppm: float = 0.0
    limits: tuple | None = None
    paths: tuple = ()
    demo: bool = False
    valid: np.ndarray = field(init=False)
    step: float = field(init=False)

    def __post_init__(self):
        self.time = vector(self.time)
        self.values = vector(self.values)
        if not self.unit:
            self.unit = TYPES[self.kind][1]
        dt = np.diff(self.time)
        if len(self.time) != len(self.values) or not np.isfinite(self.time).all() or np.any(dt <= 0):
            raise ValueError("时间必须有限、严格递增且与信号等长")
        self.step = float(np.median(dt)) if len(dt) else 0.0
        self.valid = np.isfinite(self.values)
        if self.kind in ("hr", "br", "pr", "ibi", "spo2"):
            self.valid &= self.values > 0
        if self.kind == "spo2":
            self.valid &= self.values <= 100
        if self.limits:
            self.valid &= (self.values >= self.limits[0]) & (self.values <= self.limits[1])
        if not self.valid.any():
            raise EmptyTrack("该通道没有有效样本")

    @property
    def title(self):
        return ("模拟 · " if self.demo else "") + TYPES[self.kind][0]

    @property
    def factor(self):
        return 1 + self.ppm * 1e-6

    def radar_time(self, t):
        return self.offset + t * self.factor

    def window(self, start, stop):
        # Search on the original axis, without resampling the entire recording.
        bounds = (np.array([start, stop]) - self.offset) / self.factor
        left = np.searchsorted(self.time, bounds[0] - 1e-9)
        right = np.searchsorted(self.time, bounds[1] + 1e-9, side="right")
        sl = slice(left, right)
        return self.radar_time(self.time[sl]), self.values[sl], self.valid[sl]

    def nearest(self, t):
        raw = (t - self.offset) / self.factor
        if raw < self.time[0] - 1e-9 or raw > self.time[-1] + 1e-9:
            return None
        k = int(np.searchsorted(self.time, raw))
        j = min((max(0, k - 1), min(k, len(self.time) - 1)), key=lambda i: abs(self.time[i] - raw))
        tolerance = 0.05 if self.kind == "ibi" else self.step * 0.5
        if not self.valid[j] or abs(self.time[j] - raw) > tolerance + 1e-9:
            return None
        return self.values[j]

    def segments(self, start, stop):
        t, x, valid = self.window(start, stop)
        indices = np.flatnonzero(valid)
        if not len(indices):
            return
        breaks = (np.diff(indices) != 1) | (np.diff(t[indices]) > 1.5 * self.step * self.factor)
        for part in np.split(indices, np.flatnonzero(breaks) + 1):
            yield t[part], x[part]


def table_names(path):
    path = Path(path)
    if path.suffix.lower() in (".csv", ".tsv"):
        return list(pd.read_csv(path, sep="\t" if path.suffix.lower() == ".tsv" else ",", nrows=0))
    if path.suffix.lower() == ".npy":
        return ["array"]
    return variables(path)


def read_table(path, kind, column, clock=None, mode="秒", hz=100.0, unit=""):
    path = Path(path)
    origin = ""
    if path.suffix.lower() in (".csv", ".tsv"):
        table = pd.read_csv(
            path,
            sep="\t" if path.suffix.lower() == ".tsv" else ",",
            usecols=[column, clock] if clock else [column],
        )
        values = pd.to_numeric(table[column], errors="coerce").to_numpy()
        stamp = table[clock] if clock else None
    else:
        values = array_data(path, column)
        stamp = array_data(path, clock) if clock else None
    x = vector(values)
    if not clock:
        if not np.isfinite(hz) or hz <= 0:
            raise ValueError("采样率须为正")
        t = np.arange(len(x)) / hz
    elif column == clock:
        raise ValueError("信号和时间不能选同一列")
    elif mode == "ISO 8601":
        if not isinstance(stamp, pd.Series) or stamp.dtype.kind not in "OUS":
            raise ValueError("ISO 时间需使用 CSV 或 TSV 文本列")
        stamps = pd.to_datetime(stamp, format="ISO8601", errors="raise")
        if stamps.isna().any() or not pd.api.types.is_datetime64_any_dtype(stamps):
            raise ValueError("时间缺失或时区不一致")
        origin = stamps.iloc[0].isoformat()
        t = (stamps - stamps.iloc[0]).dt.total_seconds().to_numpy()
    else:
        raw = vector(stamp)
        origin = f"{raw[0]:.16g} {mode}"
        t = (raw - raw[0]) * {"秒": 1, "毫秒": 0.001, "微秒": 0.000001}[mode]
    return Track(kind, t, x, unit, origin, paths=(path,))


def bioharness(path):
    """Pair General and BR_RR by prefix. Device timestamps have no zone."""
    path = Path(path)
    suffix = next((s for s in ("_General.csv", "_BR_RR.csv") if path.name.endswith(s)), None)
    if not suffix:
        raise ValueError("请选择 *_General.csv 或 *_BR_RR.csv")
    prefix = path.name[: -len(suffix)]
    g, r = [path.with_name(prefix + "_" + s + ".csv") for s in ("General", "BR_RR")]
    if not g.exists() or not r.exists():
        raise ValueError("需要同一目录下同一前缀的 General 和 BR_RR 两个文件")
    a, b = pd.read_csv(g), pd.read_csv(r)

    def stamps(table):
        return pd.to_datetime(table["Timestamp"], format="%d/%m/%Y %H:%M:%S.%f")

    start = stamps(a).iloc[0]
    t = (stamps(a) - start).dt.total_seconds().to_numpy()
    tr = (stamps(b) - start).dt.total_seconds().to_numpy()
    out = {}

    def put(kind, t, x, limits=None):
        try:
            out[kind] = Track(kind, t, x, origin=start.isoformat(), limits=limits, paths=(g, r))
        except EmptyTrack:
            pass

    put("hr", t, a.HR, (25, 240))
    put("br", t, a.BR, (4, 70))
    put("resp", tr, b.BR)
    if "Activity" in a:
        put("motion", t, a.Activity)
    rr = b.RtoR.to_numpy(dtype=float)
    # Repeated reports hold one interval. Preserve polarity until edge detection.
    idx = (
        np.flatnonzero(
            (np.sign(rr[1:]) != np.sign(rr[:-1]))
            & (rr[1:] != 0)
            & np.isfinite(rr[1:])
            & np.isfinite(rr[:-1])
            & (np.diff(tr) <= 0.084)
        )
        + 1
    )
    if idx.size:
        put("ibi", tr[idx], abs(rr[idx]) * 1000, (250, 2400))
    return out


def demonstration():
    t = np.arange(7500) / 100
    resp = np.sin(2 * np.pi * 0.27 * t)
    phi = 2 * np.pi * 1.26 * (t - 0.14)
    ppg = np.sin(phi) - 0.38 * np.sin(2 * phi) + 0.12 * resp
    ppg[(t >= 7.5) & (t < 8.2)] = np.nan
    return [Track("resp", t, resp, "a.u.", demo=True), Track("ppg", t, ppg, demo=True)]
