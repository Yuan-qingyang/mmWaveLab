import unittest
import numpy as np
from mmwavelab.pipeline import OPS, Pipeline, FS, apply


class PipelineTests(unittest.TestCase):
    def test_filters(self):
        p = Pipeline()
        t = np.arange(600) / FS
        x = np.sin(2 * np.pi * t)
        i = p.add("notch", 1, freq=1.0, quality=5)
        self.assertLess(np.std(apply(p.nodes[i], x)[300:]), 0.001)
        j = p.add("ema", 1, alpha=1.0)
        np.testing.assert_allclose(apply(p.nodes[j], x), x)
        k = p.add("savgol", 1)
        np.testing.assert_allclose(apply(p.nodes[k], t)[5:-5], t[5:-5])

    def test_all_nodes_short_recordings(self):
        for kind in OPS:
            p = Pipeline()
            if kind != "phase":
                p.add(kind, 6)
            p.validate()
            for length in (1, 2, 21):
                cube = np.exp(1j * np.random.default_rng(0).normal(size=(length, 12, 20)))
                for x in p.evaluate(cube).values():
                    self.assertEqual(x.shape, (length,))
                    self.assertTrue(np.isfinite(x).all())

    def test_default_branches(self):
        t = np.arange(600) / FS
        phase = 2 * np.sin(2 * np.pi * 0.25 * t) + 0.1 * np.sin(2 * np.pi * 1.25 * t)
        z = np.tile(np.exp(1j * phase)[:, None, None], (1, 12, 20))
        p = Pipeline()
        out = p.evaluate(z)
        for idx, want in ((4, 0.25), (6, 1.25)):
            x = out[idx][-400:]
            peak = np.fft.rfftfreq(len(x), 1 / FS)[np.argmax(abs(np.fft.rfft(x)))]
            self.assertAlmostEqual(peak, want, delta=0.03)
        p.nodes[5].enabled = False
        new = p.evaluate(z)
        np.testing.assert_equal(new[5], new[3])
        np.testing.assert_equal(new[4], out[4])

    def test_move_between_branches(self):
        p = Pipeline()
        p.move(5, 4, before=True)
        p.validate()
        self.assertEqual((p.nodes[4].parent, p.nodes[6].parent), (5, 3))
        i = p.add("mean", 3, insert=True)
        self.assertEqual(p.children(i), [5, 6])
        p.remove(i)
        p.validate()
        with self.assertRaises(ValueError):
            p.connect(4, 2)
        self.assertEqual(Pipeline(p.export()).export(), p.export())

    def test_invalid_config(self):
        p = Pipeline()
        p.nodes[5].parent = 6
        with self.assertRaises(ValueError):
            Pipeline(p.export())
        p = Pipeline()
        p.nodes[4].params["hi"] = 0.01
        with self.assertRaises(ValueError):
            Pipeline(p.export())

    def test_all_valid_single_moves(self):
        for i in range(2, 7):
            for j in range(1, 7):
                if i == j:
                    continue
                for before in (True, False):
                    if before and j == 1:
                        continue
                    p = Pipeline()
                    p.move(i, j, before)
                    p.validate()
                    self.assertEqual(
                        p.nodes[j].parent if before else p.nodes[i].parent, i if before else j
                    )
