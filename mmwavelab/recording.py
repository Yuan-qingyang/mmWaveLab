"""Shared recording engine for GUI and headless evaluation."""
from collections import OrderedDict
from time import perf_counter
import numpy as np
from .adc import FrontEnd
from .imports import Capture
from .pipeline import FS
from .plugins import SOURCES


class Recording:
    """Worker-owned bounded range-profile cache, keyed by the frame index."""

    def __init__(self, path, backend="auto"):
        self.capture = path if isinstance(path, Capture) else None
        self.single = bool(self.capture and self.capture.single)
        self.hz = self.capture.profile.hz if self.capture else FS
        self.period = 1 / self.hz
        self.paths = self.capture.paths if self.capture else ([path] if path else [])
        self.path = self.paths[0] if self.paths else None
        self.op = self.capture.op if self.capture else FrontEnd(backend)
        self.events = []
        self.cache = OrderedDict()
        self.last_pos = None
        self.outputs = {}
        if self.capture:
            self.title = self.capture.kind
            self.reader = self.capture.reader
            self.count = self.capture.count
            if not 0 < self.count < 2**31:
                raise ValueError("帧数超出支持范围")
            return
        ext = path.suffix.lower() if path else ""
        if ext not in SOURCES or (path and not ext):
            raise ValueError("Unsupported source")
        self.title, opener = SOURCES[ext]
        self.count, self.reader = opener(path, self.op)
        if type(self.count) is not int or not 0 < self.count < 2**31:
            raise ValueError("Invalid frame count")

    def read(self, i):
        z = np.asarray(self.reader(i))
        if self.single:
            if z.ndim or not np.isfinite(z):
                raise ValueError(f"第 {i+1} 帧无效")
            return z.copy()
        if z.shape != (12, 20) or not np.iscomplexobj(z) or not np.isfinite(z).all():
            raise ValueError("Expected finite complex 12 x 20 frame")
        return z.copy()

    def run(self, pipe, pos, seconds, cancel, *, clean=False):
        rows = []
        start = max(0, pos + 1 - round(self.hz * 30))
        if clean:
            for event in self.events:
                if event.exclude and event.stop <= (pos + 1) / self.hz:
                    start = max(start, int(np.ceil(event.stop * self.hz - 1e-9)))
        for i in range(start, pos + 1):
            if cancel():
                return
            if i not in self.cache:
                self.cache[i] = self.read(i)
                if len(self.cache) > max(1200, round(self.hz * 30)):
                    self.cache.popitem(last=False)
            rows.append(self.cache[i])
        cube = np.stack(rows)
        begin = perf_counter()
        if (start, pos) != self.last_pos:
            self.outputs.clear()
            self.last_pos = (start, pos)
        out = pipe.evaluate(cube, self.outputs, self.hz)
        return out, cube, pos, seconds, 1000 * (perf_counter() - begin)
