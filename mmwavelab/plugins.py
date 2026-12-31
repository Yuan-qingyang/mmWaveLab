"""Explicit, trusted in-process extensions for mmWaveLab."""
import re
import runpy
from dataclasses import dataclass
from pathlib import Path
from math import isfinite
import numpy as np
from .adc import FRAME_BYTES, SHAPE, PERIOD

OPS = {}
FUNCTIONS = {}
SOURCES = {}
EXPORTERS = {}
LOADED = {}
ESTIMATORS = {}
VIEWS = {}


@dataclass
class Extension:
    path: Path
    entries: tuple
    enabled: bool = True

    def toggle(self, used=(), suffix=None):
        if self.enabled:
            for table, key, _ in self.entries:
                if table is OPS and key in used:
                    raise ValueError(f"当前流程正在使用 {key}，请先移除相关节点")
                if table is SOURCES and key == suffix:
                    raise ValueError("请先切换数据源")
            for table, key, _ in self.entries:
                del table[key]
        else:
            if any(key in table for table, key, _ in self.entries):
                raise ValueError("存在重复的插件 ID，请先停用冲突插件")
            for table, key, value in self.entries:
                table[key] = value
        self.enabled = not self.enabled

    def detail(self):
        return " · ".join(key for table, key, _ in self.entries if table is not FUNCTIONS)


class Registry:
    def __init__(self):
        self.pending = []

    def _stage(self, table, key, value):
        if key in table or any(t is table and k == key for t, k, _ in self.pending):
            raise ValueError(f"Duplicate plugin ID: {key}")
        self.pending.append((table, key, value))

    def algorithm(self, key, title, fn, fields=None, *, glyph="wave"):
        if not re.fullmatch(r"[a-z][a-z0-9_.]{0,47}", key) or not callable(fn):
            raise ValueError("Invalid algorithm")
        if (
            not isinstance(title, str)
            or not 0 < len(title) <= 30
            or glyph not in {"radar", "wave", "trend", "filter", "pulse"}
        ):
            raise ValueError("Invalid display metadata")
        fields = dict(fields or {})
        for name, (caption, d, lo, hi, step) in fields.items():
            if not name.isidentifier() or name in {
                "x",
                "fs",
                "channel",
                "kind",
                "title",
                "parent",
                "insert",
            }:
                raise ValueError(name)
            if not all(type(v) in (int, float) and isfinite(v) for v in (d, lo, hi, step)):
                raise ValueError(name)
            if not lo <= d <= hi or step <= 0 or (hi - lo) / step > 1000000 or step < 0.01:
                raise ValueError(name)
            if type(d) is int and any(type(v) is not int for v in (lo, hi, step)):
                raise ValueError(name)
        self._stage(OPS, key, (title, glyph, fields))
        self._stage(FUNCTIONS, key, fn)

    def estimator(self, key, title, fn):
        if (
            not re.fullmatch(r"[a-z][a-z0-9_.]{0,47}", key)
            or key == "spectrum"
            or not isinstance(title, str)
            or not 0 < len(title) <= 30
            or not callable(fn)
        ):
            raise ValueError("Invalid estimator")
        self._stage(ESTIMATORS, key, (title, fn))

    def view(self, key, title, fn):
        if (
            not re.fullmatch(r"[a-z][a-z0-9_.]{0,47}", key)
            or not callable(fn)
            or not isinstance(title, str)
            or not 0 < len(title) <= 30
        ):
            raise ValueError("Invalid dashboard view")
        self._stage(VIEWS, key, (title, fn))

    def source(self, ext, title, fn):
        self._file(SOURCES, ext, title, fn)

    def exporter(self, ext, title, fn):
        self._file(EXPORTERS, ext, title, fn)

    def _file(self, table, ext, title, fn):
        if not re.fullmatch(r"\.[a-z0-9]+", ext) or not callable(fn) or not isinstance(title, str):
            raise ValueError("Invalid file adapter")
        self._stage(table, ext, (title, fn))

    def commit(self):
        for table, key, value in self.pending:
            table[key] = value
        self.pending.clear()


def load(path):
    path = Path(path).resolve(strict=True)
    if path in LOADED:
        raise ValueError("该文件已加载，请使用启用或停用")
    module = runpy.run_path(str(path))
    if module.get("API") != 1:
        raise ValueError("Unsupported plugin API")
    registry = Registry()
    module["register"](registry)
    if not registry.pending:
        raise ValueError("插件未注册任何功能")
    extension = Extension(path, tuple(registry.pending))
    registry.commit()
    LOADED[path] = extension
    return extension


def adc_file(path, frontend):
    count = path.stat().st_size // FRAME_BYTES
    if not count or path.stat().st_size % FRAME_BYTES:
        raise ValueError("输入文件必须包含完整的 ADC 帧")
    frames = np.memmap(path, mode="r", dtype="<i2", shape=(count,) + SHAPE)
    return count, lambda i: frontend(frames[i])


def synthetic(path, frontend):
    def read(i):
        t = i * PERIOD
        rng = np.random.default_rng(i)
        z = rng.normal(size=(12, 20)) + 1j * rng.normal(size=(12, 20))
        phase = 2.6 * np.sin(2 * np.pi * 0.27 * t) + 0.18 * np.sin(2 * np.pi * 1.26 * t)
        z[:, 7:10] += np.exp(1j * (phase + 0.04 * rng.normal(size=(12, 3)))) * np.array([14, 25, 10])
        return z

    return 1500, read


def csv_file(path, t, a, b):
    np.savetxt(path, np.column_stack((t, a, b)), delimiter=",", header="time_s,a_rad,b_rad", comments="")


def filters(table):
    return ";;".join(f"{title} (*{ext})" for ext, (title, _) in table.items() if ext)


core = Registry()
core.source(".bin", "ADC", adc_file)
core.exporter(".csv", "CSV", csv_file)


def mat_file(path, t, a, b):
    from scipy.io import savemat

    savemat(str(path), dict(time_s=t, a_rad=a, b_rad=b), oned_as="column")


core.exporter(".mat", "MATLAB", mat_file)
core.commit()
SOURCES[""] = ("模拟信号", synthetic)
