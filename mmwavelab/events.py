"""Annotation times are seconds on the radar axis. Half-open intervals."""
from dataclasses import dataclass, asdict
from pathlib import Path
import json


@dataclass(frozen=True)
class Event:
    start: float
    stop: float
    label: str
    exclude: bool = False
    note: str = ""

    def check(self, duration):
        if (
            not 0 <= self.start < self.stop <= duration + 1e-8
            or not isinstance(self.label, str)
            or not self.label.strip()
            or type(self.exclude) != bool
            or not isinstance(self.note, str)
        ):
            raise ValueError("请核对区间、标签和记录时长")
        return self

    def overlaps(self, start, stop):
        return self.start < stop and start < self.stop


def blocked(events, start, stop):
    return any(e.exclude and e.overlaps(start, stop) for e in events)


def save_events(path, src, events):
    with Path(path).open("x", encoding="utf8") as f:
        json.dump(
            dict(version=1, hz=src.hz, count=src.count, events=[asdict(e) for e in events]),
            f,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )


def read_events(path, src):
    state = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if state["version"] != 1 or state["hz"] != src.hz or state["count"] != src.count:
        raise ValueError("记录长度或采样率不匹配")
    return [Event(**item).check(src.count / src.hz) for item in state["events"]]


def stratify(rows, events):
    from .evaluation import summary

    result = []
    for label in sorted({e.label for e in events if not e.exclude}):
        for j in range(2):
            subset = [
                r
                for r in rows[j::2]
                if any(
                    e.label == label and not e.exclude and e.start <= r.start_s and r.end_s <= e.stop
                    for e in events
                )
            ]
            result.append((label, "AB"[j], len(subset), *summary(subset)))
    return result
