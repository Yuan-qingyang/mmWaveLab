"""Repeatable offline evaluation without a Qt window."""
import argparse
import csv
import math
from .reference import read_table
from .diagnostics import detail, paired
from .evaluation import summary
from pathlib import Path
from .evaluation import Target, evaluate, export
from .imports import Capture, Profile
from .pipeline import Pipeline
from .plugins import load
from .report import report
from .recording import Recording
from .workflows import load_workflow, parse


def make_targets(args, file):
    tracks = {}
    if args.reference_dir:
        path = args.reference_dir / (file.stem + ".csv")
        for kind in set(args.targets):
            tr = read_table(path, kind, kind, "time_s")
            tr.offset = args.offset
            tr.ppm = args.ppm
            tracks[kind] = tr
    return [
        Target(
            k,
            track=tracks.get(k),
            synthetic=args.demo,
            slot="demo" if args.demo else "ref-" + k if tracks else "none",
            method=m,
        )
        for k, m in zip(args.targets, args.methods)
    ]


def summarize(index, rows, targets):
    comp = paired(rows, targets)
    for j, t in enumerate(targets):
        part = rows[j::2]
        n, mae, rmse = summary(part)
        d = detail(part)
        yield [
            index,
            part[0].pin,
            t.kind,
            t.method,
            len(part),
            n,
            n / len(part),
            mae,
            rmse,
            d.bias,
            d.p95,
            d.worst,
            d.worst_start,
            d.no_estimate,
            d.no_reference,
            comp.count if comp else 0,
            (comp.mae_a if j == 0 else comp.mae_b) if comp else None,
        ]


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
    parser.add_argument("--reference-dir", type=Path)
    parser.add_argument("--offset", type=float, default=0.0)
    parser.add_argument("--ppm", type=float, default=0.0)
    args = parser.parse_args(argv)
    if args.reference_dir:
        if args.demo or len({f.stem.casefold() for f in args.files}) != len(args.files):
            parser.error("Reference pairing requires unique input stems and file inputs")
        if not math.isfinite(args.offset) or not -50000 <= args.ppm <= 50000:
            parser.error("Invalid clock")
    elif args.offset or args.ppm:
        parser.error("Specify --reference-dir")
    if args.demo == bool(args.files) or (args.files and not args.profile):
        parser.error("Choose --demo or files with --profile")
    for file in args.plugin:
        load(file)
    profile = Profile.load(args.profile) if args.files else None
    state = load_workflow(args.workflow) if args.workflow else None
    args.out.mkdir()
    scores = []
    failed = 0
    for i, file in enumerate(args.files or [None], 1):
        try:
            capture = Capture([file], profile) if file else None
            if capture and capture.tail:
                raise ValueError("Incomplete frame")
            src = Recording(capture)
            pipe, pins = parse(state, src.hz) if state else (Pipeline(), [4, 6])
            pipe.check_rate(src.hz)
            targets = make_targets(args, file)
            rows = evaluate(
                src, pipe, pins, targets, args.window, args.step, lambda: False, lambda i, n: None
            )
            export(args.out / f"{i:04}.csv", rows, targets, src.hz, args.step)
            report(args.out / f"{i:04}.md", rows, targets, src.hz, args.step)
            scores.extend(summarize(i, rows, targets))
            print(i, "OK", len(rows) // 2)
        except Exception as exc:
            failed += 1
            scores.append([i, "FAILED"] + [""] * 15)
            print(i, "FAILED", type(exc).__name__, str(exc))
    with (args.out / "summary.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            "record,pin,kind,method,total,valid,coverage,mae,rmse,bias,p95_abs,max_abs,worst_start_s,no_estimate,no_reference,common_n,common_mae".split(
                ","
            )
        )
        writer.writerows(scores)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
