"""All network tests use loopback; no physical device or external traffic."""
import socket
from tempfile import TemporaryDirectory
from pathlib import Path
from time import monotonic, sleep
import unittest
import numpy as np
from mmwavelab.imports import Profile
from mmwavelab.live import Assembler, Stats, Stream, synthetic
from mmwavelab.pipeline import Pipeline


def packet(offset, data):
    return (1 + offset // 1456).to_bytes(4, "little") + offset.to_bytes(6, "little") + data


class StreamTests(unittest.TestCase):
    def test_reorder(self):
        stats = Stats()
        a = Assembler(8, stats)
        rows = []
        for p in (
            b"x",
            packet(3, b"defghijk"),
            packet(3, b"defghijk"),
            packet(0, b"abc"),
            packet(11, b"lmnop"),
            packet(0, b"abc"),
        ):
            rows.extend(a.feed(p))
        self.assertEqual(rows, [(0, b"abcdefgh"), (1, b"ijklmnop")])
        self.assertEqual((stats.bad, stats.duplicate, stats.late), (1, 1, 1))

    def test_gap(self):
        a = Assembler(5, Stats())
        list(a.feed(packet(0, b"abc")))
        self.assertEqual(list(a.feed(packet(10, b"0123456"))), [(2, b"01234")])
        list(a.finish())
        self.assertEqual(a.stats.missing, 3)

    def test_backpressure(self):
        p = Profile(loops=1, samples=32)
        s = Stream(p)
        data = synthetic(p, 0)
        s.push(0, data)
        s.compute(Pipeline())
        for i in range(s.queue.maxlen + 2):
            s.push(i + 1, data)
        _, cube, end, _, _ = s.compute(Pipeline())
        self.assertEqual(len(cube), s.queue.maxlen)
        self.assertEqual(s.stats.overflow, 2)
        self.assertEqual(end, s.queue.maxlen + 2)

    def test_socket_recording(self):
        with TemporaryDirectory() as d:
            p = Profile(loops=1, samples=32, packing="IIQQ")
            dest = Path(d) / "recording"
            s = Stream(p, ("127.0.0.1", 0, "127.0.0.1"), dest)
            s.thread.start()
            try:
                self.assertTrue(s.ready.wait(3), s.error)
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    for i in (0, 1, 3, 4):
                        data = synthetic(p, i)
                        for start, end in ((800, len(data)), (0, 800)):
                            sock.sendto(
                                packet(i * len(data) + start, data[start:end]), ("127.0.0.1", s.port)
                            )
                until = monotonic() + 3
                while s.stats.frames < 4 and monotonic() < until:
                    sleep(0.005)
            finally:
                s.stop.set()
                s.thread.join(3)
            self.assertFalse(s.error)
            self.assertEqual((s.stats.frames, s.stats.missing), (4, 1))
            files = sorted(dest.glob("*.bin"))
            self.assertEqual(len(files), 2)
            self.assertEqual(files[1].read_bytes(), synthetic(p, 3) + synthetic(p, 4))
            _, cube, end, _, _ = s.compute(Pipeline())
            self.assertEqual((len(cube), end), (2, 4))
            self.assertEqual(np.abs(cube[-1, 0]).argmax(), 8)
            self.assertEqual(Profile.load(dest / "profile.json"), p)
