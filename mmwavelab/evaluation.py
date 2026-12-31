"""Sliding-window spectral baseline. No fitting to reference labels."""
from dataclasses import dataclass, astuple
import csv
from time import perf_counter

import numpy as np
from scipy.signal import detrend, find_peaks
from .reference import Track
from .events import blocked
from .plugins import ESTIMATORS

BANDS = {"br": (0.1, 0.5), "hr": (0.8, 2.0)}


def estimate(x, fs, kind):
    x = np.asarray(x, dtype=float)
    if not np.isfinite(x).all() or len(x) < 5 or np.ptp(x) == 0:
        return None
    y = detrend(x)
    if np.linalg.norm(y) <= 1e-10 * np.linalg.norm(x):
        return None
    n = 1 << (8 * len(y) - 1).bit_length()
    power = abs(np.fft.rfft(y * np.hanning(len(y)), n)) ** 2
    lo, hi = BANDS[kind]
    peaks = find_peaks(power)[0]
    peaks = peaks[power[peaks] >= power.max() * 0.001]
    candidates = []
    for k in peaks:
        a, b, c = power[k - 1 : k + 2]
        f = (k + 0.5 * (a - c) / (a - 2 * b + c)) * fs / n
        if lo - 1e-4 <= f <= hi + 1e-4:
            candidates.append((b, f))
    return 60 * max(candidates)[1] if candidates else None


def reference_rate(track, start, stop):
    # One nearest observation per second. Missing seconds do not gain weight.
    values = [track.nearest(t) for t in np.arange(start + 0.5, stop, 1)]
    valid = [v for v in values if v is not None]
    if not values or len(valid) < 0.8 * len(values):
        return None
    return float(np.median(valid))


@dataclass(frozen=True)
class Target:
    kind: str
    track: Track | None = None
    synthetic: bool = False
    slot: str = ""
    method: str = "spectrum"

    def predict(self, x, fs):
        if self.method == "spectrum":
            return estimate(x, fs, self.kind)
        sample = np.array(x, dtype=float, copy=True)
        sample.setflags(write=False)
        v = ESTIMATORS[self.method][1](sample, fs, self.kind)
        if v is None:
            return None
        if (
            isinstance(v, (bool, np.bool_))
            or not isinstance(v, (float, int, np.floating, np.integer))
            or not np.isfinite(v)
            or not 0 < v < fs * 30
        ):
            raise ValueError("估计器应返回正的有限速率或 None")
        return float(v)

    def rate(self, start, stop):
        if self.track is not None:
            if self.track.kind not in (("hr", "pr") if self.kind == "hr" else ("br",)):
                raise ValueError("参考类型不匹配")
            return reference_rate(self.track, start, stop)
        if self.synthetic:
            return {"br": 16.2, "hr": 75.6}[self.kind]


@dataclass
class Row:
    pin: str
    node: int
    kind: str
    start_s: float
    end_s: float
    estimate: float | None
    reference: float | None
    harmonic: int | None
    elapsed_ms: float

    @property
    def error(self):
        if self.estimate is not None and self.reference is not None:
            return self.estimate - self.reference


def summary(rows):
    errors = np.array([r.error for r in rows if r.error is not None])
    if not len(errors):
        return 0, None, None
    return len(errors), float(np.mean(abs(errors))), float(np.sqrt(np.mean(errors**2)))


def evaluate(source, pipe, pins, targets, seconds, step, cancel, progress):
    fs = source.hz
    width, hop = round(seconds * fs), round(step * fs)
    if not 5 <= seconds <= 30 or hop < 1 or width > source.count:
        raise ValueError("记录长度不足或窗长、步长无效")
    if any(t.synthetic for t in targets) and source.paths:
        raise ValueError("文件输入不能使用模拟真值")
    windows = range(width - 1, source.count, hop)
    rows = []
    for i, end in enumerate(windows):
        if cancel():
            return []
        if blocked(getattr(source, "events", ()), (end + 1 - width) / fs, (end + 1) / fs):
            progress(i + 1, len(windows))
            continue
        begin = perf_counter()
        result = source.run(
            pipe, end, seconds, cancel, **({"clean": True} if getattr(source, "events", ()) else {})
        )
        if result is None:
            return []
        start = (end - width + 1) / fs
        stop = (end + 1) / fs
        rates = [t.predict(result[0][node][-width:], fs) for node, t in zip(pins, targets)]
        elapsed = 1000 * (perf_counter() - begin)
        for j, (node, target, rate) in enumerate(zip(pins, targets, rates)):
            harmonic = None
            other = rates[1 - j]
            if target.kind == "hr" and targets[1 - j].kind == "br" and other and rate:
                harmonic = next(
                    (m for m in (2, 3, 4, 5) if abs(m * other - rate) <= 30 / (stop - start)), None
                )
            rows.append(
                Row(
                    "AB"[j],
                    node,
                    target.kind,
                    start,
                    stop,
                    rate,
                    target.rate(start, stop),
                    harmonic,
                    elapsed,
                )
            )
        progress(i + 1, len(windows))
    if not rows:
        raise ValueError("所有窗口均与排除区间重叠")
    return rows


def export(path, rows, targets, fs, step):
    with open(path, "x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                *Row.__annotations__,
                "error",
                "source",
                "offset_s",
                "drift_ppm",
                "hz",
                "step_s",
                "estimator",
            ]
        )
        for row in rows:
            t = targets["AB".index(row.pin)]
            tr = t.track
            writer.writerow(
                [
                    *astuple(row),
                    row.error,
                    t.slot,
                    tr.offset if tr else None,
                    tr.ppm if tr else None,
                    fs,
                    round(step * fs) / fs,
                    t.method,
                ]
            )
