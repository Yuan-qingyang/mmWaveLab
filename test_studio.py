"""Headless Qt interaction checks with the synthetic recording."""
from time import monotonic, sleep
import json
import unittest

import numpy as np
from studio import Studio, W
from mmwavelab.editor import Library
from mmwavelab.theme import C, Qt, P, G

if C.qVersion().startswith("6"):
    from PySide6.QtTest import QTest
else:
    from PyQt5.QtTest import QTest


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        self.w = Studio()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.addCleanup(self.w.close)
        self.wait()

    def wait(self, ms=45):
        start = monotonic()
        while monotonic() - start < ms / 1000 or self.w.pending or self.w.job is not None:
            self.app.processEvents()
            sleep(0.005)
            if monotonic() - start > 6:
                self.fail("Worker timeout")
        self.app.processEvents()

    def drag(self, widget, start, end):
        QTest.mousePress(widget, Qt.LeftButton, pos=start.toPoint())
        # Qt's native mouseMove may not be delivered to a hidden window.
        p = P(end)
        args = (C.QEvent.MouseMove, p, p, p, Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
        self.app.sendEvent(widget, G.QMouseEvent(*args))
        QTest.mouseRelease(widget, Qt.LeftButton, pos=end.toPoint())
        self.wait()

    def test_annotations_dashboard_and_console(self):
        from mmwavelab.dashboard import Dashboard, Console
        from mmwavelab.inspect_signal import Inspector
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path

        w = self.w
        d = Inspector(w)
        d.add()
        self.assertEqual(len(w.source.events), 1)
        w.grab()
        d.close()
        w.add("circle")
        self.wait()
        self.assertEqual(w.pipe.nodes[w.pins[1]].kind, "circle")
        deck = w.deck = Dashboard(w)
        deck.setAttribute(Qt.WA_DontShowOnScreen)
        deck.show()
        self.wait()
        self.assertEqual(len(deck.panels[0][4][0].getData()[1]), 200)
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "deck.json")
            with patch.object(W.QFileDialog, "getSaveFileName", return_value=(path, "")):
                deck.layout_file(True)
            deck.add_chart()
            with patch.object(W.QFileDialog, "getOpenFileName", return_value=(path, "")):
                deck.layout_file(False)
            self.assertEqual(len(deck.panels), 2)
        console = Console(w)
        console.execute()
        self.assertIn("20", console.log.toPlainText())
        self.assertFalse(np.shares_memory(console.env["b"], w.snapshot_outputs[w.pins[1]]))
        console.close()

    def test_lab_apply_and_restore(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from mmwavelab.lab import Lab

        w = self.w
        with TemporaryDirectory() as tmp:
            d = Lab(w, tmp)
            d.setAttribute(Qt.WA_DontShowOnScreen)
            d.show()
            d.widgets["xs"].setText("0.7")
            d.widgets["ys"].setText("3")
            d.start()
            start = monotonic()
            while d.job:
                self.wait()
                self.assertLess(monotonic() - start, 30)
            self.assertEqual(len(d.rows), 2, d.note.text())
            with patch.object(W.QInputDialog, "getText", return_value=("example", True)):
                d.archive()
            d.choose_best()
            self.assertTrue(d.apply_btn.isEnabled())
            d.apply_row()
            self.wait()
            self.assertEqual(w.pipe.nodes[6].params["order"], 3)
            w.undo()
            self.wait()
            self.assertEqual(w.pipe.nodes[6].params["order"], 4)
            d.switch(5)
            self.assertEqual(d.history.count(), 1)
            d.restore()
            self.assertEqual(d.val("xs"), "0.7")
            self.assertEqual(d.val("ys"), "3")
            self.assertTrue(d.format.isEnabled())
            self.assertEqual(d.mode, 0)
            self.assertFalse(d.data)
            d.close()

    def test_live_start_stop(self):
        from mmwavelab.live_ui import Monitor

        w = self.w
        d = Monitor(w)
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        self.addCleanup(d.reject)
        d.toggle()
        start = monotonic()
        while d.scopes.data is None:
            self.wait()
            self.assertLess(monotonic() - start, 6)
        d.change_bin(9)
        self.assertEqual(w.pipe.nodes[1].params["bin"], 8)
        d.toggle()
        while d.source is not None:
            self.wait()
            self.assertLess(monotonic() - start, 8)
        self.assertTrue(d.run.isEnabled())

    def test_theme_roundtrip(self):
        from unittest.mock import patch
        from mmwavelab import theme

        w = self.w
        original = theme.light
        self.addCleanup(setattr, theme, "light", original)
        before = w.snapshot()
        with patch.object(theme, "settings") as settings:
            for active in (not original, original):
                w.theme_btn.click()
                self.wait()
                self.assertEqual(theme.light, active)
                self.assertIn("#f1f5fa" if active else "#0b1019", w.styleSheet())
                settings.setValue.assert_called_with("theme", "light" if active else "dark")
                self.assertEqual(w.snapshot(), before)

    def test_review_seek_and_invalidate(self):
        from mmwavelab.evaluation_ui import Evaluation
        from mmwavelab.evaluation import Target, Row

        w = self.w
        d = Evaluation(w)
        d.targets = [Target("hr", synthetic=True)] * 2
        d.display(
            [
                Row(k, 6, "hr", i / 20, 20 + i / 20, 70 + i / 100, 70, None, 1)
                for i in range(900)
                for k in "AB"
            ]
        )
        self.assertEqual(d.model.rowCount(), 1800)
        d.channel.setCurrentIndex(2)
        d.rank.setCurrentIndex(1)
        d.condition.setCurrentIndex(1)
        d.threshold.setValue(7)
        self.assertEqual(d.model.rowCount(), 200)
        d.jump(0, 0)
        self.wait()
        self.assertEqual(w.pos, 1298)
        again = Evaluation(w)
        self.assertEqual(again.model.rowCount(), 200)
        self.assertEqual(again.model.rows[0].pin, "B")
        self.assertEqual(again.model.rows[0].start_s, 899 / 20)
        w.install_source(w.source)
        self.wait()
        self.assertFalse(Evaluation(w).rows)

    def test_assessment_and_seek(self):
        from mmwavelab.evaluation_ui import Evaluation

        w = self.w
        d = Evaluation(w)
        d.start()
        start = monotonic()
        while d.job:
            self.wait()
            self.assertLess(monotonic() - start, 10)
        self.assertEqual(len(d.rows), 24)
        self.assertEqual(d.metrics[0][3].text(), "12/12")
        d.jump(2, 0)
        self.wait()
        self.assertEqual(w.pos, 499)
        self.assertEqual(w.window.currentText(), "20 s")
        w.compare_branch()
        self.wait()
        d = Evaluation(w)
        self.assertEqual([d.options[s.currentIndex()].kind for s in d.selectors], ["hr", "hr"])

    def test_reference_preview(self):
        from mmwavelab.reference_ui import Alignment
        from pathlib import Path

        w = self.w
        before = json.dumps(w.snapshot())
        d = Alignment(w)
        d.demo()
        d.rows[1][2].setValue(0.123)
        d.apply()
        self.wait()
        self.assertTrue(w.show_refs)
        self.assertEqual(len(w.scopes.plots), 4)
        w.refs[1].paths = (Path("sample.csv"),)
        self.assertTrue(w.protected(Path("sample.csv")))
        self.assertEqual(json.dumps(w.snapshot()), before)
        for mode in (1, 2, 0):
            w.set_mode(mode)
            self.wait()
            self.assertTrue(all(r.height() > 0 for r in w.scopes.plots))
        d = Alignment(w)
        d.zero(1)
        d.replace(0, None)
        self.wait()
        self.assertEqual(len(w.scopes.plots), 3)
        d.reject()
        self.assertEqual(w.refs[1].offset, 0.123)
        self.assertIsNotNone(w.refs[0])
        Alignment(w).hide_tracks()
        self.assertFalse(w.show_refs)
        self.assertTrue(w.protected(Path("sample.csv")))
        w.install_source(w.source)
        self.wait()
        self.assertFalse(any(w.refs))

    def test_list_drag_and_undo(self):
        w = self.w
        self.assertEqual(w.pos, 199)
        self.drag(w.flow, w.flow.rows[5].center(), w.flow.rows[4].center() - P(0, 13))
        self.assertEqual(w.pipe.nodes[4].parent, 5)
        w.undo_btn.click()
        self.assertEqual(w.pipe.nodes[4].parent, 3)
        w.redo_btn.click()
        self.assertEqual(w.pipe.nodes[4].parent, 5)
        w.power.click()
        self.assertFalse(w.pipe.nodes[5].enabled)
        w.add("hampel", branch=True)
        w.pin(0, w.selected)
        w.delete.click()
        self.wait()
        self.assertEqual(w.pins[0], 5)

    def test_compare_and_template(self):
        from tempfile import TemporaryDirectory
        from mmwavelab.hub import Hub, Presets

        w = self.w
        w.select(5)
        w.compare_branch()
        self.wait()
        self.assertEqual(w.pins, [6, 8])
        np.testing.assert_allclose(*w.scopes.data)
        w.param("lag", 3)
        self.wait()
        self.assertFalse(np.allclose(*w.scopes.data))
        self.assertEqual(w.pipe.nodes[5].params["lag"], 1)
        with TemporaryDirectory() as folder:
            presets = Presets(folder)
            presets.save("experiment", w.snapshot())
            w.undo()
            self.assertEqual(w.pipe.nodes[7].params["lag"], 1)
            before = w.pos
            dlg = Hub(w, 0, presets)
            dlg.apply(next(presets.entries())[2])
            self.assertEqual(w.pos, before)
            self.assertEqual(w.pipe.nodes[7].params["lag"], 3)
            w.undo()
            w.redo()
            self.assertEqual(w.pipe.nodes[7].params["lag"], 3)

    def test_rewire(self):
        w = self.w
        w.tabs[1].click()
        self.wait()
        c = w.canvas

        def port(i, out):
            return c.port(i, out) * c.zoom + c.pan

        self.drag(c, port(2, True), port(5, False))
        self.assertEqual(w.pipe.nodes[5].parent, 2)
        self.assertEqual(w.pipe.nodes[6].parent, 5)
        old = c.positions[4]
        center = c.rect_for(4).center() * c.zoom + c.pan
        self.drag(c, center, center + P(20, 14))
        self.assertNotEqual(c.positions[4], old)
        state = json.loads(json.dumps(w.snapshot()))
        w.tabs[2].click()
        w.tabs[0].click()
        w.restore(state)
        self.assertEqual(state, w.snapshot())

    def test_slider_linked_plots(self):
        w = self.w
        first = w.scopes.data[1].copy()
        w.sliders["lo"].setValue(109)
        self.wait()
        self.assertEqual(w.pipe.nodes[6].params["lo"], 1.1)
        self.assertFalse(np.allclose(first, w.scopes.data[1]))
        w.selectors[0].setCurrentIndex(1)
        self.wait()
        self.assertEqual(w.pins[0], 2)
        r = w.scopes.plots[3]
        QTest.mouseClick(w.scopes, Qt.LeftButton, pos=r.center().toPoint())
        self.wait()
        self.assertIn(w.scopes.bin, (9, 10))
        self.assertEqual(w.selected, 1)
        QTest.mouseClick(
            w.scopes, Qt.LeftButton, pos=(w.scopes.boxes[1].topRight() + P(-22, 19)).toPoint()
        )
        self.assertEqual(w.scopes.focused, 1)
        w.escape()
        self.assertIsNone(w.scopes.focused)

    def test_seek_and_play(self):
        w = self.w
        w.scrub(0)
        self.wait()
        self.assertEqual(len(w.scopes.data[0]), 1)
        w.go.click()
        until = monotonic() + 0.32
        while monotonic() < until:
            self.app.processEvents()
            sleep(0.005)
        w.go.click()
        self.wait()
        self.assertGreater(w.pos, 1)
        for i in [88, 333, 500, 15, 900]:
            w.seek.setValue(i)
            QTest.qWait(6)
        self.wait()
        self.assertAlmostEqual(w.scopes.stop, 900 * 0.05)
        self.assertEqual(len(w.scopes.data[1]), 200)

    def test_import_wizard(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from mmwavelab.import_dialog import ImportDialog
        from mmwavelab.workspace import Recording

        w = self.w
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "signals.npz"
            t = np.arange(500) / 25
            x = np.sin(2 * np.pi * 1.2 * t)
            np.savez(path, phase=x)
            dialog = ImportDialog(w, [path])
            dialog.hz.setValue(25)
            dialog.preview()
            self.assertIsNotNone(dialog.capture, dialog.report.text())
            w.install_source(Recording(dialog.capture))
            self.wait()
            self.assertTrue(w.scopes.single)
            self.assertEqual(w.scopes.freq[-1], 12.5)
            np.testing.assert_allclose(w.scopes.raw, x[:250])
            self.assertAlmostEqual(w.scopes.stop, 9.96)
            w.select(1)
            self.assertFalse(w.sliders)
            w.window.setCurrentIndex(3)
            w.scrub(499)
            self.wait()
            self.assertEqual(len(w.scopes.data[0]), 500)
            w.install_source(Recording(None))
            self.wait()
            self.assertFalse(w.scopes.single)

    def test_search_and_insert(self):
        w = self.w
        dlg = Library(w)
        dlg.search.setText("median")
        dlg.set_branch(1)
        dlg.choose_first()
        self.assertEqual(dlg.choice, "median")
        self.assertTrue(dlg.branch)
        w.select(3)
        w.add(dlg.choice, dlg.branch)
        self.wait()
        self.assertEqual(w.pipe.children(3), [4, 5, 7])
        w.undo()
        self.assertEqual(w.pipe.children(3), [4, 5])

    def test_ab_example(self):
        from pathlib import Path

        w = self.w
        path = Path(__file__).parent / "examples" / "phase_difference.json"
        w.restore(json.loads(path.read_text(encoding="utf8")))
        self.wait()
        self.assertFalse(np.allclose(*w.scopes.data))
        w.select(5)
        w.toggle()
        self.wait()
        np.testing.assert_allclose(*w.scopes.data)
