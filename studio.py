"""Launch mmWaveLab. Pass --demo for synthetic data or a frame-aligned input."""
import argparse
from pathlib import Path
import sys

from mmwavelab.workspace import Studio, W
from mmwavelab.plugins import load
from mmwavelab.imports import Capture, Profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*")
    parser.add_argument("--profile", type=Path, help="JSON capture settings saved by the import wizard")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument(
        "--plugin", action="append", type=Path, default=[], help="Run trusted local Python plugin"
    )
    args = parser.parse_args()
    for plugin in args.plugin:
        load(plugin)
    if args.demo and (args.files or args.profile):
        parser.error("--demo cannot be combined with file inputs")
    if args.profile and not args.files:
        parser.error("--profile requires input files")
    path = args.files[0] if args.files else None
    if any(not item.is_file() for item in args.files):
        parser.error("Input file not found")
    if args.profile or len(args.files) > 1:
        try:
            path = Capture(args.files, Profile.load(args.profile) if args.profile else Profile())
        except Exception as exc:
            parser.error(str(exc))
        if path.tail:
            parser.error("Incomplete last frame. Inspect files in the import wizard.")
    app = W.QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    win = Studio(None if args.demo else path)
    screen = app.primaryScreen().availableGeometry()
    win.resize(min(1490, screen.width() - 30), min(920, screen.height() - 60))
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
