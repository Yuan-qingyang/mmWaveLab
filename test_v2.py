"""End-to-end tests with generated signals only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from mmwavelab import study, methods, events
from mmwavelab.inspect_signal import diagnose
from mmwavelab.pipeline import Pipeline
from mmwavelab.evaluation import Target, evaluate
from mmwavelab.research import transform
from mmwavelab.sdk import view_data


class TestV2(unittest.TestCase):
    def setUp(self):
        self.t = np.arange(900) / 20
        self.x = np.sin(2 * np.pi * 1.2 * self.t)

    def test_demodulation(self):
        phase = 0.2 * np.arange(400)
        z = 2 + 3j + 4 * np.exp(1j * phase)
        center, radius, err = methods.circle(z)
        self.assertAlmostEqual(center, 2 + 3j)
        self.assertAlmostEqual(radius, 4)
        self.assertLess(err, 1e-10)
        cube = np.tile((z - center)[:, None, None], (1, 12, 20))
        pipe = Pipeline()
        for key in sorted(methods.IQ):
            pipe.add(key, 6)
        y = pipe.evaluate(cube)
        for i, node in pipe.nodes.items():
            if node.kind in methods.IQ:
                self.assertEqual(node.parent, 1)
            if node.kind == "exact_dacm":
                np.testing.assert_allclose(y[i], phase, atol=1e-9)
        report = diagnose(cube, pipe.nodes[1].params, 20)
        np.testing.assert_allclose(report["locking"], 1)
        with self.assertRaises(ValueError):
            pipe.evaluate(phase)
        self.assertIsNone(diagnose(phase, {}, 20)["fit"])

    def test_rates(self):
        for method in ["ar", "welch", "czt", "music"]:
            with self.subTest(method=method):
                target = Target("hr", method=method)
                self.assertAlmostEqual(target.predict(self.x[:400], 20), 72, delta=1)
                self.assertIsNone(target.predict(self.x * 0, 20))

    def test_ridges(self):
        for kind in ("HHT", "SST"):
            t, f, db, ridge = transform(self.x[:400], 20, kind, "hr", 5, 10)
            self.assertEqual(db.shape, (len(f), len(t)))
            self.assertAlmostEqual(np.nanmedian(ridge), 1.2, delta=0.03)

    def test_exclusion_and_context(self):
        src, _ = study.synthetic(1)
        src.events = [events.Event(0, 10, "skip", True), events.Event(10, 30, "rest")]
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "events.json"
            events.save_events(file, src, src.events)
            self.assertEqual(events.read_events(file, src), src.events)
            src.count -= 1
            with self.assertRaises(ValueError):
                events.read_events(file, src)
            src.count += 1
        pipe = Pipeline()
        rows = evaluate(
            src, pipe, [4, 6], [Target("br"), Target("hr")], 10, 5, lambda: False, lambda *_: None
        )
        self.assertEqual(rows[0].start_s, 10)
        self.assertEqual(events.stratify(rows, src.events)[0][2], 3)
        self.assertEqual(len(src.run(pipe, 399, 10, lambda: False, clean=True)[1]), 200)
        self.assertEqual(len(src.run(pipe, 399, 10, lambda: False)[1]), 400)

    def test_groups(self):
        records = [study.Record(s, None, None) for s in "AABC"]
        for mode in ("loso", "group"):
            folds = study.folds(records, mode, 2)
            self.assertEqual(sorted(s for _, test in folds for s in test), list("ABC"))
            for train, test in folds:
                self.assertFalse(set(train) & set(test))
        records.append(study.Record("A", None, None, split="test"))
        with self.assertRaises(ValueError):
            study.folds(records, "holdout", 2)

    def test_held_out_labels_do_not_select_method(self):
        records = [study.Record("A", None, None), study.Record("B", None, None, split="test")]
        rows = [("A", 70, 70, 80), ("B", 60, 65, 60)]
        result = study.compare(records, rows, study.folds(records, "holdout", 2))
        self.assertEqual(result["subjects"][0][-2:], ["A", 5])
        self.assertEqual(len(result["samples"]), 1)

    def test_files_and_exports(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            table = folder / "local.csv"
            table.write_text("subject,radar,reference,scene\nA,a.npy,r.csv,=1\nB,b.npy,r.csv,sitting\n")
            for key in "ab":
                np.save(folder / (key + ".npy"), self.x)
            np.savetxt(
                folder / "r.csv",
                np.c_[np.arange(46), np.full(46, 72)],
                delimiter=",",
                header="time_s,hr",
                comments="",
            )
            records = study.manifest(table)
            data = study.observations(
                records,
                Pipeline(),
                [6, 6],
                "hr",
                ["spectrum", "welch"],
                20,
                5,
                lambda: False,
                lambda *_: None,
            )
            result = study.compare(records, data, study.folds(records, "loso", 2))
            out = folder / "stats"
            study.export(out, result, study.plots(result), {})
            self.assertTrue((out / "statistics.pdf").is_file())
            self.assertIn("'=1", (out / "windows.csv").read_text(encoding="utf8"))
            from openpyxl import load_workbook

            book = load_workbook(out / "results.xlsx", read_only=True)
            self.assertEqual(book["subjects"]["A2"].value, "A")
            book.close()

    def test_plugin_view(self):
        out = {1: self.x}
        with self.assertRaises(ValueError):
            view_data(lambda *_: np.ones(3), out, 20, [1, 1])

        def bad(nodes, *args):
            nodes[1][0] = 7

        with self.assertRaises(ValueError):
            view_data(bad, out, 20, [1, 1])
        self.assertEqual(self.x[0], 0)
