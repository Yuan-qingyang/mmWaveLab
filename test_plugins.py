import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
from mmwavelab import plugins
from mmwavelab.pipeline import Pipeline


class PluginTests(unittest.TestCase):
    def setUp(self):
        for table in (
            plugins.OPS,
            plugins.FUNCTIONS,
            plugins.EXPORTERS,
            plugins.SOURCES,
            plugins.LOADED,
            plugins.ESTIMATORS,
        ):
            saved = patch.dict(table)
            saved.start()
            self.addCleanup(saved.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_estimator(self):
        from mmwavelab.evaluation import Target

        extension = plugins.load(Path(__file__).parent / "examples/autocorrelation.py")
        target = Target("hr", method="example.acf")
        self.assertAlmostEqual(target.predict(np.sin(2 * np.pi * np.arange(400) / 16), 20), 75)
        extension.toggle()
        self.assertNotIn("example.acf", plugins.ESTIMATORS)
        extension.toggle()
        registry = plugins.Registry()
        registry.estimator("bad.rate", "bad", lambda *args: np.nan)
        registry.commit()
        with self.assertRaises(ValueError):
            Target("br", method="bad.rate").predict([1, 2], 20)

    def test_gain(self):
        example = Path(__file__).parent / "examples/gain.py"
        plugins.load(example)
        p = Pipeline()
        i = p.add("lab.gain", 1, gain=2.5)
        y = Pipeline(p.export()).evaluate(np.full((6, 12, 20), 1j))
        np.testing.assert_allclose(y[i], y[1] * 2.5)
        with self.assertRaises(ValueError):
            plugins.load(example)

    def test_atomic(self):
        path = self.root / "plugin.py"
        path.write_text(
            "API=1\ndef register(api):\n api.exporter('.tmp','test',print)\n api.exporter('.csv','duplicate',print)"
        )
        with self.assertRaises(ValueError):
            plugins.load(path)
        self.assertNotIn(".tmp", plugins.EXPORTERS)

    def test_toggle(self):
        ext = plugins.load(Path(__file__).parent / "examples/gain.py")
        with self.assertRaises(ValueError):
            ext.toggle({"lab.gain"})
        self.assertTrue(ext.enabled)
        ext.toggle()
        self.assertNotIn("lab.gain", plugins.OPS)
        ext.toggle()
        self.assertIn("lab.gain", plugins.FUNCTIONS)

    def test_cache_scope(self):
        from mmwavelab.workspace import Recording

        calls = []
        r = plugins.Registry()

        def observe(x, fs):
            calls.append(len(x))
            return x

        r.algorithm("test.count", "count", observe)
        r.commit()
        p = Pipeline()
        i = p.add("test.count", 4)
        rec = Recording(None)

        def run(pos):
            y = rec.run(p, pos, 10, lambda: False)
            np.testing.assert_allclose(y[0][i], y[0][4])

        run(100)
        p.nodes[6].params["lo"] = 1.2
        run(100)
        self.assertEqual(calls, [101])
        p.nodes[4].params["lo"] = 0.2
        run(100)
        run(101)
        self.assertEqual(calls, [101, 101, 102])

    def test_invalid_output(self):
        r = plugins.Registry()
        r.algorithm("bad", "bad", lambda x, fs: x[:-1])
        r.commit()
        p = Pipeline()
        p.add("bad", 2)
        with self.assertRaises(ValueError):
            p.evaluate(np.ones((5, 12, 20)))

    def test_csv(self):
        t = np.arange(20) * 0.05
        p = self.root / "out.csv"
        plugins.EXPORTERS[".csv"][1](p, t, t, -t)
        np.testing.assert_allclose(np.loadtxt(p, skiprows=1, delimiter=","), np.column_stack([t, t, -t]))

    def test_custom_source(self):
        from studio import Studio
        from mmwavelab.workspace import Recording

        r = plugins.Registry()
        r.source(".example", "test", lambda path, front: (3, lambda i: np.full((12, 20), i * 1j)))
        r.commit()
        np.testing.assert_allclose(Recording(Path("sample.example")).read(2), 2j)
