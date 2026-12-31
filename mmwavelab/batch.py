"""Repeatable offline evaluation without a Qt window."""
import argparse
from pathlib import Path
from .evaluation import Target, evaluate, export
from .imports import Capture, Profile
from .pipeline import Pipeline
from .plugins import load
from .report import report
from .recording import Recording
from .workflows import load_workflow, parse


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--workflow", type=Path)
    parser.add_argument("--plugin", type=Path, action="append", default=[])
    parser.add_argument("--targets", nargs=2, choices=("br", "hr"), default=("br", "hr"))
    parser.add_argument("--methods", nargs=2, default=("spectrum", "spectrum"))
    parser.add_argument("--window", type=int, choices=(10, 20, 30), default=20)
    parser.add_argument("--step", type=int, choices=(1, 2, 5, 10), default=5)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.demo == bool(args.files) or (args.files and not args.profile):
        parser.error("Choose --demo or files with --profile")
    for file in args.plugin:
        load(file)
    profile = Profile.load(args.profile) if args.files else None
    state = load_workflow(args.workflow) if args.workflow else None
    args.out.mkdir()
    failed = 0
    for i, file in enumerate(args.files or [None], 1):
        try:
            capture = Capture([file], profile) if file else None
            if capture and capture.tail:
                raise ValueError("Incomplete frame")
            src = Recording(capture)
            pipe, pins = parse(state, src.hz) if state else (Pipeline(), [4, 6])
            pipe.check_rate(src.hz)
            targets = [
                Target(k, synthetic=args.demo, slot="demo" if args.demo else "none", method=m)
                for k, m in zip(args.targets, args.methods)
            ]
            rows = evaluate(
                src, pipe, pins, targets, args.window, args.step, lambda: False, lambda i, n: None
            )
            export(args.out / f"{i:04}.csv", rows, targets, src.hz, args.step)
            report(args.out / f"{i:04}.md", rows, targets, src.hz, args.step)
            print(i, "OK", len(rows) // 2)
        except Exception as exc:
            failed += 1
            print(i, "FAILED", type(exc).__name__, str(exc))
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
