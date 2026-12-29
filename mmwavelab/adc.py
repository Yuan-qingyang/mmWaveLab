"""Array-based ADC front end. One instance per worker, one call per frame."""
import ctypes as ct
import os
from pathlib import Path
import numpy as np
from scipy.fft import fft


LIB = Path(__file__).with_name("_adc_v1.dll" if os.name == "nt" else "_adc_v1.so")
SHAPE = (32, 12, 128, 2)
PERIOD = 0.05
FRAME_BYTES = int(np.prod(SHAPE)) * 2


def _load():
    lib = ct.CDLL(str(LIB))

    def ptr(dtype, output=False):
        flags = ["C_CONTIGUOUS", "ALIGNED"]
        if output:
            flags.append("WRITEABLE")
        return np.ctypeslib.ndpointer(dtype=dtype, flags=flags)

    i = ct.c_int
    lib.window_iq.argtypes = [ptr(np.int16), ptr(np.float32), ptr(np.complex64, True), i, i]
    lib.sum_iq.argtypes = [ptr(np.int16), ptr(np.int32, True), i, i]
    lib.reduce_spectrum.argtypes = [ptr(np.complex64), ptr(np.complex64, True), i, i, i, i]
    lib.window_iq.restype = lib.sum_iq.restype = lib.reduce_spectrum.restype = None
    return lib


class FrontEnd:
    """Return independent complex [channel, bin] snapshots, never shared scratch."""

    def __init__(self, backend="auto", *, shape=SHAPE, bins=20, early_mean=False):
        if backend not in ("auto", "numpy", "cpp"):
            raise ValueError("Choose auto, numpy or cpp")
        l, c, n, iq = shape
        if (
            any(type(v) is not int or v < 1 for v in (*shape, bins))
            or iq != 2
            or l > 65536
            or bins > n
            or l * c * n * 2 > 2**31 - 1
        ):
            raise ValueError("Invalid ADC dimensions")
        self._lib = None
        if backend != "numpy":
            try:
                self._lib = _load()
            except (OSError, AttributeError):
                if backend == "cpp":
                    raise
        self.backend = "cpp" if self._lib else "numpy"
        self._shape = tuple(shape)
        self._bins = bins
        self._w = np.repeat(np.hanning(n).astype(np.float32), 2)
        self._sum = np.empty((c, n, 2), np.int32) if early_mean else None
        self._buf = np.empty((c, n) if early_mean else (l, c, n), np.complex64)
        self._scale = self._w / np.float32(l)

    def __call__(self, frame):
        if (
            not isinstance(frame, np.ndarray)
            or frame.shape != self._shape
            or frame.dtype != np.int16
            or not frame.flags.c_contiguous
            or not frame.flags.aligned
        ):
            raise ValueError("Expected aligned, contiguous int16 ADC with configured dimensions")
        l, c, n, _ = self._shape
        native = self._lib
        flat = self._buf.view(np.float32)
        if self._sum is not None:
            if native:
                native.sum_iq(frame, self._sum, l, c * n * 2)
            else:
                np.sum(frame, axis=0, dtype=np.int32, out=self._sum)
            np.multiply(self._sum.reshape(c, n * 2), self._scale, out=flat, dtype=np.float32)
            return fft(self._buf, overwrite_x=True, workers=1)[:, : self._bins].copy()
        if native:
            native.window_iq(frame, self._w, self._buf, l * c, 2 * n)
        else:
            np.multiply(frame.reshape(flat.shape), self._w, out=flat)
        spec = fft(self._buf, overwrite_x=True, workers=1)
        if native:
            result = np.empty((c, self._bins), dtype=np.complex64)
            native.reduce_spectrum(spec, result, l, c, n * 2, self._bins * 2)
            return result
        return np.mean(spec[:, :, : self._bins], axis=0)
