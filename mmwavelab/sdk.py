"""Generate an extension or run a synthetic contract check on trusted code."""
import argparse
from pathlib import Path
import numpy as np
from .pipeline import Pipeline
from .evaluation import Target
from .plugins import OPS, ESTIMATORS, VIEWS, load

TEMPLATE = '''"""Local mmWaveLab example. Rename the keys before distributing."""
API = 1


def gain(x, fs, scale):
    return x * scale


def difference(nodes, fs, pins):
    a, b = pins
    return nodes[a] - nodes[b]


def register(api):
    api.algorithm("local.scale", "Local gain", gain, {"scale": ("Gain", 1., 0., 10., .1)})
    api.view("local.diff", "A minus B", difference)
'''


def view_data(fn, outputs, fs, pins):
    samples = {k: y.copy() for k, y in outputs.items()}
    for y in samples.values():
        y.setflags(write=False)
    result = np.asarray(fn(samples, fs, tuple(pins)))
    if (
        result.shape != outputs[pins[0]].shape
        or result.dtype.kind not in "iuf"
        or not np.isfinite(result).all()
    ):
        raise ValueError("看板插件必须返回等长有限实数序列")
    return result


def check(path):
    extension = load(path)
    for n in (1, 21, 400):
        t = np.arange(n) / 20
        x = np.sin(2 * np.pi * 0.25 * t) + 0.12 * np.sin(2 * np.pi * 1.2 * t)
        pipe = Pipeline()
        for table, key, _ in extension.entries:
            if table is OPS:
                pipe.add(key, 3)
        out = pipe.evaluate(x, fs=20)
        for table, key, value in extension.entries:
            if table is VIEWS:
                view_data(value[1], out, 20, [4, 6])
            if table is ESTIMATORS and n == 400:
                for kind in ("hr", "br"):
                    Target(kind, method=key).predict(x, 20)
    return extension.detail()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "check"])
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "--trusted", action="store_true", help="execute audited code with full local permissions"
    )
    args = parser.parse_args()
    if args.action == "init":
        with args.path.open("x", encoding="utf8") as file:
            file.write(TEMPLATE)
    elif args.trusted:
        print("Checked (file adapters registration only):", check(args.path))
    else:
        parser.error("Review the plugin, then supply --trusted to run it.")


if __name__ == "__main__":
    main()
