"""Linked time traces, spectra and distance-time image."""
import numpy as np
from scipy import signal
from .theme import (
    Qt,
    R,
    P,
    Color,
    Pen,
    Painter,
    G,
    W,
    PANEL,
    BORDER,
    INK,
    DIM,
    FAINT,
    A,
    B,
    BLUE,
    VIOLET,
    draw_icon,
    font,
    text,
    mouse_pos,
)
from .pipeline import FS, PERIOD, butter

PALETTE = np.stack(
    [
        np.interp(np.arange(256), [0, 60, 120, 170, 212, 255], c)
        for c in ((11, 27, 32, 19, 68, 255), (21, 43, 78, 151, 224, 221), (45, 92, 145, 165, 194, 122))
    ],
    axis=1,
).astype("u1")


def stroke(p, box, values, low, high, color, shade=True):
    if not len(values):
        return
    ys = box.bottom() - box.height() * np.clip((values - low) / max(high - low, 1e-12), 0, 1)
    xs = np.linspace(box.left(), box.right(), len(values))
    path = G.QPainterPath(P(xs[0], ys[0]))
    for x, y in zip(xs[1:], ys[1:]):
        path.lineTo(x, y)
    if shade:
        area = G.QPainterPath(path)
        area.lineTo(box.bottomRight())
        area.lineTo(box.bottomLeft())
        g = G.QLinearGradient(box.topLeft(), box.bottomLeft())
        c = Color(color)
        c.setAlpha(45)
        g.setColorAt(0, c)
        c.setAlpha(0)
        g.setColorAt(1, c)
        p.fillPath(area, g)
    p.setPen(Pen(Color(color), 1.65))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


class Response(W.QWidget):
    def __init__(self, n, fs=FS):
        self.fs = fs
        super().__init__()
        self.node = n
        self.setFixedHeight(104)

    def paintEvent(self, e):
        p = Painter(self)
        p.setRenderHint(Painter.Antialiasing)
        box = R(8, 10, self.width() - 18, self.height() - 36)
        p.fillRect(box, Color("#0d1521"))
        p.setPen(Pen(Color(BORDER), 1))
        for i in range(5):
            x = box.left() + box.width() * i / 4
            p.drawLine(P(x, box.top()), P(x, box.bottom()))
            text(
                p,
                R(x - 16, box.bottom() + 1, 32, 20),
                f"{self.fs*i/8:.1f}",
                DIM,
                10,
                align=Qt.AlignCenter,
                mono=True,
            )
            p.setPen(Pen(Color(BORDER), 1))
        n = self.node
        _, h = signal.sosfreqz(butter(n.kind, fs=self.fs, **n.params), worN=320, fs=self.fs)
        stroke(p, box, 20 * np.log10(np.maximum(np.abs(h), 1e-4)), -60, 3, A)
        p.end()


def spectrum(x):
    if len(x) < 4:
        return np.zeros(1025)
    win = np.hanning(len(x))
    return 2 * np.abs(np.fft.rfft((x - x.mean()) * win, n=2048)) / win.sum()


class Scopes(W.QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setMouseTracking(True)
        self.setToolTip("悬停查看读数，频谱滚轮缩放低频区，单击距离图切换 Bin，单击右上角放大图表")
        self.spec_bins = 1024
        self.setMinimumSize(410, 260)
        self.focused = None
        self.hover = None
        self.data = None
        self.boxes = []
        self.plots = []
        self.freq = np.fft.rfftfreq(2048, PERIOD)

    def feed(self, outputs, cube, pos, seconds, compute_ms):
        self.fs = self.host.source.hz
        self.freq = np.fft.rfftfreq(2048, 1 / self.fs)
        window = min(len(cube), round(seconds * self.fs))
        self.stop = pos / self.fs
        self.start = (pos - window + 1) / self.fs
        self.data = [outputs[i][-window:] for i in self.host.pins]
        self.spectra = [spectrum(x) for x in self.data]
        cfg = self.host.pipe.nodes[1].params
        self.bin = cfg["bin"]
        self.single = cube.ndim == 1
        if self.single:
            self.raw = cube[-window:]
            self.hover = None
            self.update()
            return
        image = 20 * np.log10(np.maximum(np.abs(cube[-window:, cfg["channel"], :]), 1e-6))
        self.db = image
        lo, hi = np.percentile(image, [2, 99])
        levels = np.clip((image - lo) * 255 / max(hi - lo, 1e-6), 0, 255).astype("u1")
        a = np.ascontiguousarray(PALETTE[levels.T[::-1]])
        self.image = G.QImage(a.data, window, 20, a.strides[0], G.QImage.Format_RGB888).copy()
        self.compute_ms = compute_ms
        self.update()

    def grid(self, p, r, ys, xs):
        if r.height() < 35 or (
            self.host.show_refs and self.focused is None and self.boxes[0].height() < 90
        ):
            ys = ["", ""]
            xs = ["", ""]
        elif r.height() < 50:
            ys = [ys[0], ys[-1]]
        for idx, s in enumerate(ys):
            y = r.top() + r.height() * idx / (len(ys) - 1)
            p.setPen(Pen(Color("#243143"), 1))
            p.drawLine(P(r.left(), y), P(r.right(), y))
            text(p, R(r.left() - 53, y - 10, 46, 20), s, DIM, 11, align=Qt.AlignRight, mono=True)
        for idx, s in enumerate(xs):
            x = r.left() + r.width() * idx / (len(xs) - 1)
            p.setPen(Pen(Color("#202c3c"), 1))
            p.drawLine(P(x, r.top()), P(x, r.bottom()))
            text(p, R(x - 26, r.bottom() + 4, 52, 18), s, DIM, 11, align=Qt.AlignCenter, mono=True)

    def draw_ref(self, p, box, r, j, tr):
        c = [BLUE, VIOLET][j]
        t, x, valid = tr.window(self.start, self.stop)
        x0, y0, w, _ = box.getRect()
        text(p, R(x0 + 16, y0 + 5, w - 173, 28), f"R{j+1}   {tr.title}   ·   {tr.unit}", c, 13, True)
        text(
            p,
            R(x0 + w - 177, y0 + 5, 132, 28),
            f"{valid.sum():,}/{len(t):,} 有效点",
            DIM,
            11,
            align=Qt.AlignRight,
        )
        if not valid.any():
            text(p, r, "窗口内无有效参考数据", DIM, align=Qt.AlignCenter)
            return
        lo, hi = float(x[valid].min()), float(x[valid].max())
        pad = max(0.00001, (hi - lo) * 0.12, abs(hi) * 0.001)
        lo, hi = lo - pad, hi + pad
        self.grid(
            p,
            r,
            [
                "0" if abs(v) < (hi - lo) * 0.002 else f"{v:.3g}"
                for v in np.linspace(hi, lo, 3 if r.height() > 55 else 2)
            ],
            [f"{v:.1f}s" for v in np.linspace(self.start, self.stop, 7 if w > 550 else 5)],
        )
        p.save()
        p.setClipRect(r.adjusted(-3, -3, 3, 3))
        p.setPen(Pen(Color(c), 1.55))
        p.setBrush(Color(c))
        for ts, ys in tr.segments(self.start, self.stop):
            xs = r.left() + (ts - self.start) * r.width() / max(1e-10, self.stop - self.start)
            ys = r.bottom() - (ys - lo) * r.height() / (hi - lo)
            if tr.kind == "ibi" or len(xs) == 1:
                for u, v in zip(xs, ys):
                    p.drawEllipse(P(u, v), 2.7, 2.7)
            else:
                if len(xs) > 4 * r.width():
                    block = max(2, int(len(xs) / r.width()))
                    count = len(xs) // block
                    buckets = ys[: block * count].reshape(count, block)
                    starts = np.arange(count) * block
                    idx = np.unique(
                        np.r_[
                            0,
                            starts + buckets.argmin(axis=1),
                            starts + buckets.argmax(axis=1),
                            np.arange(block * count, len(xs)),
                            len(xs) - 1,
                        ]
                    )
                    xs, ys = xs[idx], ys[idx]
                p.drawPolyline(G.QPolygonF([P(a, b) for a, b in zip(xs, ys)]))
                if len(xs) < 40:
                    for u, v in zip(xs, ys):
                        p.drawEllipse(P(u, v), 2, 2)
        p.restore()

    def paintEvent(self, e):
        p = Painter(self)
        p.setRenderHint(Painter.Antialiasing)
        w, h = self.width() - 2, self.height() - 2
        lower = int(h * 0.385)
        upper = (h - lower - 20) / 2
        mid = (w - 10) / 2
        self.boxes = [
            R(1, 1, w, upper),
            R(1, 11 + upper, w, upper),
            R(1, h - lower + 1, mid, lower),
            R(mid + 11, h - lower + 1, mid, lower),
        ]
        if h < 402 and self.focused is None:
            self.boxes = [R(1, 1, w, (h - 10) / 2), R(1, 6 + h / 2, w, (h - 10) / 2)]
        refs = [(j, tr) for j, tr in enumerate(self.host.refs) if tr] if self.host.show_refs else []
        if refs:
            n = 2 + len(refs)
            height = (h - 8 * (n - 1)) / n
            self.boxes = [R(1, 1 + i * (height + 8), w, height) for i in range(n)]
        self.plots = []
        for i, box in enumerate(self.boxes):
            if self.focused is not None:
                if self.focused != i:
                    self.plots.append(R())
                    continue
                box = self.boxes[i] = R(1, 1, w, h)
            p.setBrush(Color(PANEL))
            p.setPen(Pen(Color(BORDER), 1))
            p.drawRoundedRect(box, 10, 10)
            x, y, w1, h1 = box.getRect()
            r = box.adjusted(55, 49, -26, -29)
            if h1 < 140:
                r = box.adjusted(50, 34, -25, -22)
            if refs and h1 < 90:
                r = box.adjusted(50, 33, -25, -5)
            self.plots.append(r)
            draw_icon(p, "expand", FAINT, x + w1 - 31, y + 13, 15)
            if self.data is None:
                text(p, box, "正在准备信号…", DIM, align=Qt.AlignCenter)
                continue
            if refs and i >= 2:
                self.draw_ref(p, box, r, *refs[i - 2])
                continue
            if i < 2:
                c = [A, B][i]
                p.setBrush(Color(c))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(R(x + 16, y + 13, 4, 16), 2, 2)
                title = self.host.pipe.nodes[self.host.pins[i]]
                title_txt = title.title + ("" if title.enabled else "  ·  旁路")
                name = G.QFontMetrics(font(14, True)).elidedText(title_txt, Qt.ElideRight, int(w1 - 255))
                text(p, R(x + 29, y + 6, w1 - 222, 29), f"{'AB'[i]}   {name}", INK, 14, True)
                data = self.data[i]
                lo, hi = data.min(), data.max()
                pad = max(0.00001, (hi - lo) * 0.12)
                lo, hi = lo - pad, hi + pad
                text(
                    p,
                    R(x + w1 - 210, y + 6, 161, 29),
                    f"{data[-1]:+.3f} rad",
                    c,
                    15,
                    True,
                    Qt.AlignRight,
                    True,
                )
                fmt = ".3f" if hi - lo < 0.15 else ".2f" if hi - lo < 2 else ".1f"
                ticks = np.linspace(self.start, self.stop, 7 if w1 > 550 else 5)
                self.grid(
                    p,
                    r,
                    [format(v, fmt) for v in np.linspace(hi, lo, 5 if r.height() > 110 else 3)],
                    [f"{v:.1f}s" for v in ticks]
                    if len(data) > 5
                    else [f"{self.start:.2f}s", f"{self.stop:.2f}s"],
                )
                stroke(p, r, data, lo, hi, c)
                for event in getattr(getattr(self.host, "source", None), "events", ()):
                    left, right = max(self.start, event.start), min(self.stop, event.stop)
                    if right > left:
                        scale = r.width() / (self.stop - self.start)
                        tint = Color("#e45a49" if event.exclude else "#1f97ca")
                        tint.setAlpha(42)
                        p.fillRect(
                            R(
                                r.left() + (left - self.start) * scale,
                                r.top(),
                                (right - left) * scale,
                                r.height(),
                            ),
                            tint,
                        )
                p.setPen(Qt.NoPen)
                p.setBrush(Color(c))
                p.drawEllipse(P(r.right(), r.bottom() - (data[-1] - lo) * r.height() / (hi - lo)), 3, 3)
            elif i == 2:
                draw_icon(p, "spectrum", BLUE, x + 14, y + 12, 17)
                text(p, R(x + 40, y + 6, 150, 29), "归一化频谱", INK, 14, True)
                if w1 > 310:
                    text(
                        p,
                        R(x + w1 - 175, y + 6, 130, 29),
                        f"滚轮缩放  ×{1024//self.spec_bins}  /  Hz",
                        DIM,
                        11,
                        align=Qt.AlignRight,
                    )
                self.grid(
                    p,
                    r,
                    ["1.0", "0.5", "0"],
                    [f"{v:.2f}" for v in np.linspace(0, self.freq[self.spec_bins], 5)],
                )
                for amp, c in zip(self.spectra, (A, B)):
                    norm = amp / max(amp.max(), 1e-12)
                    stroke(p, r, norm[: self.spec_bins + 1], 0, 1.04, c)
                    j = int(np.argmax(amp))
                    if j <= self.spec_bins and amp[j] > 1e-10 and r.height() > 74:
                        px = r.left() + r.width() * j / self.spec_bins
                        p.setBrush(Color(c))
                        p.setPen(Qt.NoPen)
                        p.drawEllipse(P(px, r.top() + r.height() * 0.0385), 3, 3)
                        # Separate labels vertically when the two dominant peaks coincide.
                        u = min(r.right() - 53, px + 6)
                        text(
                            p,
                            R(u, r.top() + (18 if c == B else 0), 60, 18),
                            f"{self.freq[j]:.2f} Hz",
                            c,
                            11,
                            mono=True,
                        )
            else:
                if self.single:
                    trace = np.angle(self.raw) if np.iscomplexobj(self.raw) else self.raw
                    text(p, R(x + 14, y + 6, w1 - 54, 29), "输入相位  ·  rad", INK, 14, True)
                    low, high = float(trace.min()), float(trace.max())
                    margin = max(0.001, 0.08 * (high - low))
                    low, high = low - margin, high + margin
                    self.grid(
                        p,
                        r,
                        [f"{v:.2f}" for v in np.linspace(high, low, 3)],
                        [f"{v:.1f}s" for v in np.linspace(self.start, self.stop, 4)],
                    )
                    stroke(p, r, trace, low, high, BLUE)
                    continue
                draw_icon(p, "grid", BLUE, x + 14, y + 12, 17)
                text(p, R(x + 40, y + 6, 150, 29), "距离－时间图", INK, 14, True)
                text(
                    p,
                    R(x + w1 - 135, y + 6, 88, 29),
                    f"Bin {self.bin:02}",
                    A,
                    13,
                    True,
                    Qt.AlignRight,
                    True,
                )
                self.grid(
                    p, r, ["", "", ""], [f"{v:.1f}s" for v in np.linspace(self.start, self.stop, 4)]
                )
                p.drawImage(r, self.image)
                for j in range(32):
                    p.fillRect(
                        R(r.right() + 6, r.top() + r.height() * j / 32, 4, r.height() / 32 + 1),
                        Color(*map(int, PALETTE[255 - j * 8])),
                    )
                for k in (0, 5, 10, 15, 19):
                    yt = r.bottom() - (k + 0.5) * r.height() / 20
                    text(
                        p,
                        R(r.left() - 39, yt - 8, 31, 16),
                        str(k),
                        DIM,
                        11,
                        align=Qt.AlignRight,
                        mono=True,
                    )
                yb = r.bottom() - (self.bin + 0.5) * r.height() / 20
                p.setPen(Pen(Color("#ffffff"), 1.4, Qt.DashLine))
                p.drawLine(P(r.left(), yb), P(r.right(), yb))
        if self.hover and self.data is not None:
            hovered, f, hover_bin = self.hover
            for i, r in enumerate(self.plots):
                if r.isEmpty() or (not refs and (hovered == 2) != (i == 2)):
                    continue
                x = r.left() + f * r.width()
                p.setPen(Pen(Color("#aec2de"), 1, Qt.DashLine))
                p.drawLine(P(x, r.top()), P(x, r.bottom()))
                j = round(f * (len(self.data[0]) - 1))
                t = self.start + j / self.fs
                if i < 2:
                    s = f"{t:.2f}s   {self.data[i][j]:+.3f} rad"
                elif refs:
                    tr = refs[i - 2][1]
                    t = self.start + f * (self.stop - self.start)
                    value = tr.nearest(t)
                    s = f"{t:.3f}s   " + ("—" if value is None else f"{value:.4g} {tr.unit}")
                elif i == 2:
                    k = round(f * self.spec_bins)
                    s = f"{self.freq[k]:.3f} Hz   {self.freq[k]*60:.1f} /min"
                elif self.single:
                    v = self.raw[j]
                    s = f"{t:.2f}s  {np.angle(v) if np.iscomplexobj(v) else v:+.3f} rad"
                else:
                    k = hover_bin if hovered == 3 else self.bin
                    yc = r.bottom() - (k + 0.5) * r.height() / 20
                    p.drawLine(P(r.left(), yc), P(r.right(), yc))
                    s = f"{t:.1f}s  B{k:02}  {self.db[j,k]:.1f} dB"
                tag = R(min(x + 6, r.right() - 160), r.top() + 4, 160, 23)
                p.setBrush(Color("#08111f"))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(tag, 4, 4)
                text(p, tag, s, INK, 12, align=Qt.AlignCenter, mono=True)
        p.end()

    def wheelEvent(self, e):
        if not self.host.show_refs and len(self.plots) > 2 and self.plots[2].contains(e.position()):
            self.spec_bins = (
                max(64, self.spec_bins // 2) if e.angleDelta().y() > 0 else min(1024, self.spec_bins * 2)
            )
            self.update()
            e.accept()
        else:
            e.ignore()

    def mouseMoveEvent(self, e):
        self.hover = None
        for i, r in enumerate(self.plots):
            if r.contains(mouse_pos(e)):
                self.hover = (
                    i,
                    (mouse_pos(e).x() - r.x()) / r.width(),
                    min(19, max(0, int((r.bottom() - mouse_pos(e).y()) * 20 / r.height()))),
                )
        self.setCursor(Qt.CrossCursor if self.hover else Qt.PointingHandCursor)
        self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if self.data is None:
            return
        pos = mouse_pos(e)
        for i, r in enumerate(self.plots):
            if r.isEmpty():
                continue
            b = self.boxes[i]
            if R(b.right() - 40, b.top(), 40, 40).contains(pos):
                self.focused = i if self.focused is None else None
                self.hover = None
                self.update()
                return
            if not self.host.show_refs and i == 3 and not self.single and r.contains(pos):
                self.host.change_bin(min(19, max(0, int((r.bottom() - pos.y()) * 20 / r.height()))))
            elif i < 2 and b.contains(pos):
                self.host.select(self.host.pins[i])
