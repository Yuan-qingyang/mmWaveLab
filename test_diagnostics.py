from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import csv
import contextlib
import io

import numpy as np
from mmwavelab.evaluation import Row, Target
from mmwavelab.diagnostics import paired, detail, select_rows
from mmwavelab.reference import Track
from mmwavelab.batch import main
from mmwavelab.imports import Profile


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.targets = [Target("hr", synthetic=True)] * 2
        self.rows = [
            Row(k, 6, "hr", i, i + 20, v, 70, 3 if i == 2 else None, i)
            for i, values in enumerate([(71, 74), (90, None), (67, 72), (69, 71)])
            for k, v in zip("AB", values)
        ]

    def test_common_not_independent(self):
        stats = paired(self.rows, self.targets)
        self.assertEqual((stats.count, stats.total), (3, 4))
        self.assertAlmostEqual(stats.mae_a, 5 / 3)
        self.assertAlmostEqual(stats.mae_b, 7 / 3)
        self.assertEqual((stats.wins_a, stats.wins_b), (1, 1))
        self.assertEqual(paired(self.rows[:2], [Target("br", synthetic=True), self.targets[1]]), None)

    def test_different_track_or_time(self):
        targets = [Target("hr", Track("hr", [0], [70])) for _ in range(2)]
        self.assertIsNone(paired(self.rows, targets))
        self.rows[0].start_s += 1
        self.assertIsNone(paired(self.rows[:2], self.targets))
        self.assertIsNone(paired(self.rows, [Target("hr")] * 2))

    def test_detail(self):
        d = detail(self.rows[1::2])
        self.assertEqual(d.no_estimate, 1)
        self.assertAlmostEqual(d.bias, 7 / 3)
        self.assertAlmostEqual(d.p95, 3.8)
        self.assertEqual(d.worst_start, 0)
        self.assertIsNone(detail([self.rows[3]]).bias)

    def test_filters(self):
        self.assertEqual(select_rows(self.rows, 1, 1, 3, 1), [self.rows[2], self.rows[4]])
        self.assertEqual(select_rows(self.rows, 0, 2, 0, 0), [self.rows[3]])
        self.assertEqual(select_rows(self.rows, 0, 4, 0, 0), self.rows[4:6])
        self.assertEqual(len(select_rows(self.rows, 0, 5, 0, 2)), 7)
        self.rows[-1].reference = None
        self.assertEqual(select_rows(self.rows, 0, 3, 0, 0), [self.rows[-1]])

    def test_batch_sidecars(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = root / "params.json"
            Profile().save(profile)
            for name in ["first", "second"]:
                t = np.arange(1200) / 20
                np.save(
                    root / (name + ".npy"),
                    2 * np.sin(2 * np.pi * 0.27 * t) + 0.2 * np.sin(2 * np.pi * 1.26 * t),
                )
            (root / "second.csv").write_text(
                "time_s,br,hr\n" + "".join(f"{i},16,76\n" for i in range(61))
            )
            out = root / "out"
            with contextlib.redirect_stdout(io.StringIO()):
                result = main(
                    [
                        str(root / "first.npy"),
                        str(root / "second.npy"),
                        "--profile",
                        str(profile),
                        "--reference-dir",
                        str(root),
                        "--out",
                        str(out),
                    ]
                )
            self.assertEqual(result, 1)
            with (out / "summary.csv").open(encoding="utf-8-sig") as f:
                entries = list(csv.DictReader(f))
            self.assertEqual(entries[0]["pin"], "FAILED")
            self.assertEqual(entries[1]["valid"], "9")
            self.assertEqual(entries[2]["valid"], "9")
            self.assertEqual(entries[2]["common_n"], "0")
            self.assertNotIn("second", str(entries))
            self.assertIn("绝对误差 P95", (out / "0002.md").read_text(encoding="utf8"))
