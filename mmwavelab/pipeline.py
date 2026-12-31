"""Single-input, multi-output signal graph for an ADC phase recording."""
from dataclasses import dataclass, asdict
from functools import lru_cache
import numpy as np
from scipy import signal, ndimage
from .adc import PERIOD
from . import methods

FS = 1 / PERIOD
# title, icon name, fields (label, default, minimum, maximum, increment)
from .plugins import Registry, OPS, FUNCTIONS

BUILTINS = {
    "phase": ("相位提取", "radar", {"channel": ("虚拟通道", 0, 0, 11, 1), "bin": ("距离单元", 8, 0, 19, 1)}),
    "unwrap": ("相位解缠", "wave", {}),
    "detrend": ("线性去趋势", "trend", {}),
    "diff": ("相位差分", "pulse", {"lag": ("差分间隔", 1, 1, 10, 1)}),
    "band": (
        "带通滤波",
        "filter",
        {
            "lo": ("低截止频率  ·  Hz", 0.8, 0.01, 5.49, 0.01),
            "hi": ("高截止频率  ·  Hz", 2.0, 0.02, 5.5, 0.01),
            "order": ("原型阶数", 4, 1, 8, 1),
        },
    ),
    "low": (
        "低通滤波",
        "filter",
        {"hi": ("截止频率  ·  Hz", 0.5, 0.01, 5.5, 0.01), "order": ("阶数", 3, 1, 8, 1)},
    ),
    "high": (
        "高通滤波",
        "filter",
        {"lo": ("截止频率  ·  Hz", 0.8, 0.01, 5.5, 0.01), "order": ("阶数", 3, 1, 8, 1)},
    ),
    "mean": ("滑动平均", "wave", {"size": ("窗口长度  ·  点", 5, 1, 41, 1)}),
    "median": ("中值滤波", "wave", {"size": ("窗口长度  ·  点", 3, 1, 41, 2)}),
    "hampel": (
        "Hampel 去噪",
        "pulse",
        {"size": ("窗口长度  ·  点", 7, 3, 41, 2), "sigma": ("阈值倍数", 3.0, 1.0, 10.0, 0.1)},
    ),
    "center": ("去均值", "trend", {}),
    "abs": ("取绝对值", "wave", {}),
    "ema": ("指数平滑", "wave", {"alpha": ("当前样本权重", 0.3, 0.01, 1.0, 0.01)}),
    "savgol": ("Savitzky-Golay", "wave", {"size": ("窗口长度 · 点", 9, 3, 51, 2)}),
    "notch": (
        "陷波滤波",
        "filter",
        {"freq": ("中心频率 · Hz", 1.0, 0.05, 9.95, 0.01), "quality": ("品质因数 Q", 12, 2, 80, 1)},
    ),
}
FILTERS = ("band", "low", "high")


@dataclass
class Node:
    id: int
    kind: str
    parent: int
    params: dict
    title: str
    enabled: bool = True

    @property
    def summary(self):
        p = self.params
        if self.kind == "phase":
            return f"TX {p['channel']//4+1}  RX {p['channel']%4+1}   ·   Bin {p['bin']:02}"
        if self.kind == "ema":
            return f"α = {p['alpha']:.2f}"
        if self.kind == "notch":
            return f"{p['freq']:.2f} Hz   ·   Q {p['quality']}"
        if self.kind == "band":
            return f"{p['lo']:.2f} – {p['hi']:.2f} Hz"
        if self.kind in FILTERS:
            return f"{p.get('lo', p.get('hi')):.2f} Hz  ·  {p['order']} 阶"
        if "size" in p:
            return f"{p['size']} 点窗口"
        return {
            "unwrap": "周期  2π",
            "detrend": "最小二乘拟合",
            "diff": f"间隔  {p.get('lag')} 帧",
            "center": "移除直流分量",
            "abs": "逐点运算",
        }.get(self.kind, "")


@lru_cache(maxsize=128)
def butter(kind, order, lo=None, hi=None, fs=FS):
    return signal.butter(
        order, [lo, hi] if kind == "band" else lo or hi, btype=kind, fs=fs, output="sos"
    )


@lru_cache(maxsize=128)
def initial_state(kind, order, lo=None, hi=None, fs=FS):
    return signal.sosfilt_zi(butter(kind, order, lo, hi, fs))


def builtin(n, x, fs=FS):
    k, p = n.kind, n.params
    if not n.enabled:
        return x
    if k in FILTERS:
        sos = butter(k, fs=fs, **p)
        return signal.sosfilt(sos, x, zi=initial_state(k, fs=fs, **p) * x[0])[0]
    if k == "unwrap":
        return np.unwrap(x)
    if k == "diff":
        d = p["lag"]
        return x - np.pad(x, (d, 0), mode="edge")[: len(x)]
    if k == "detrend":
        if len(x) == 1:
            return x - x[0]
        t = np.arange(len(x)) - (len(x) - 1) / 2
        centered = x - x.mean()
        return centered - t * (t @ centered) / (t @ t)
    if k == "center":
        return x - x.mean()
    if k == "abs":
        return np.abs(x)
    if k == "ema":
        a = p["alpha"]
        return signal.lfilter([a], [1, a - 1], x, zi=[(1 - a) * x[0]])[0]
    if k == "notch":
        b, a = signal.iirnotch(p["freq"], p["quality"], fs=fs)
        return signal.lfilter(b, a, x, zi=signal.lfilter_zi(b, a) * x[0])[0]
    if k == "savgol":
        return signal.savgol_filter(x, p["size"], 2, mode="nearest")
    size = p["size"]
    if k == "mean":
        return np.convolve(np.pad(x, (size - 1, 0), mode="edge"), np.ones(size) / size, mode="valid")
    if k == "median":
        return ndimage.median_filter(x, size, mode="nearest")
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(x, size // 2, mode="edge"), size)
    med = np.median(windows, axis=1)
    mad = np.median(np.abs(windows - med[:, None]), axis=1)
    return np.where(np.abs(x - med) > p["sigma"] * 1.4826 * mad, med, x)


def apply(n, x, fs=FS):
    if not n.enabled:
        return x
    source = x.copy()
    source.flags.writeable = False
    y = np.asarray(FUNCTIONS[n.kind](source, fs, **n.params))
    if y.shape != x.shape or y.dtype.kind not in "fiu" or not np.isfinite(y).all():
        raise ValueError(f"Invalid output from {n.kind}")
    return y.astype(float, copy=True)


def wrap(kind):
    def run(x, fs, **p):
        return builtin(Node(0, kind, 0, p, kind), x, fs)

    return run


OPS["phase"] = BUILTINS["phase"]
registry = Registry()
for key, (title, glyph, fields) in BUILTINS.items():
    if key != "phase":
        registry.algorithm(key, title, wrap(key), fields, glyph=glyph)
methods.register(registry)
registry.commit()


class Pipeline:
    def __init__(self, rows=None):
        self.nodes = {}
        if rows is None:
            self.add("phase", 0)
            self.add("unwrap", 1)
            self.add("detrend", 2)
            self.add("band", 3, title="呼吸带通", lo=0.10, hi=0.50)
            self.add("diff", 3)
            self.add("band", 5, title="心跳带通")
        else:
            for row in rows:
                n = Node(**row)
                if type(n.id) is not int or n.id <= 0 or n.id in self.nodes:
                    raise ValueError("节点编号无效")
                self.nodes[n.id] = n
        self.validate()

    def export(self):
        return [asdict(n) for n in self.nodes.values()]

    def children(self, i):
        return [n.id for n in self.nodes.values() if n.parent == i]

    def walk(self, i=1):
        yield i
        for c in self.children(i):
            yield from self.walk(c)

    def validate(self):
        if not 1 <= len(self.nodes) <= 80 or self.children(0) != [1]:
            raise ValueError("需要一个输入节点，最多支持 80 个节点")
        for i, n in self.nodes.items():
            if isinstance(n.kind, str) and n.kind not in OPS:
                raise ValueError(f"缺少算法 {n.kind}，请先在插件中心加载或启用")
            if (
                type(n.parent) is not int
                or n.kind not in OPS
                or (n.kind == "phase") != (i == 1)
                or not isinstance(n.title, str)
                or not 1 <= len(n.title) <= 30
                or type(n.enabled) is not bool
                or (i == 1 and not n.enabled)
            ):
                raise ValueError("节点定义无效")
            if n.kind in methods.IQ and n.parent != 1:
                raise ValueError("IQ 和通道融合节点必须直接连接输入")
            fields = OPS[n.kind][2]
            if set(n.params) != set(fields):
                raise ValueError("参数不完整")
            for key, (_, default, low, high, step) in fields.items():
                value = n.params[key]
                if (
                    type(value) not in (int, float)
                    or not low <= value <= high
                    or (type(default) is int and (type(value) is not int or (value - low) % step))
                ):
                    raise ValueError("参数超出范围")
            if n.kind == "band" and n.params["lo"] >= n.params["hi"]:
                raise ValueError("低截止频率必须小于高截止频率")
        if len(list(self.walk())) != len(self.nodes):
            raise ValueError("连接形成环路或包含孤立节点")

    def add(self, kind, parent, insert=False, title=None, **params):
        if kind in methods.IQ:
            parent, insert = 1, False
        i = max(self.nodes, default=0) + 1
        values = {k: v[1] for k, v in OPS[kind][2].items()}
        values.update(params)
        if insert:
            for c in self.children(parent):
                if self.nodes[c].kind not in methods.IQ:
                    self.nodes[c].parent = i
        self.nodes[i] = Node(i, kind, parent, values, title or OPS[kind][0])
        return i

    def remove(self, i):
        if i == 1:
            raise ValueError("输入节点不可删除")
        parent = self.nodes.pop(i).parent
        for c in self.children(i):
            self.nodes[c].parent = parent
        return parent

    def move(self, i, target, before=False):
        # Extract just this operation. Its children remain on the original path.
        if i == 1 or i == target or (before and target == 1):
            raise ValueError("请选择其他插入位置")
        node = self.nodes[i]
        for c in self.children(i):
            self.nodes[c].parent = node.parent
        if before:
            node.parent = self.nodes[target].parent
            self.nodes[target].parent = i
        else:
            for c in self.children(target):
                if c != i:
                    self.nodes[c].parent = i
            node.parent = target

    def connect(self, source, dest):
        if dest == 1 or source in self.walk(dest):
            raise ValueError("该连接会形成环路或覆盖输入")
        self.nodes[dest].parent = source

    def duplicate(self, i):
        if i == 1:
            raise ValueError("请选择相位提取之后的节点")
        branch = list(self.walk(i))
        if len(branch) + len(self.nodes) > 80:
            raise ValueError("复制后将超过 80 个节点")
        ids = {}
        for old in branch:
            n = self.nodes[old]
            new = self.add(n.kind, ids.get(n.parent, n.parent), title=n.title[:25] + " · B")
            self.nodes[new].enabled = n.enabled
            self.nodes[new].params = n.params.copy()
            ids[old] = new
        return ids

    def check_rate(self, fs):
        for n in self.nodes.values():
            if n.kind in (*FILTERS, "notch") and any(
                n.params.get(k, 0) >= fs / 2 for k in ("lo", "hi", "freq")
            ):
                raise ValueError(f"{n.title} 的频率必须小于 {fs/2:.4g} Hz，请先修改参数")

    def evaluate(self, cube, cache=None, fs=FS):
        """A cache is valid for one immutable input window only."""
        out = {}
        keys = {}
        fresh = {}
        for i in self.walk():
            n = self.nodes[i]
            key = (
                fs,
                keys.get(n.parent),
                n.kind,
                FUNCTIONS.get(n.kind),
                n.enabled,
                tuple(sorted(n.params.items())),
            )
            keys[i] = key
            if cache is not None and i in cache and cache[i][0] == key:
                out[i] = cache[i][1]
            elif n.kind in methods.IQ and n.enabled:
                out[i] = methods.iq_phase(n.kind, cube, self.nodes[1].params)
            elif n.kind == "phase":
                z = cube if cube.ndim == 1 else cube[:, n.params["channel"], n.params["bin"]]
                out[i] = np.angle(z).astype(float) if np.iscomplexobj(z) else z.astype(float)
            else:
                out[i] = apply(n, out[n.parent], fs)
            fresh[i] = (key, out[i])
        if cache is not None:
            cache.clear()
            cache.update(fresh)
        return out
