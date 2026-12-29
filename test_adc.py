import unittest
import numpy as np
from mmwavelab.adc import FrontEnd, LIB


class TestADC(unittest.TestCase):
    def check_backend(self, backend):
        rng = np.random.default_rng(17)
        for shape in ((13, 3, 33, 2), (32, 12, 128, 2)):
            x = rng.integers(-32768, 32768, size=shape, dtype=np.int16)
            x.flags.writeable = False
            z = x[..., 0] + 1j * x[..., 1]
            ref = np.fft.fft(z * np.hanning(shape[2]), axis=2).mean(axis=0)[:, :20]
            for early in (False, True):
                op = FrontEnd(backend, shape=shape, early_mean=early)
                y = op(x)
                self.assertEqual(y.dtype, np.complex64)
                np.testing.assert_array_equal(op(np.zeros_like(x)), np.zeros_like(ref))
                self.assertLess(np.linalg.norm(y - ref) / np.linalg.norm(ref), 1e-5)

    def test_numpy(self):
        self.check_backend("numpy")

    @unittest.skipUnless(LIB.exists(), "Build the optional C++ library first")
    def test_cpp(self):
        self.check_backend("cpp")

    def test_layout(self):
        x = np.ones((4, 2, 24, 2), dtype=np.int16)
        op = FrontEnd(shape=x.shape)
        for bad in (x[..., ::-1], x.astype(np.float32), x[:2]):
            with self.assertRaises(ValueError):
                op(bad)
        with self.assertRaises(ValueError):
            FrontEnd(shape=x.shape, bins=25)
        with self.assertRaises(ValueError):
            FrontEnd(shape=(65537, 1, 24, 2), early_mean=True)
