"""Cycle all laboratory modes and temporary archives using synthetic inputs only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from unittest.mock import patch
import sys

from mmwavelab.lab import Lab
from mmwavelab.theme import Qt, C, W
from mmwavelab.workspace import Studio


def main(seconds=120):
    app = W.QApplication([])
    app.setStyle("Fusion")
    w = Studio()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    start = perf_counter()
    count = stopped = 0
    completed = [0] * 5
    try:
        with TemporaryDirectory() as tmp:
            while perf_counter() - start < seconds or not all(completed):
                d = Lab(w, Path(tmp))
                d.setAttribute(Qt.WA_DontShowOnScreen)
                d.show()
                mode = count % 5
                d.switch(mode)
                if mode == 3:
                    d.widgets["method"].setCurrentIndex(count % 2)
                d.start()
                if count % 7 == 0:
                    d.start()
                    stopped += 1
                end = perf_counter() + 45
                while d.job:
                    app.processEvents()
                    if perf_counter() > end:
                        raise TimeoutError("worker stalled")
                    sleep(0.004)
                if count % 7:
                    assert d.data, d.note.text()
                    d.grab()
                    with patch.object(W.QInputDialog, "getText", return_value=("test", True)):
                        d.archive()
                    saved = d.data
                    d.switch(5)
                    assert d.data == saved and d.restore_btn.isEnabled()
                    d.restore()
                    assert d.mode == mode and d.format.isEnabled()
                    completed[mode] += 1
                else:
                    assert not d.data
                d.close()
                d.deleteLater()
                C.QCoreApplication.sendPostedEvents(None, C.QEvent.DeferredDelete)
                assert not w.findChildren(Lab)
                count += 1
        print(
            "seconds",
            round(perf_counter() - start, 2),
            "cycles",
            count,
            "cancelled",
            stopped,
            "completed by mode",
            completed,
        )
    finally:
        w.close()


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 120)
