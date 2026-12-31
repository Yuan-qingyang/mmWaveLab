"""Deterministic test signals only."""
import csv
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
import numpy as np
from mmwavelab.evaluation import estimate, evaluate, export, summary, Target, Row
from mmwavelab.reference import Track
from mmwavelab.pipeline import Pipeline
from mmwavelab.workspace import Recording


class EvaluationTests(unittest.TestCase):
    def test_estimate(self):
        for fs in (5, 20, 60):
            t = np.arange(20 * fs) / fs
            for kind, hz in (("hr", 1.3), ("br", 0.27)):
                self.assertAlmostEqual(
                    estimate(np.sin(2 * np.pi * hz * t), fs, kind), hz * 60, delta=0.03
                )
        for x in (np.zeros(100), np.arange(100), np.full(100, np.nan)):
            self.assertIsNone(estimate(x, 20, "br"))
        self.assertIsNone(estimate(np.sin(2 * np.pi * 1.3 * t), 60, "br"))

    def test_coverage(self):
        tr = Track("pr", np.arange(11), [70] * 6 + [0] * 5)
        self.assertIsNone(Target("hr", tr).rate(0, 10))
        self.assertEqual(Target("hr", tr).rate(0, 5), 70)
        with self.assertRaises(ValueError):
            Target("br", tr).rate(0, 10)
        rows = [Row("A", 4, "br", 0, 10, v, 15, None, 0) for v in (12, 16, None)]
        n, mae, rmse = summary(rows)
        self.assertEqual((n, mae), (2, 2))
        self.assertAlmostEqual(rmse, np.sqrt(5))
        self.assertEqual(summary(rows[2:]), (0, None, None))

    def test_harmonic_and_stop(self):
        class Source:
            hz, count, paths = 20, 800, []

            def run(self, pipe, end, seconds, cancel):
                t = np.arange(end + 1) / self.hz
                return ({4: np.sin(2 * np.pi * 0.3 * t), 6: np.sin(2 * np.pi * 1.2 * t)},)

        args = (Source(), Pipeline(), [4, 6], [Target("br"), Target("hr")], 20, 5)
        rows = evaluate(*args, lambda: False, lambda i, n: None)
        self.assertEqual(rows[1].harmonic, 4)
        self.assertAlmostEqual(rows[1].estimate, 72, delta=0.1)
        self.assertIsNone(rows[1].error)
        done = []
        self.assertEqual(evaluate(*args, lambda: bool(done), lambda i, n: done.append(i)), [])
        self.assertEqual(done, [1])

    def test_full_record(self):
        src = Recording(None, "numpy")
        progress = []
        targets = [Target(k, synthetic=True, slot="demo") for k in ("br", "hr")]

        def run(stop=False):
            return evaluate(
                src,
                Pipeline(),
                [4, 6],
                targets,
                20,
                5,
                lambda: stop,
                lambda i, n: progress.append((i, n)),
            )

        self.assertEqual(run(True), [])
        rows = run()
        self.assertEqual(progress[-1], (12, 12))
        self.assertEqual(rows[-1].end_s, 75)
        for part in (rows[::2], rows[1::2]):
            n, mae, rmse = summary(part)
            self.assertEqual(n, 12)
            self.assertLess(rmse, 0.2)
        with TemporaryDirectory() as folder:
            p = Path(folder) / "out.csv"
            export(p, rows, targets, 20, 5)
            with p.open(encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))), 24)
            with self.assertRaises(FileExistsError):
                export(p, rows, targets, 20, 5)
        src.paths = [Path("example.bin")]
        with self.assertRaises(ValueError):
            run()
