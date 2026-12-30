"""List and patch-canvas views over the same processing graph."""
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
    label,
    button,
    layout,
    panel,
    mouse_pos,
)
from .pipeline import OPS


def tint(host, i):
    return A if i == host.pins[0] else B if i == host.pins[1] else BLUE if i == 1 else VIOLET


def card(p, host, i, rect, canvas=False):
    n = host.pipe.nodes[i]
    color = tint(host, i) if n.enabled else FAINT
    selected = host.selected == i
    p.setPen(Pen(Color(color if selected else BORDER), 1.3 if selected else 1))
    p.setBrush(
        Color(
            "#1e313b"
            if selected and color == A
            else "#302830"
            if selected and color == B
            else "#1e2d44"
            if selected
            else "#162130"
        )
    )
    p.drawRoundedRect(rect, 7, 7)
    x, y, w, h = rect.getRect()
    if not canvas and i != 1:
        p.setPen(Qt.NoPen)
        p.setBrush(Color("#586b83"))
        for u in (9, 13):
            for v in (-5, 0, 5):
                p.drawEllipse(P(x + u, y + h / 2 + v), 1.05, 1.05)
    left = x + (11 if canvas else 21)
    draw_icon(p, OPS[n.kind][1], color, left, y + h / 2 - 10, 20)
    left += 28
    width = x + w - left - (10 if canvas else 38)
    name = n.title if n.enabled else n.title + "  ·  旁路"
    name = G.QFontMetrics(font(13, True)).elidedText(name, Qt.ElideRight, int(width))
    text(p, R(left, y + h / 2 - 20, width, 21), name, INK if n.enabled else FAINT, 13, True)
    text(
        p,
        R(left, y + h / 2 + 1, width + 8, 18),
        host.source.title + " 输入" if i == 1 and host.source.single else n.summary,
        DIM if n.enabled else FAINT,
        11,
    )
    if canvas:
        for u in [x, x + w] if i != 1 else [x + w]:
            p.setPen(Pen(Color(color), 2))
            p.setBrush(Color(PANEL))
            p.drawEllipse(P(u, y + h / 2), 5, 5)
    elif i != 1:
        p.setPen(Qt.NoPen)
        p.setBrush(Color("#257469" if n.enabled else "#354357"))
        p.drawRoundedRect(R(x + w - 34, y + h / 2 - 6, 23, 12), 6, 6)
        p.setBrush(Color("#9bf6e1" if n.enabled else DIM))
        p.drawEllipse(P(x + w - (17 if n.enabled else 28), y + h / 2), 4, 4)


class ListView(W.QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.rows = {}
        self.drag = self.drop = None
        self.setMouseTracking(True)
        self.setToolTip("拖动排序，右侧开关控制旁路，右键插入、分支或指定观测通道")

    def refresh(self):
        self.setFixedHeight(len(self.host.pipe.nodes) * 69 + 8)
        self.update()

    def paintEvent(self, e):
        p = Painter(self)
        p.setRenderHint(Painter.Antialiasing)
        pipe = self.host.pipe
        depths = {1: 0}
        self.rows = {}
        for j, i in enumerate(pipe.walk()):
            parent = pipe.nodes[i].parent
            if parent:
                depths[i] = depths[parent] + int(len(pipe.children(parent)) > 1)
            x = 9 + min(2, depths[i]) * 13
            r = R(x, j * 69 + 3, self.width() - x - 10, 55)
            self.rows[i] = r
            if parent:
                src = self.rows[parent]
                p.setPen(Pen(Color("#42556a"), 1.4))
                if len(pipe.children(parent)) > 1:
                    a = src.left() + 6
                    p.drawLine(P(a, src.bottom()), P(a, r.center().y()))
                    p.drawLine(P(a, r.center().y()), P(x, r.center().y()))
                else:
                    a = x + 30
                    p.drawLine(P(a, src.bottom()), P(a, r.top()))
            card(p, self.host, i, r)
        if self.drop and self.drop[0] in self.rows:
            r = self.rows[self.drop[0]]
            y = r.top() - 4 if self.drop[1] else r.bottom() + 5
            p.setPen(Pen(Color(A), 3))
            p.drawLine(P(r.left(), y), P(r.right(), y))
        p.end()

    def hit(self, pos):
        return next((i for i, r in self.rows.items() if r.contains(pos)), None)

    def mousePressEvent(self, e):
        pos = mouse_pos(e)
        i = self.hit(pos)
        if not i:
            return
        self.host.select(i)
        if e.button() == Qt.RightButton:
            self.host.menu(
                e.globalPosition().toPoint() if hasattr(e, "globalPosition") else e.globalPos()
            )
        elif i != 1 and pos.x() > self.width() - 49:
            self.host.toggle()
        elif i != 1:
            self.drag = i

    def mouseMoveEvent(self, e):
        pos = mouse_pos(e)
        i = self.hit(pos)
        if self.drag:
            self.drop = None
            if i and i != self.drag:
                self.drop = (i, i != 1 and pos.y() < self.rows[i].center().y())
            self.setCursor(Qt.ClosedHandCursor)
            self.update()
        else:
            self.setCursor(
                Qt.OpenHandCursor
                if i and i != 1 and pos.x() < self.width() - 49
                else Qt.PointingHandCursor
            )

    def mouseReleaseEvent(self, e):
        if self.drag and self.drop:
            self.host.edit(lambda: self.host.pipe.move(self.drag, *self.drop))
        self.drag = self.drop = None
        self.setCursor(Qt.ArrowCursor)
        self.update()


class Canvas(W.QWidget):
    width_node, height_node = 168, 60

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.positions = {}
        self.zoom = 1.0
        self.pan = P(0, 0)
        self.drag = None
        self.setMinimumHeight(165)
        self.setMouseTracking(True)
        self.setToolTip("拖动节点调整布局，拖动端口重新连线，滚轮缩放，空白处拖动平移")

    def arrange(self):
        self.positions = {}

        def place(i, level, y):
            children = self.host.pipe.children(i)
            bottom = y
            for c in children:
                bottom = place(c, level + 1, bottom)
            if not children:
                bottom = y + 98
            self.positions[i] = P(218 * level, (y + bottom) / 2 - 30)
            return bottom

        place(1, 0, 0)
        self.fit()

    def fit(self):
        if not self.positions:
            return
        xs = [p.x() for p in self.positions.values()]
        ys = [p.y() for p in self.positions.values()]
        w, h = max(xs) - min(xs) + self.width_node, max(ys) - min(ys) + self.height_node
        self.zoom = max(0.15, min(1.15, (self.width() - 50) / w, (self.height() - 25) / h))
        self.pan = (
            P((self.width() - self.zoom * w) / 2, (self.height() - self.zoom * h) / 2)
            - P(min(xs), min(ys)) * self.zoom
        )
        self.update()

    def resizeEvent(self, e):
        self.fit()

    def rect_for(self, i):
        pos = self.positions[i]
        return R(pos.x(), pos.y(), self.width_node, self.height_node)

    def port(self, i, output):
        r = self.rect_for(i)
        return P(r.right() if output else r.left(), r.center().y())

    @staticmethod
    def wire(p, a, b, color):
        p.setPen(Pen(Color(color), 2))
        p.setBrush(Qt.NoBrush)
        d = P(max(30, abs(a.x() - b.x()) * 0.45), 0)
        path = G.QPainterPath(a)
        path.cubicTo(a + d, b - d, b)
        p.drawPath(path)

    def paintEvent(self, e):
        p = Painter(self)
        p.setRenderHint(Painter.Antialiasing)
        p.fillRect(self.rect(), Color("#0e1622"))
        p.setPen(Pen(Color("#293749"), 1.6))
        for x in range(int(self.pan.x()) % 20, self.width(), 20):
            for y in range(int(self.pan.y()) % 20, self.height(), 20):
                p.drawPoint(x, y)
        p.translate(self.pan)
        p.scale(self.zoom, self.zoom)
        for i, n in self.host.pipe.nodes.items():
            if n.parent and i in self.positions and n.parent in self.positions:
                self.wire(p, self.port(n.parent, True), self.port(i, False), tint(self.host, i))
        for i in self.positions:
            if i in self.host.pipe.nodes:
                card(p, self.host, i, self.rect_for(i), True)
        if self.drag in ("out", "in"):
            a = self.port(self.start, self.drag == "out")
            self.wire(p, a, self.tip, A) if self.drag == "out" else self.wire(p, self.tip, a, A)
        p.end()

    def local(self, e):
        return (mouse_pos(e) - self.pan) / self.zoom

    def hit(self, pt):
        for i in reversed(self.positions):
            for o in (False, True):
                if (i != 1 or o) and (self.port(i, o) - pt).manhattanLength() < 17:
                    return i, "out" if o else "in"
            if self.rect_for(i).contains(pt):
                return i, "node"
        return None, "pan"

    def mousePressEvent(self, e):
        pt = self.local(e)
        i, kind = self.hit(pt)
        if i:
            self.host.select(i)
        if e.button() == Qt.RightButton:
            self.host.menu(
                e.globalPosition().toPoint() if hasattr(e, "globalPosition") else e.globalPos()
            )
            return
        self.start, self.drag, self.tip = i, kind, pt
        self.offset = pt - self.positions[i] if i else mouse_pos(e) - self.pan

    def mouseMoveEvent(self, e):
        pt = self.local(e)
        if self.drag == "node":
            self.positions[self.start] = pt - self.offset
        elif self.drag == "pan":
            self.pan = mouse_pos(e) - self.offset
        elif self.drag:
            self.tip = pt
        else:
            self.setCursor(Qt.CrossCursor if self.hit(pt)[1] in ("in", "out") else Qt.OpenHandCursor)
        self.update()

    def mouseReleaseEvent(self, e):
        if self.drag in ("in", "out"):
            i, kind = self.hit(self.local(e))
            if i and kind != self.drag:
                a, b = (self.start, i) if self.drag == "out" else (i, self.start)
                self.host.edit(lambda: self.host.pipe.connect(a, b), auto=False)
        self.drag = None
        self.update()

    def wheelEvent(self, e):
        pt = self.local(e)
        self.zoom = max(0.15, min(2.0, self.zoom * 1.15 ** (e.angleDelta().y() / 120)))
        self.pan = mouse_pos(e) - pt * self.zoom
        self.update()


DESCRIPTIONS = {
    "notch": ("抑制指定中心频率附近的窄带分量", "notch 陷波"),
    "ema": ("按历史值指数加权", "ema exponential"),
    "savgol": ("局部二次多项式平滑", "savitzky golay sg 平滑"),
    "unwrap": ("展开相邻相位跳变", "unwrap"),
    "detrend": ("减去拟合直线", "linear detrend"),
    "center": ("移除直流分量", "dc center"),
    "diff": ("设置帧间差分步长", "difference"),
    "band": ("保留指定频带", "butterworth bandpass"),
    "low": ("保留截止频率以下", "butterworth lowpass"),
    "high": ("保留截止频率以上", "butterworth highpass"),
    "mean": ("平滑最近若干样本", "moving average"),
    "median": ("居中窗口取中位数", "median"),
    "hampel": ("替换局部离群样本", "hampel"),
    "abs": ("计算逐点幅度", "abs"),
}


class Library(W.QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.setWindowTitle("算法库   /   mmWaveLab")
        self.setMinimumWidth(545)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        box = layout(self, margin=20, gap=12)
        h = layout(horizontal=True)
        box.addLayout(h)
        h.addWidget(label("添加算法", 18, INK, True))
        h.addStretch()
        n = host.pipe.nodes[host.selected]
        h.addWidget(label(f"起点   {n.id:02}   {n.title[:16]}", 13, A, True))
        self.search = W.QLineEdit()
        self.search.setPlaceholderText("搜索算法名称或英文关键词")
        self.search.setClearButtonEnabled(True)
        box.addWidget(self.search)
        self.tabs = []
        row = layout(horizontal=True)
        box.addLayout(row)
        self.branch = False
        for j, (name, glyph) in enumerate([("插入到选中节点之后", "plus"), ("从选中节点新建分支", "branch")]):
            b = button(glyph, name, "  " + name, lambda j=j: self.set_branch(j), "solid", A)
            b.setCheckable(True)
            b.setAutoDefault(False)
            row.addWidget(b, 1)
            self.tabs.append(b)
        self.explain = label("", 12, DIM)
        box.addWidget(self.explain)
        self.set_branch(0)
        box.addWidget(panel("line"))
        grid = W.QGridLayout()
        self.items = {}
        self.choice = None
        sc = W.QScrollArea()
        sc.setWidgetResizable(True)
        sc.setMinimumHeight(324)
        body = W.QWidget()
        body.setLayout(grid)
        sc.setWidget(body)
        body.setAutoFillBackground(False)
        box.addWidget(sc, 1)
        self.catalog = {k: DESCRIPTIONS.get(k, (spec[0], k)) for k, spec in OPS.items() if k != "phase"}
        for j, (k, (hint, _)) in enumerate(self.catalog.items()):
            title, glyph, _ = OPS[k]
            item = button(
                glyph,
                hint,
                "   " + title,
                lambda k=k: self.choose(k),
                "solid",
                BLUE if j < 4 else VIOLET if j < 7 else A,
            )
            item.setStyleSheet("text-align:left;padding:9px 14px;font-size:14px")
            item.setAutoDefault(False)
            self.items[k] = item
            grid.addWidget(item, j // 2, j % 2)
        self.details = label("悬停查看用途，点击添加。", 12, DIM)
        box.addWidget(self.details)
        self.search.textChanged.connect(self.filter_items)
        self.search.returnPressed.connect(self.choose_first)
        self.search.setFocus()

    def set_branch(self, j):
        self.branch = bool(j)
        for i, b in enumerate(self.tabs):
            b.setChecked(i == j)
        self.explain.setText("保留原有下游，新节点与原有支路并行。" if j else "选中节点的所有下游都会改接到新节点。")

    def filter_items(self, s):
        for k, item in self.items.items():
            match = s.strip().casefold() in " ".join([OPS[k][0], k, *self.catalog[k]]).casefold()
            item.setEnabled(match)
            item.setVisible(match)
        self.details.setText(
            "回车添加首个匹配项" if any(i.isEnabled() for i in self.items.values()) else "没有匹配的算法"
        )

    def choose_first(self):
        for k, b in self.items.items():
            if b.isEnabled():
                self.choose(k)
                return

    def choose(self, k):
        self.choice = k
        self.accept()
