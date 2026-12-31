"""Repeat GUI reviews and verify long records without user files or network I/O."""
from time import perf_counter, sleep
from mmwavelab.theme import W, Qt, C
from mmwavelab.workspace import Studio
from mmwavelab.evaluation_ui import Evaluation
from mmwavelab.evaluation import Row, Target
import sys


def main(seconds=90):
    app = W.QApplication([])
    app.setStyle("Fusion")
    w = Studio()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()

    def wait(check):
        until = perf_counter() + 20
        while check():
            app.processEvents()
            if perf_counter() > until:
                raise TimeoutError("worker stalled")
            sleep(0.002)
        app.processEvents()

    def dispose(d):
        d.deleteLater()
        C.QCoreApplication.sendPostedEvents(None, C.QEvent.DeferredDelete)

    try:
        wait(lambda: w.pending or w.job)
        d = Evaluation(w)
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        d.targets = [Target("hr", synthetic=True)] * 2
        rows = [
            Row(k, 6, "hr", i, i + 20, 75 + i % 13 if i % 53 else None, 75, None, i % 7)
            for i in range(36000)
            for k in "AB"
        ]
        start = perf_counter()
        d.display(rows)
        assert d.model.rowCount() == 72000
        d.rank.setCurrentIndex(1)
        d.channel.setCurrentIndex(2)
        d.condition.setCurrentIndex(2)
        app.processEvents()
        d.grab()
        assert d.model.rowCount() == 680 and d.model.rows[-1].start_s == 35987
        print(
            "72000 rows display, sort, filter, paint seconds",
            round(perf_counter() - start, 3),
            flush=True,
        )
        d.reject()
        dispose(d)
        start = perf_counter()
        i = 0
        while perf_counter() - start < seconds:
            d = Evaluation(w)
            d.setAttribute(Qt.WA_DontShowOnScreen)
            d.show()
            d.step.setCurrentIndex(i % 4)
            d.start()
            if i % 5 == 0:
                d.start()
            wait(lambda: d.job)
            if i % 5 == 0:
                assert not d.rows and not d.save.isEnabled()
                d.reject()
            else:
                assert d.rows
                d.channel.setCurrentIndex(i % 2 + 1)
                d.rank.setCurrentIndex(1)
                d.grab()
                r = d.model.rows[0]
                d.jump(0, 0)
                wait(lambda: w.pending or w.job)
                assert w.pos == round(r.end_s * w.source.hz) - 1
                again = Evaluation(w)
                assert again.model.rows[0] is r
                dispose(again)
            dispose(d)
            assert not w.findChildren(Evaluation)
            i += 1
        print(
            "seconds",
            round(perf_counter() - start, 2),
            "cycles",
            i,
            "cancelled",
            (i + 4) // 5,
            "remaining dialogs",
            len(w.findChildren(Evaluation)),
        )
    finally:
        w.close()


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 90)
