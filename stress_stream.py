"""Accelerated, in-memory DCA framing benchmark. No network and no disk."""
from time import perf_counter
import numpy as np
from mmwavelab.live import Assembler, Stream, synthetic
from mmwavelab.imports import Profile
from mmwavelab.pipeline import Pipeline


def run(count=72000):
    p = Profile(loops=1, samples=32, packing="IIQQ")
    stream = Stream(p)
    a = Assembler(p.frame_bytes, stream.stats)
    pipe = Pipeline()
    times = []
    start = perf_counter()
    for i in range(count):
        data = synthetic(p, i)
        for k in (0, 1456):
            packet = (
                (2 * i + 1 + k // 1456).to_bytes(4, "little")
                + (i * len(data) + k).to_bytes(6, "little")
                + data[k : k + 1456]
            )
            for idx, raw in a.feed(packet):
                if idx != i or raw != data:
                    raise AssertionError("Frame mismatch")
                stream.push(idx, raw)
        if (i + 1) % 20 == 0 or i == count - 1:
            before = perf_counter()
            stream.compute(pipe)
            times.append((perf_counter() - before) * 1000)
    if stream.stats.frames != count or stream.stats.missing or stream.stats.overflow:
        raise AssertionError(stream.stats)
    print(stream.stats)
    print(
        "wall seconds",
        round(perf_counter() - start, 2),
        "20-frame batch ms p50/p95/p99",
        np.percentile(times, [50, 95, 99]),
    )


if __name__ == "__main__":
    run()
