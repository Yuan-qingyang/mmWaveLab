from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from scipy.io import savemat
from scipy.signal import butter, sosfilt, sosfilt_zi
from mmwavelab.imports import Capture, Profile, Parts, ordered, variables
from mmwavelab.pipeline import Pipeline
from studio import Studio
from mmwavelab.workspace import Recording


class CaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_byte_splits(self):
        cfg = Profile(25, 2, 32)
        z = np.random.default_rng(77).integers(-300, 300, size=(4, *cfg.shape), dtype=np.int16)
        for mode in ("IQ", "QI", "IIQQ", "QQII"):
            profile = Profile(25, 2, 32, mode)
            x = z[..., ::-1] if mode.startswith("Q") else z
            if len(mode) == 4:
                x = x.reshape(-1, 2, 2).transpose(0, 2, 1)
            raw = x.astype("<i2").tobytes() + b"123"
            points = [0, 1, 4, 17, cfg.frame_bytes + 3, 2 * cfg.frame_bytes + 7, len(raw)]
            paths = []
            for i, (a, b) in enumerate(zip(points, points[1:])):
                file = self.root / f"adc_data_{i}.bin"
                file.write_bytes(raw[a:b])
                paths.append(file)
            parts = Parts(paths[::-1], profile)
            self.assertEqual((parts.count, parts.tail), (4, 3))
            for fi in [2, 0, 3, 1]:
                np.testing.assert_array_equal(parts.frame(fi), z[fi])
            rec = Recording(Capture(paths, profile))
            ref = rec.op(z[1])
            np.testing.assert_allclose(rec.read(1), ref)
            del parts, rec

    def test_order(self):
        paths = [Path(f"data_{i}.bin") for i in range(12)]
        self.assertEqual(ordered(paths[::-1]), paths)
        for files in (
            paths[1:],
            paths + [paths[-1]],
            paths[:3] + paths[4:],
            paths + [Path("other.bin")],
        ):
            with self.assertRaises(ValueError):
                ordered(files)

    def test_arrays(self):
        import h5py

        phase = np.linspace(0, 20, 250)
        iq = np.exp(1j * phase)
        savemat(self.root / "s.mat", dict(angle=phase, z=iq))
        np.savez(self.root / "s.npz", angle=phase, z=iq)
        np.save(self.root / "s.npy", phase)
        np.savetxt(self.root / "s.csv", np.column_stack([iq.real, iq.imag]), delimiter=",")
        with h5py.File(self.root / "s.h5", "w") as h:
            h["scope/angle"] = phase
        with h5py.File(self.root / "v73.mat", "w") as h:
            h["z"] = np.array(list(zip(iq.real, iq.imag)), dtype=[("real", "f8"), ("imag", "f8")])
        for name, key, target in (
            ("v73.mat", "z", np.angle(iq)),
            ("s.mat", "angle", phase),
            ("s.npz", "z", np.angle(iq)),
            ("s.csv", "", np.angle(iq)),
            ("s.npy", "", phase),
            ("s.h5", "scope/angle", phase),
        ):
            path = self.root / name
            if key:
                self.assertIn(key, variables(path))
            rec = Recording(Capture([path], Profile(12.5, variable=key)))
            out, cube, *_ = rec.run(Pipeline(), 249, 10, lambda: False)
            np.testing.assert_allclose(out[1], target, atol=1e-8)
            b = butter(4, [0.1, 0.5], fs=12.5, btype="band", output="sos")
            expected = sosfilt(b, out[3], zi=sosfilt_zi(b) * out[3][0])[0]
            np.testing.assert_allclose(out[4], expected)

    def test_profile(self):
        path = self.root / "capture.json"
        cfg = Profile(12.5, 24, 64, "IIQQ")
        cfg.save(path)
        self.assertEqual(Profile.load(path), cfg)
        self.assertNotIn(str(self.root), path.read_text())
        with self.assertRaises(ValueError):
            Profile(0)
        with self.assertRaises(ValueError):
            Profile(samples=21, packing="IIQQ")
        pipe = Pipeline()
        pipe.nodes[6].params["hi"] = 4
        with self.assertRaises(ValueError):
            pipe.check_rate(8)

    def test_cli(self):
        file = self.root / "sample.cfg"
        commands = """% synthetic settings
channelCfg 15 7 0
adcCfg 2 1
profileCfg 0 60 6 3 60 0 0 40 1 256 6000 0 0 30
chirpCfg 0 0 0 0 0 0 0 1
chirpCfg 1 1 0 0 0 0 0 4
chirpCfg 2 2 0 0 0 0 0 2
frameCfg 0 2 16 0 40 1 0"""
        file.write_text(commands)
        self.assertEqual(Profile.from_cli(file, "IIQQ"), Profile(25, 16, 256, "IIQQ"))
        file.write_text(commands.replace("15 7", "15 3"))
        with self.assertRaises(ValueError):
            Profile.from_cli(file, "IIQQ")
