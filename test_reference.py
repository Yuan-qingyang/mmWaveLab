"""Synthetic-only reference fixtures."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import h5py
from scipy.io import savemat
from mmwavelab.reference import Track, bioharness, read_table, table_names, demonstration


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_segment_and_clock(self):
        tr = Track("hr", [0, 1, 2, 3, 6, 7], [62, 61, 0, 63, 64, 65], offset=-2, ppm=1000)
        self.assertAlmostEqual(tr.radar_time(6), 4.006)
        self.assertEqual([len(x) for t, x in tr.segments(-2, 6)], [2, 1, 2])
        self.assertEqual(tr.nearest(4.006), 64)
        for t in (-2.1, 0.002, 2.5, 5.1):
            self.assertIsNone(tr.nearest(t))

    def test_gap(self):
        tr = demonstration()[1]
        self.assertIsNone(tr.nearest(7.8))
        self.assertEqual(len(list(tr.segments(7, 9))), 2)
        self.assertIsNotNone(tr.nearest(8.2))

    def test_invalid(self):
        for t in ([1, 1], [2, 1], [0, np.nan], [1]):
            with self.assertRaises(ValueError):
                Track("resp", t, [1, 2])
        with self.assertRaises(ValueError):
            Track("spo2", [1, 2], [101, 0])

    def test_clock_columns(self):
        p = self.root / "test.csv"
        p.write_text("time_ms,ecg\n4500,1\n4504,bad\n4508,-2\n")
        tr = read_table(p, "ecg", "ecg", "time_ms", "毫秒")
        np.testing.assert_allclose(tr.time, [0, 0.004, 0.008])
        self.assertIsNone(tr.nearest(0.004))
        p = self.root / "test.tsv"
        p.write_text("time\tppg\n2000-01-01T00:00:00+08:00\t2\n2000-01-01T00:00:00.010+08:00\t3\n")
        tr = read_table(p, "ppg", "ppg", "time", "ISO 8601")
        self.assertTrue(tr.origin.endswith("+08:00"))
        self.assertAlmostEqual(tr.step, 0.01)

    def test_arrays(self):
        x = np.arange(4.0)
        np.save(self.root / "x.npy", x)
        np.savez(self.root / "x.npz", signal=x)
        savemat(self.root / "x.mat", dict(signal=x))
        with h5py.File(self.root / "x.h5", "w") as h:
            h["signal"] = x
        for p in self.root.iterdir():
            tr = read_table(p, "resp", table_names(p)[0], hz=25)
            self.assertEqual(tr.nearest(0.08), 2)

    def test_pair(self):
        g = self.root / "sample_General.csv"
        r = self.root / "sample_BR_RR.csv"
        g.write_text("Timestamp,HR,BR\n01/01/2000 00:00:00.000,0,15\n01/01/2000 00:00:01.000,0,16\n")
        with self.assertRaises(ValueError):
            bioharness(g)
        r.write_text(
            "Timestamp,BR,RtoR\n"
            + "".join(
                f"01/01/2000 00:00:00.{100+56*i},123,{rr}\n"
                for i, rr in enumerate([0.8, 0.8, -0.9, -0.9])
            )
        )
        tracks = bioharness(r)
        self.assertNotIn("hr", tracks)
        self.assertEqual(tracks["br"].nearest(0), 15)
        self.assertEqual(tracks["resp"].nearest(0.1), 123)
        self.assertEqual(tracks["ibi"].nearest(0.212), 900)
        self.assertEqual(len(tracks["ibi"].time), 1)
