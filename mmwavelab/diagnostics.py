"""Window-level diagnostics shared by the workbench and batch reports."""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Detail:
    bias: float | None
    p95: float | None
    worst: float | None
    worst_start: float | None
    no_estimate: int
    no_reference: int


def detail(rows):
    valid = [r for r in rows if r.error is not None]
    missing = sum(r.estimate is None for r in rows), sum(r.reference is None for r in rows)
    if not valid:
        return Detail(None, None, None, None, *missing)
    errors = np.array([r.error for r in valid])
    absolute = np.abs(errors)
    worst = valid[int(np.argmax(absolute))]
    return Detail(
        float(errors.mean()),
        float(np.percentile(absolute, 95)),
        abs(worst.error),
        worst.start_s,
        *missing,
    )


@dataclass(frozen=True)
class Comparison:
    count: int
    total: int
    mae_a: float
    mae_b: float
    wins_a: int
    wins_b: int

    def describe(self):
        return (
            f"共同有效 {self.count}/{self.total} 窗    ·    MAE   A {self.mae_a:.3f}   B {self.mae_b:.3f}"
            f"    ·    B − A {self.mae_b-self.mae_a:+.3f}    ·    误差较小   A {self.wins_a}   B {self.wins_b}   持平 {self.count-self.wins_a-self.wins_b}"
        )


def paired(rows, targets):
    a, b = targets
    if (
        a.kind != b.kind
        or a.track is not b.track
        or a.synthetic != b.synthetic
        or (a.track is None and not a.synthetic)
    ):
        return None
    # evaluate emits consecutive A/B rows, never pair by filtered table position.
    pairs = [
        (abs(x.error), abs(y.error))
        for x, y in zip(rows[::2], rows[1::2])
        if x.pin == "A"
        and y.pin == "B"
        and x.kind == y.kind == a.kind
        and (x.start_s, x.end_s, x.reference) == (y.start_s, y.end_s, y.reference)
        and x.error is not None
        and y.error is not None
    ]
    if not pairs:
        return None
    left, right = np.array(pairs).T
    diff = left - right
    return Comparison(
        len(pairs),
        len(rows) // 2,
        float(left.mean()),
        float(right.mean()),
        int((diff < -1e-9).sum()),
        int((diff > 1e-9).sum()),
    )


def select_rows(rows, channel, condition, threshold, rank):
    result = []
    for row in rows:
        if channel and row.pin != "AB"[channel - 1]:
            continue
        e = row.error
        if condition == 1 and (e is None or abs(e) < threshold):
            continue
        if condition == 2 and row.estimate is not None:
            continue
        if condition == 3 and row.reference is not None:
            continue
        if condition == 4 and row.harmonic is None:
            continue
        if condition == 5 and e is None:
            continue
        result.append(row)
    if rank == 1:
        result.sort(key=lambda r: -abs(r.error) if r.error is not None else 1)
    if rank == 2:
        result.sort(key=lambda r: -r.elapsed_ms)
    return result
