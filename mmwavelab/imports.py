"""Local capture profiles and frame-safe readers. No device discovery or network access."""
from bisect import bisect_right
from dataclasses import dataclass, asdict
from itertools import accumulate
from pathlib import Path
import json
import re
import numpy as np
from .adc import FrontEnd


@dataclass(frozen=True)
class Profile:
    hz: float = 20.0
    loops: int = 32
    samples: int = 128
    packing: str = "IQ"
    variable: str = ""

    def __post_init__(self):
        if type(self.hz) not in (float, int) or not 5 <= self.hz <= 60:
            raise ValueError("帧率须在 5–60 Hz 之间")
        if (
            type(self.loops) != int
            or type(self.samples) != int
            or not (1 <= self.loops <= 1024 and 20 <= self.samples <= 4096)
        ):
            raise ValueError("检查循环次数与采样点数")
        if self.loops * self.samples > 524288:
            raise ValueError("单帧过大，请检查配置")
        if self.packing not in ("IQ", "QI", "IIQQ", "QQII") or not isinstance(self.variable, str):
            raise ValueError("未知数据格式")
        if len(self.packing) == 4 and self.samples % 2:
            raise ValueError("双通道交织要求偶数个采样点")

    @property
    def shape(self):
        return (self.loops, 12, self.samples, 2)

    @property
    def frame_bytes(self):
        return self.loops * 12 * self.samples * 4

    def save(self, path):
        Path(path).write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf8")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding="utf-8-sig")))

    @classmethod
    def from_cli(cls, path, packing):
        """Read a single-profile legacy-frame TI CLI script. Never execute it."""
        lines = []
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            parts = re.split(r"[%#]", line, 1)[0].split()
            if parts:
                lines.append(parts)

        def one(cmd):
            rows = [r for r in lines if r[0] == cmd]
            if len(rows) != 1:
                raise ValueError(f"需要一条 {cmd} 配置")
            return rows[0]

        try:
            profile, frame = one("profileCfg"), one("frameCfg")
            if any(r[0] in ("advFrameCfg", "subFrameCfg") for r in lines):
                raise ValueError("暂不支持高级帧")
            if one("channelCfg")[1:3] != ["15", "7"] or one("adcCfg")[1:3] != ["2", "1"]:
                raise ValueError("仅支持 3 TX、4 RX、16 位复数 ADC")
            start, stop, loops = map(int, frame[1:4])
            if stop - start != 2:
                raise ValueError("每轮需要三个发射时隙")
            tx = []
            for i in range(start, stop + 1):
                matches = [r for r in lines if r[0] == "chirpCfg" and int(r[1]) <= i <= int(r[2])]
                if len(matches) != 1 or matches[0][3] != profile[1]:
                    raise ValueError("请检查 chirpCfg 的范围和 profile ID")
                tx.append(int(matches[0][8]))
            if sorted(tx) != [1, 2, 4]:
                raise ValueError("需要三个独立的 TDM 发射时隙")
            return cls(1000 / float(frame[5]), loops, int(profile[10]), packing)
        except (IndexError, ZeroDivisionError) as exc:
            raise ValueError("配置字段不完整或周期为零") from exc


def ordered(paths):
    files = [Path(p) for p in paths]
    if not files:
        raise ValueError("未选择文件")
    if len(files) == 1:
        return files
    matches = [re.fullmatch(r"(.*?)(\d+)\.bin", str(p), re.I) for p in files]
    if not all(matches) or len({m[1] for m in matches}) != 1:
        raise ValueError("只支持同一目录、同一前缀的编号 BIN 分片")
    numbered = sorted((int(m[2]), p) for m, p in zip(matches, files))
    if numbered[0][0] != 0 or any(n != i for i, (n, _) in enumerate(numbered)):
        raise ValueError("分片缺失或重复，需要从 0 连续编号")
    return [p for _, p in numbered]


def decode(words, profile):
    if profile.packing in ("IIQQ", "QQII"):
        words = words.reshape(-1, 2, 2).transpose(0, 2, 1).reshape(profile.shape)
    else:
        words = words.reshape(profile.shape)
    if profile.packing.startswith("Q"):
        words = words[..., ::-1]
    return np.ascontiguousarray(words, dtype=np.int16)


class Parts:
    """Index the concatenated byte stream, even across mid-sample boundaries."""

    def __init__(self, paths, profile):
        self.paths = ordered(paths)
        sizes = [p.stat().st_size for p in self.paths]
        if min(sizes) == 0:
            raise ValueError("分片为空")
        self.ends = list(accumulate(sizes))
        self.profile = profile
        self.count, self.tail = divmod(self.ends[-1], profile.frame_bytes)
        if not self.count:
            raise ValueError("没有完整帧，请检查参数和分片")
        self.maps = [np.memmap(p, dtype="u1", mode="r") for p in self.paths]

    def frame(self, i):
        if not 0 <= i < self.count:
            raise IndexError(i)
        size = self.profile.frame_bytes
        start = i * size
        stop = start + size
        chunks = []
        while start < stop:
            k = bisect_right(self.ends, start)
            base = self.ends[k - 1] if k else 0
            end = min(stop, self.ends[k])
            chunks.append(self.maps[k][start - base : end - base])
            start = end
        buf = chunks[0] if len(chunks) == 1 else np.concatenate(chunks)
        if not buf.flags.aligned or buf.ctypes.data % 2:
            buf = buf.copy()
        return decode(buf.view("<i2"), self.profile)


def variables(path):
    suffix = path.suffix.lower()
    if suffix == ".npz":
        with np.load(path, allow_pickle=False) as data:
            return data.files
    if suffix == ".mat":
        import h5py

        if not h5py.is_hdf5(str(path)):
            from scipy.io import whosmat

            return [name for name, _, _ in whosmat(path)]
    if suffix in (".mat", ".h5", ".hdf5"):
        import h5py

        names = []
        with h5py.File(path, "r") as h:

            def collect(name, obj):
                if isinstance(obj, h5py.Dataset) and not name.startswith("#"):
                    names.append(name)

            h.visititems(collect)
        return names
    return []


def array_data(path, name):
    suffix = path.suffix.lower()
    if suffix == ".npy":
        return np.load(path, allow_pickle=False, mmap_mode="r")
    if suffix == ".csv":
        return np.loadtxt(path, delimiter=",", ndmin=2)
    if suffix == ".npz":
        with np.load(path, allow_pickle=False) as f:
            return f[name]
    import h5py

    if suffix == ".mat" and not h5py.is_hdf5(str(path)):
        from scipy.io import loadmat

        return loadmat(path, variable_names=[name])[name]
    with h5py.File(path, "r") as h:
        ds = h[name]
        if ds.size * ds.dtype.itemsize > 512 * 1024**2:
            raise ValueError("请先将大数组切分为小于 512 MiB 的片段")
        data = ds[...]
        if data.dtype.names == ("real", "imag"):
            data = data["real"] + 1j * data["imag"]
        return data.T if suffix == ".mat" else data


class Capture:
    def __init__(self, paths, profile, backend="auto"):
        self.paths = ordered(paths)
        path = self.paths[0]
        self.profile = profile
        self.tail = 0
        if path.suffix.lower() == ".bin":
            parts = Parts(self.paths, profile)
            self.op = FrontEnd(backend, shape=profile.shape)
            self.count, self.tail = parts.count, parts.tail
            op = self.op
            self.reader = lambda i: op(parts.frame(i))
            self.kind = "ADC"
            return
        self.op = FrontEnd(backend)
        data = array_data(path, profile.variable)
        if data.dtype.kind not in "fiuc" or not data.size:
            raise ValueError("请选择非空的数值数组")
        if data.ndim == 3 and data.shape[1:] == (12, 20) and np.iscomplexobj(data):
            self.kind = "距离谱"
        else:
            if (
                data.ndim == 2
                and data.shape[1] == 2
                and not np.iscomplexobj(data)
                and path.suffix.lower() == ".csv"
            ):
                data = data[:, 0] + 1j * data[:, 1]
            if data.ndim == 2 and 1 in data.shape:
                data = data.reshape(-1)
            if data.ndim != 1:
                raise ValueError("需要实数相位向量、复数 IQ 向量或 N × 12 × 20 复数距离谱")
            self.kind = "IQ" if np.iscomplexobj(data) else "相位"
        self.count = len(data)
        self.reader = lambda i: data[i]

    @property
    def single(self):
        return self.kind in ("IQ", "相位")
