"""Shared instrument controls and vector icons."""
try:
    from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

    Shortcut = G.QShortcut
except ModuleNotFoundError:
    from PyQt5 import QtCore as C, QtGui as G, QtWidgets as W

    Shortcut = W.QShortcut
Qt, R, P = C.Qt, C.QRectF, C.QPointF
Pen, Painter = G.QPen, G.QPainter

# The original dark colors also identify the corresponding light palette entries.
LIGHT = {
    "#0b1019": "#f1f5fa",
    "#111925": "#ffffff",
    "#263244": "#d6e0ec",
    "#e8eff8": "#172d46",
    "#9bacc1": "#4e647e",
    "#71849d": "#607792",
    "#3cdac3": "#00796f",
    "#ff917c": "#c14c31",
    "#7bb6ff": "#245fc2",
    "#b29dfc": "#7345bf",
    "#202c40": "#ffffff",
    "#3d516b": "#c0d0df",
    "#1a2636": "#f6f9fc",
    "#304056": "#cfdae8",
    "#afc0d5": "#38516e",
    "#223249": "#eaf2fb",
    "#435875": "#88a4c4",
    "#183b40": "#dcf5ee",
    "#246059": "#99d7ca",
    "#54e3ce": "#006f64",
    "#40dbc2": "#00796f",
    "#072522": "#ffffff",
    "#71efd8": "#006359",
    "#53647a": "#8b9bb0",
    "#172333": "#ffffff",
    "#34455d": "#c7d5e5",
    "#245056": "#d9f2ee",
    "#254055": "#e4f4f2",
    "#314258": "#dee6ef",
    "#35475e": "#b1c2d4",
    "#334259": "#d6e1ec",
    "#39cbb6": "#179784",
    "#bcfff4": "#00796f",
    "#082b26": "#ffffff",
    "#0d1521": "#f7faff",
    "#243143": "#e2e9f1",
    "#202c3c": "#e7edf4",
    "#aec2de": "#66809e",
    "#08111f": "#edf4ff",
    "#1e313b": "#e1f6f1",
    "#302830": "#fff0eb",
    "#1e2d44": "#e9f1ff",
    "#162130": "#f7f9fc",
    "#586b83": "#9aafc4",
    "#257469": "#098777",
    "#354357": "#ccdae8",
    "#9bf6e1": "#ffffff",
    "#42556a": "#9aafc5",
    "#0e1622": "#f7faff",
    "#293749": "#cddceb",
}
settings = C.QSettings("mmWaveLab", "Desktop")
light = settings.value("theme", "light") != "dark"


def Color(value, *args):
    if light and isinstance(value, str):
        value = LIGHT.get(value, value)
    return G.QColor(value, *args)


def stylesheet():
    if not light:
        return STYLE
    import re

    return re.sub(r"#[a-f0-9]{6}", lambda m: LIGHT.get(m[0], m[0]), STYLE)


def refresh_theme(root):
    root.setStyleSheet(stylesheet())
    for item in root.findChildren(W.QLabel):
        if hasattr(item, "label_style"):
            item.setStyleSheet(item.label_style % Color(item.label_color).name())
    for item in root.findChildren(W.QPushButton):
        if hasattr(item, "glyph"):
            item.setIcon(icon(*item.glyph))
    root.update()


def mouse_pos(e):
    return e.position() if hasattr(e, "position") else e.localPos()


BG, PANEL, BORDER = "#0b1019", "#111925", "#263244"
INK, DIM, FAINT = "#e8eff8", "#9bacc1", "#71849d"
A, B, BLUE, VIOLET = "#3cdac3", "#ff917c", "#7bb6ff", "#b29dfc"
STYLE = """
QWidget {color:#e8eff8; font:13px "Microsoft YaHei UI"; outline:none}
QWidget#main {background:#0b1019}
QFrame#panel {background:#111925; border:1px solid #263244; border-radius:10px}
QFrame#bar {background:#111925; border-bottom:1px solid #263244}
QFrame#line {background:#263244; max-height:1px; min-height:1px}
QToolTip {color:#e8eff8; background:#202c40; border:1px solid #3d516b; padding:5px}
QPushButton,QComboBox,QDoubleSpinBox,QSpinBox,QLineEdit {background:#1a2636; border:1px solid #304056;
    border-radius:6px; padding:4px 9px; min-height:21px}
QPushButton#flat {border:1px solid transparent;background:transparent;color:#afc0d5}
QPushButton:hover,QPushButton#flat:hover,QComboBox:hover,QDoubleSpinBox:hover,QSpinBox:hover {background:#223249;border:1px solid #435875}
QPushButton:checked,QPushButton#flat:checked {background:#183b40; border:1px solid #246059; color:#54e3ce; font-weight:600}
QPushButton#primary {background:#40dbc2;border:none;color:#072522;font-weight:600}
QPushButton#primary:hover {background:#71efd8}
QPushButton:disabled,QPushButton#flat:disabled {color:#53647a}
QComboBox {padding-right:21px}
QComboBox::drop-down {border:none; width:20px}
QComboBox QAbstractItemView,QMenu {background:#172333; padding:4px; border:1px solid #34455d; selection-background-color:#245056}
QMenu::item {padding:7px 24px 7px 10px; border-radius:4px}
QMenu::item:selected {background:#254055}
QMenu::separator {height:1px;background:#314258;margin:4px}
QScrollArea {border:none; background:transparent}
QScrollBar:vertical {background:transparent; width:6px}
QScrollBar::handle:vertical {background:#35475e; min-height:24px; border-radius:3px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent}
QSlider::groove:horizontal {height:4px; background:#334259; border-radius:2px}
QSlider::sub-page:horizontal {background:#39cbb6;border-radius:2px}
QSlider::handle:horizontal {background:#bcfff4; width:12px; margin:-4px 0; border-radius:6px}
QSplitter::handle {background:transparent}
QDialog {background:#111925}
QTableWidget {background:#111925;alternate-background-color:#162130; gridline-color:#263244; selection-background-color:#183b40; selection-color:#e8eff8; border:1px solid #263244}
QHeaderView::section {background:#1a2636;color:#9bacc1;padding:6px;border:none}
QComboBox QAbstractItemView,QMenu {selection-color:#e8eff8}
"""
PATHS = {
    "moon": "20 15 18 18 14 21 9 21 5 18 3 14 3 10 5 6 9 3 9 8 11 12 15 15 20 15",
    "sun": "12 7 16 9 17 13 14 17 10 17 7 13 8 9 12 7;12 1 12 4;12 20 12 23;1 12 4 12;20 12 23 12;4 4 6 6;18 18 20 20;4 20 6 18;18 6 20 4",
    "list": "3 5 5 5;9 5 21 5;3 12 5 12;9 12 21 12;3 19 5 19;9 19 21 19",
    "graph": "2 8 8 8 8 16 2 16 2 8;16 3 22 3 22 9 16 9 16 3;16 15 22 15 22 21 16 21 16 15;8 12 12 12;12 6 12 18 16 18;12 6 16 6",
    "monitor": "2 4 22 4 22 18 2 18 2 4;12 18 12 21;8 21 16 21;5 11 8 11 10 8 13 14 15 11 19 11",
    "wave": "2 12 4 12 6 4 9 20 12 7 15 16 17 10 20 12 22 12",
    "trend": "3 4 3 20 22 20;6 15 11 8 15 12 21 4",
    "filter": "2 17 5 17 9 6 15 6 19 17 22 17;2 21 22 21",
    "pulse": "2 12 7 12 10 3 14 21 17 12 22 12",
    "plus": "12 5 12 19;5 12 19 12",
    "undo": "9 4 3 10 9 16;3 10 15 10 19 11 21 14 21 19",
    "redo": "15 4 21 10 15 16;21 10 9 10 5 11 3 14 3 19",
    "folder": "2 19 2 5 9 5 12 8 21 8 21 11;2 19 6 11 23 11 19 19 2 19",
    "save": "4 3 17 3 21 7 21 21 3 21 3 3 4 3;8 3 8 9 16 9 16 3;7 21 7 14 17 14 17 21",
    "power": "12 2 12 11;7 5 4 8 3 13 5 18 9 21 15 21 19 18 21 13 20 8 17 5",
    "trash": "3 6 21 6;9 3 15 3;6 6 7 21 17 21 18 6;10 10 10 17;14 10 14 17",
    "prev": "5 5 5 19;19 5 9 12 19 19 19 5",
    "next": "19 5 19 19;5 5 15 12 5 19 5 5",
    "play": "7 4 20 12 7 20 7 4",
    "pause": "8 5 8 19;16 5 16 19",
    "expand": "4 10 4 4 10 4;14 4 20 4 20 10;20 14 20 20 14 20;10 20 4 20 4 14",
    "branch": "5 4 5 19 11 19;5 9 11 9 17 4;11 19 18 15;14 4 18 4 18 8;14 15 18 15 18 19",
    "spectrum": "3 19 3 16;7 19 7 9;11 19 11 3;15 19 15 13;19 19 19 8;23 19 23 17",
    "tune": "3 6 9 6;13 6 21 6;3 12 14 12;18 12 21 12;3 18 5 18;9 18 21 18;9 4 13 4 13 8 9 8 9 4;14 10 18 10 18 14 14 14 14 10;5 16 9 16 9 20 5 20 5 16",
    "grid": "3 3 10 3 10 10 3 10 3 3;14 3 21 3 21 10 14 10 14 3;3 14 10 14 10 21 3 21 3 14;14 14 21 14 21 21 14 21 14 14",
    "radar": "12 12 20 4",
    "more": "5 12 5.5 12;12 12 12.5 12;19 12 19.5 12",
}


def draw_icon(p, name, color, x, y, size):
    p.save()
    p.translate(x, y)
    p.scale(size / 24, size / 24)
    p.setRenderHint(Painter.Antialiasing)
    pen = Pen(Color(color), 3.5 if name in ("more", "pause") else 1.85)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if name == "radar":
        for r in [5, 10]:
            p.drawEllipse(P(12, 12), r, r)
    if name == "play":
        p.setBrush(Color(color))
    for path in PATHS[name].split(";"):
        v = list(map(float, path.split()))
        p.drawPolyline(G.QPolygonF([P(*v[j : j + 2]) for j in range(0, len(v), 2)]))
    p.restore()


def icon(name, color=DIM, size=18):
    pm = G.QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = Painter(pm)
    draw_icon(p, name, color, 0, 0, size)
    p.end()
    return G.QIcon(pm)


def font(size, bold=False, mono=False):
    f = G.QFont("Consolas" if mono else "Microsoft YaHei UI")
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def text(p, rect, s, color=DIM, size=12, bold=False, align=Qt.AlignLeft, mono=False):
    p.setPen(Color(color))
    p.setFont(font(size, bold, mono))
    p.drawText(rect, align | Qt.AlignVCenter, str(s))


def label(s, size=13, color=INK, bold=False, mono=False):
    w = W.QLabel(s)
    w.setTextFormat(Qt.PlainText)
    family = "Consolas" if mono else "Microsoft YaHei UI"
    w.label_style = f'font:{700 if bold else 400} {size}px "{family}";color:%s;'
    w.label_color = color
    w.setStyleSheet(w.label_style % Color(color).name())
    return w


def button(name="", hint="", title="", slot=None, style="flat", color=DIM):
    w = W.QPushButton(title)
    w.setObjectName(style)
    if name:
        w.glyph = (name, color)
        w.setIcon(icon(name, color))
        w.setIconSize(C.QSize(17, 17))
    if not title:
        w.setFixedSize(30, 30)
        w.setStyleSheet("padding:0;")
    w.setToolTip(hint)
    w.setAccessibleName(hint or title)
    w.setCursor(Qt.PointingHandCursor)
    if slot:
        w.clicked.connect(lambda: slot())
    return w


def layout(parent=None, horizontal=False, margin=0, gap=8):
    box = (W.QHBoxLayout if horizontal else W.QVBoxLayout)(parent)
    box.setContentsMargins(*([margin] * 4 if isinstance(margin, int) else margin))
    box.setSpacing(gap)
    return box


def panel(name="panel"):
    f = W.QFrame()
    f.setObjectName(name)
    return f


class Combo(W.QComboBox):
    def __init__(self, items=(), index=0):
        super().__init__()
        self.addItems(items)
        self.setCurrentIndex(index)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(1)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = Painter(self)
        p.setRenderHint(Painter.Antialiasing)
        p.setPen(Pen(Color(DIM), 1.5))
        x, y = self.width() - 15, self.height() // 2
        p.drawPolyline(G.QPolygonF([P(x - 4, y - 2), P(x, y + 2), P(x + 4, y - 2)]))
        p.end()


class Slider(W.QSlider):
    def __init__(self, low, high, value):
        super().__init__(Qt.Horizontal)
        self.setRange(low, high)
        self.setValue(value)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.setValue(
                W.QStyle.sliderValueFromPosition(
                    self.minimum(), self.maximum(), int(mouse_pos(e).x()) - 6, max(1, self.width() - 12)
                )
            )

    def mouseReleaseEvent(self, e):
        self.setSliderDown(False)
