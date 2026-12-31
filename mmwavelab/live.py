"""Passive raw DCA UDP receiver and bounded, gap-aware processing."""
from collections import deque
from dataclasses import dataclass, asdict
from ipaddress import IPv4Address
import json
from pathlib import Path
import socket
from threading import Event, Thread
from time import perf_counter

import numpy as np
from .adc import FrontEnd
from .imports import decode


@dataclass
class Stats:
    packets: int = 0
    bad: int = 0
    late: int = 0
    duplicate: int = 0
    frames: int = 0
    missing: int = 0
    overflow: int = 0


class Assembler:
    """Raw mode: absolute byte offsets, one subsequent frame of reorder tolerance."""

    def __init__(self, size, stats):
        self.size = size
        self.stats = stats
        self.next = None
        self.parts = {}

    def drain(self, until):
        while self.next < until or self.parts.get(self.next, [0])[0] == self.size:
            idx = self.next
            if idx not in self.parts:
                jump = min([until, *self.parts])
                self.stats.missing += jump - idx
                self.next = jump
                continue
            length, chunks = self.parts.pop(idx)
            self.next += 1
            if length != self.size:
                self.stats.missing += 1
                continue
            ordered = sorted(chunks)
            if ordered[0] != 0 or any(k + len(chunks[k]) != j for k, j in zip(ordered, ordered[1:])):
                self.stats.bad += 1
                self.stats.missing += 1
                continue
            data = b"".join(chunks[k] for k in ordered)
            self.stats.frames += 1
            yield idx, data

    def feed(self, packet):
        if not 10 < len(packet) <= 65507:
            self.stats.bad += 1
            return
        self.stats.packets += 1
        offset = int.from_bytes(packet[4:10], "little")
        data = packet[10:]
        duplicate = late = False
        if self.next is None:
            self.next = offset // self.size
        while data:
            idx, pos = divmod(offset, self.size)
            n = min(self.size - pos, len(data))
            chunk, data = data[:n], data[n:]
            offset += n
            if idx < self.next:
                self.stats.late += int(not late)
                late = True
                continue
            yield from self.drain(idx - 1)
            if idx < self.next:
                self.stats.late += int(not late)
                late = True
                continue
            slot = self.parts.setdefault(idx, [0, {}])
            chunks = slot[1]
            if pos in chunks and chunks[pos] == chunk:
                self.stats.duplicate += int(not duplicate)
                duplicate = True
                continue
            if pos in chunks or slot[0] + n > self.size:
                self.stats.bad += 1
                continue
            chunks[pos] = chunk
            slot[0] += n
            yield from self.drain(self.next)

    def finish(self):
        if self.parts:
            yield from self.drain(max(self.parts) + 1)


class Recorder:
    def __init__(self, path, profile):
        self.path = Path(path)
        self.path.mkdir()
        profile.save(self.path / "profile.json")
        self.output = None
        self.last = None

    def write(self, index, data):
        if self.last is None or index != self.last + 1:
            if self.output:
                self.output.close()
            self.output = (self.path / f"start-{index:012d}-segment.bin").open("xb")
        self.output.write(data)
        self.last = index

    def close(self, stats):
        if self.output:
            self.output.close()
        with (self.path / "counts.json").open("x") as f:
            json.dump(asdict(stats), f)


def synthetic(profile, index):
    t = index / profile.hz
    phase = 2.6 * np.sin(2 * np.pi * 0.27 * t) + 0.18 * np.sin(2 * np.pi * 1.26 * t)
    wave = 12000 * np.exp(1j * (phase + 2 * np.pi * 8 * np.arange(profile.samples) / profile.samples))
    frame = np.broadcast_to(np.stack((wave.real, wave.imag), axis=-1), profile.shape)
    if profile.packing.startswith("Q"):
        frame = frame[..., ::-1]
    if len(profile.packing) == 4:
        frame = frame.reshape(-1, 2, 2).transpose(0, 2, 1)
    return frame.astype("<i2").tobytes()


class Stream:
    def __init__(self, profile, endpoint=None, record=None):
        self.profile = profile
        self.hz = profile.hz
        self.endpoint = endpoint
        self.record = record
        self.stats = Stats()
        self.stop = Event()
        self.ready = Event()
        self.error = ""
        self.last = None
        self.queue = deque(maxlen=max(2, min(64, 32 * 1024**2 // profile.frame_bytes)))
        self.history = deque(maxlen=round(30 * self.hz))
        self.front = FrontEnd(shape=profile.shape, early_mean=True)
        self.previous = None
        self.thread = Thread(target=self.receive, daemon=True)

    def push(self, index, data):
        self.last = perf_counter()
        if len(self.queue) == self.queue.maxlen:
            self.stats.overflow += 1
        self.queue.append((index, data, self.last))

    def receive(self):
        assembler = Assembler(self.profile.frame_bytes, self.stats)
        recorder = None

        def deliver(frames):
            for index, data in frames:
                if recorder:
                    recorder.write(index, data)
                self.push(index, data)

        try:
            if self.record:
                recorder = Recorder(self.record, self.profile)
            if self.endpoint:
                local, port, peer = self.endpoint
                peer = str(IPv4Address(peer))
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
                    sock.bind((str(IPv4Address(local)), port))
                    self.port = sock.getsockname()[1]
                    sock.settimeout(0.15)
                    self.ready.set()
                    while not self.stop.is_set():
                        try:
                            data, addr = sock.recvfrom(65535)
                        except socket.timeout:
                            continue
                        if addr[0] == peer:
                            deliver(assembler.feed(data))
                deliver(assembler.finish())
            else:
                self.ready.set()
                start = perf_counter()
                i = 0
                while not self.stop.wait(max(0, start + i / self.hz - perf_counter())):
                    data = synthetic(self.profile, i)
                    self.stats.frames += 1
                    deliver([(i, data)])
                    i += 1
        except Exception as exc:
            self.error = str(exc)
        finally:
            if recorder:
                try:
                    recorder.close(self.stats)
                except OSError as exc:
                    self.error = str(exc)

    def compute(self, pipe):
        for _ in range(len(self.queue)):
            index, data, stamp = self.queue.popleft()
            if self.previous is not None and index != self.previous + 1:
                self.history.clear()
            self.history.append(self.front(decode(np.frombuffer(data, dtype="<i2"), self.profile)))
            self.previous = index
        cube = np.stack(self.history)
        out = pipe.evaluate(cube, fs=self.hz)
        return out, cube, index, 10, (perf_counter() - stamp) * 1000
