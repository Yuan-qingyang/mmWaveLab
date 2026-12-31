"""Independent synthetic checks of research computations and exports."""
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from mmwavelab.archive import Archive
from mmwavelab.evaluation import Target, evaluate, summary
from mmwavelab.figures import figure, render, csv_bytes
from mmwavelab.pipeline import Pipeline
from mmwavelab.recording import Recording
from mmwavelab.research import run_trials, variant, values, transform, analyze


class LabChecks(unittest.TestCase):
    def setUp(self):
        self.source = Recording(None, "numpy")
        self.pipe = Pipeline()
        self.cfg = dict(
            mode=0,
            window=20,
            step=5,
            x="6.lo",
            xs="0.8,1.0",
            y="6.order",
            ys="2,4",
            pin=1,
            fs=20,
            mm=150,
            font=9,
            title="Synthetic",
            metric="mae",
            pos=595,
            paper=0,
            bin=8,
        )
        self.target = Target("hr", synthetic=True)

    def trials(self, **kwargs):
        return run_trials(
            self.source,
            self.pipe,
            6,
            self.target,
            {**self.cfg, **kwargs},
            lambda: False,
            lambda *_: None,
        )

    def test_sweep_matches_independent_run(self):
        before = self.pipe.export()
        rows = self.trials()
        self.assertEqual(len(rows), 5)
        self.assertEqual(self.pipe.export(), before)
        self.assertAlmostEqual(rows[0]["mae"], rows[3]["mae"])
        self.assertEqual(rows[0]["paired"], 12)
        trial = variant(self.pipe, rows[2]["change"])
        result = evaluate(
            self.source,
            trial,
            [4, 6],
            [Target("br"), self.target],
            20,
            5,
            lambda: False,
            lambda *_: None,
        )
        self.assertAlmostEqual(rows[2]["mae"], summary(result[1::2])[1])
        self.assertAlmostEqual(rows[2]["delta"], rows[2]["mae"] - rows[0]["mae"])
        self.assertEqual(
            len(list(csv.DictReader(io.StringIO(csv_bytes({"rows": rows}).decode("utf-8-sig"))))), 5
        )

    def test_duration_and_ablation(self):
        trial = self.trials(y="window_s", ys="10,30")
        self.assertEqual({r["windows"] for r in trial}, {10})
        self.assertTrue(all(r["delta"] is None for r in trial[1:]))
        self.pipe.nodes[5].enabled = False
        rows = self.trials(mode=1)
        self.assertEqual([r["change"]["off"] for r in rows[1:]], [2, 3, 6])
        self.assertFalse(self.pipe.nodes[5].enabled)

    def test_bins(self):
        rows = self.trials(mode=2, step=10)
        self.assertEqual(len(rows), 21)
        self.assertEqual(max(rows[1:], key=lambda row: row["magnitude"])["change"]["1.bin"], 8)
        self.source.single = True
        with self.assertRaises(ValueError):
            self.trials(mode=2)

    def test_validation_and_cancel(self):
        for text in ("1,,3", "nan", "inf", "", "bad"):
            with self.assertRaises(ValueError):
                values(text)
        for opts in (
            dict(ys="1.3"),
            dict(xs="4"),
            dict(x="4.hi"),
            dict(y="6.lo"),
            dict(y="window_s", ys="31"),
        ):
            with self.assertRaises(ValueError):
                self.trials(**opts)
        self.assertIsNone(
            run_trials(self.source, self.pipe, 6, self.target, self.cfg, lambda: True, lambda *_: None)
        )
        self.target = Target("hr")
        self.assertIsNone(self.trials()[0]["mae"])

    def test_tone_and_chirp(self):
        t = np.arange(600) / 20
        for method in ("STFT", "CWT"):
            times, f, p, r = transform(np.sin(2 * np.pi * 1.25 * t), 20, method, "hr", 5, 4)
            self.assertAlmostEqual(np.median(r[(times > 10) & (times < 26)]), 1.25, delta=0.06)
            self.assertEqual(p.shape, (len(f), len(times)))
            self.assertTrue(np.isfinite(p).all())
            self.assertTrue(np.isnan(transform(t * 0, 20, method, "hr", 5, 0)[3]).all())
            ridge = transform(np.sin(2 * np.pi * (0.95 * t + 0.012 * t * t)), 20, method, "hr", 5, 0)[3]
            self.assertGreater(
                np.nanmedian(ridge[len(ridge) // 2 :]), np.nanmedian(ridge[: len(ridge) // 2]) + 0.18
            )
        with self.assertRaises(ValueError):
            transform(t[:50], 20, "STFT", "hr", 5, 0)

    def test_plot_files(self):
        data = analyze(
            self.source,
            self.pipe,
            [4, 6],
            self.target,
            {**self.cfg, "mode": 4},
            lambda: False,
            lambda *_: None,
        )
        fig = figure(data, {**self.cfg, "mode": 4})
        self.assertIn(b"<svg", render(fig, "svg", 120))
        self.assertTrue(render(fig, "pdf", 120).startswith(b"%PDF"))
        self.assertTrue(render(fig, "png", 150).startswith(b"\x89PNG"))
        self.assertEqual(len(csv_bytes(data).splitlines()), 401)

    def test_archive(self):
        with TemporaryDirectory() as folder:
            db = Archive(Path(folder) / "archive.db")
            state = {"nodes": self.pipe.export()}
            idx = db.save("run", self.cfg, state, b"image", b"csv")
            other = Archive(db.path)
            record, image, results = other.read(idx)
            self.assertEqual((record["state"], image, results), (state, b"image", b"csv"))
            self.assertEqual(other.entries()[0][0], idx)
            other.delete(idx)
            with self.assertRaises(ValueError):
                db.read(idx)
            self.assertFalse(db.entries())
