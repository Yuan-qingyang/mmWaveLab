"""Launch mmWaveLab. Pass --demo for synthetic data or a frame-aligned input."""
import argparse
from pathlib import Path
import sys

from mmwavelab.workspace import Studio, W
from mmwavelab.plugins import load

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument(
        "--plugin", action="append", type=Path, default=[], help="Run trusted local Python plugin"
    )
    args = parser.parse_args()
    for plugin in args.plugin:
        load(plugin)
    path = args.file
    if args.file and not args.file.is_file():
        parser.error("ADC file not found")
    app = W.QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    win = Studio(None if args.demo else path)
    screen = app.primaryScreen().availableGeometry()
    win.resize(min(1490, screen.width() - 30), min(920, screen.height() - 60))
    win.show()
    sys.exit(app.exec())
