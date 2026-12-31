"""Illustrative estimator for near-periodic, regularly sampled waveforms."""
import numpy as np
from scipy.signal import correlate, detrend, find_peaks

API = 1


def rate(x, fs, kind):
    low, high = (0.1, 0.5) if kind == "br" else (0.8, 2)
    y = detrend(x)
    ac = correlate(y, y, mode="full")[len(y) - 1 :]
    peaks = find_peaks(ac)[0]
    candidates = [k for k in peaks if fs / high <= k <= fs / low and ac[k] > 0.2 * ac[0]]
    if candidates:
        return 60 * fs / max(candidates, key=lambda k: ac[k])


def register(api):
    api.estimator("example.acf", "自相关峰值", rate)
