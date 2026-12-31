"""Virtual results table and pixel-bounded, clickable diagnostic overview."""
import numpy as np
from .theme import A, B, C, DIM, INK, PANEL, BORDER, VIOLET, Qt, W, R, Color, Painter, text, mouse_pos


def fmt(v):
    return "—" if v is None else f"{v:.3f}" if abs(v) >= 0.0005 else "0.000"


class Results(C.QAbstractTableModel):
    headings = ("窗口 / s", "观测", "目标", "估计", "参考", "误差", "谐波候选", "耗时 / ms")

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def show_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=C.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=C.QModelIndex()):
        return 0 if parent.isValid() else len(self.headings)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headings[section]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignCenter)
        if role != Qt.DisplayRole:
            return None
        r = self.rows[index.row()]
        return (
            f"{r.start_s:.2f} – {r.end_s:.2f}",
            r.pin,
            "呼吸率" if r.kind == "br" else "心率",
            fmt(r.estimate),
            fmt(r.reference),
            fmt(r.error),
            f"{r.harmonic} × 呼吸" if r.harmonic else "—",
            fmt(r.elapsed_ms),
        )[index.column()]


class Timeline(W.QWidget):
    def __init__(self, parent, seek):
        super().__init__(parent)
        self.seek = seek
        self.setFixedHeight(83)
        self.setMouseTracking(True)
        self.set_rows([])

    def set_rows(self, rows, targets=None):
        self.rows = rows
        self.bins = []
        self.index = None
        self.series = []
        for j in range(2):
            part = rows[j::2]
            errors = bool(targets and (targets[j].synthetic or targets[j].track is not None))
            data = np.array([r.error if errors else r.estimate for r in part], dtype=float)
            if errors:
                data = np.abs(data)
            self.series.append(("绝对误差" if errors else "估计值", data))
        self.setVisible(bool(rows))
        self.update()

    def resizeEvent(self, event):
        self.bins = []
        super().resizeEvent(event)

    def build(self):
        n = len(self.rows) // 2
        count = min(n, max(1, (self.width() - 185) // 3))
        cuts = np.arange(count + 1) * n // count
        for _, data in self.series:
            chosen = []
            for lo, hi in zip(cuts, cuts[1:]):
                group = data[lo:hi]
                gaps = np.flatnonzero(np.isnan(group))
                chosen.append(int(lo + (gaps[0] if gaps.size else np.argmax(group))))
            self.bins.append(chosen)

    def paintEvent(self, event):
        if not self.rows:
            return
        if not self.bins:
            self.build()
        p = Painter(self)
        p.fillRect(self.rect(), Color(PANEL))
        for j, (name, data) in enumerate(self.series):
            y = 3 + j * 32
            color = (A, B)[j]
            chosen = self.bins[j]
            width = (self.width() - 185) / len(chosen)
            peak = max(0, float(np.nanmax(data))) if np.isfinite(data).any() else 0
            text(p, R(9, y, 90, 28), f"{'AB'[j]}   {name}", color, 12, True)
            text(
                p,
                R(self.width() - 88, y, 82, 28),
                f"峰 {peak:.3f}" if np.isfinite(data).any() else "无有效值",
                DIM,
                11,
            )
            for i, k in enumerate(chosen):
                x = 94 + i * width
                w = max(1, width - min(2, width * 0.15))
                v = data[k]
                p.fillRect(R(x, y + 1, w, 25), Color(BORDER))
                if np.isfinite(v):
                    h = max(2, 25 * v / max(peak, 1e-12))
                    p.fillRect(R(x, y + 26 - h, w, h), Color(color))
                else:
                    p.fillRect(R(x, y + 11, w, 4), Color(VIOLET))
                if self.index == 2 * k + j:
                    p.fillRect(R(x, y + 27, w, 2), Color(INK))
        text(
            p,
            R(94, 63, self.width() - 180, 20),
            f"{self.rows[0].start_s:g} s   ·   按有效窗排列，省略排除段   ·   紫色为缺失   ·   点击定位",
            DIM,
            11,
        )
        text(
            p,
            R(self.width() - 112, 63, 100, 20),
            f"{self.rows[-1].end_s:.2f} s",
            DIM,
            11,
            align=Qt.AlignRight,
        )
        p.end()

    def pick(self, event):
        pos = mouse_pos(event)
        span = self.width() - 185
        if not self.bins or not 94 <= pos.x() < 94 + span or not 0 <= pos.y() < 64:
            return None
        j = int(pos.y() >= 33)
        group = self.bins[j]
        return 2 * group[min(len(group) - 1, int((pos.x() - 94) * len(group) / span))] + j

    def mouseMoveEvent(self, event):
        self.index = self.pick(event)
        self.setCursor(Qt.PointingHandCursor if self.index is not None else Qt.ArrowCursor)
        if self.index is not None:
            r = self.rows[self.index]
            W.QToolTip.showText(
                self.mapToGlobal(mouse_pos(event).toPoint()),
                f"{r.pin}   {r.start_s:.2f} – {r.end_s:.2f} s    估计 {fmt(r.estimate)}    参考 {fmt(r.reference)}    误差 {fmt(r.error)}",
                self,
            )
        else:
            W.QToolTip.hideText()
        self.update()

    def leaveEvent(self, event):
        self.index = None
        self.update()

    def mousePressEvent(self, event):
        i = self.pick(event)
        if i is not None and event.button() == Qt.LeftButton:
            self.seek(self.rows[i])
