"""Desktop workspace. GUI changes are transactional and never run the DSP on Qt's thread."""
from .recording import Recording
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from .workflows import parse, save_workflow, load_workflow
import numpy as np

from . import theme
from .plugins import SOURCES, EXPORTERS, filters
from .theme import (
    Qt,
    P,
    C,
    G,
    W,
    Shortcut,
    INK,
    DIM,
    A,
    B,
    BLUE,
    icon,
    label,
    button,
    layout,
    panel,
    Combo,
    Slider,
)
from .pipeline import Pipeline, OPS, FILTERS
from .hub import Hub
from .reference_ui import Alignment
from .imports import Capture
from .import_dialog import ImportDialog
from .charts import Scopes, Response
from .editor import ListView, Canvas, Library, tint


class Studio(W.QWidget):
    def __init__(self, path=None):
        super().__init__()
        self.setObjectName("main")
        self.setStyleSheet(theme.stylesheet())
        self.setWindowIcon(icon("wave", A, 32))
        self.setWindowTitle("mmWaveLab 2.0   /   信号分析工作台")
        self.resize(1490, 920)
        self.setMinimumSize(1100, 700)
        self.refs = [None, None]
        self.show_refs = False
        self.source = Recording(path)
        self.pipe = Pipeline()
        self.selected = 6
        self.pins = [4, 6]
        self.past = []
        self.future = []
        self.pos = min(199, self.source.count - 1)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = None
        self.rev = 0
        self.pending = False
        self.playing = False
        self.mode = 0
        self.deck = self.snapshot_cube = None
        self.snapshot_outputs = {}
        self.last_edit = None
        root = layout(self, gap=0)
        self.header(root)
        wrap = layout(margin=(14, 12, 14, 8), gap=10)
        root.addLayout(wrap, 1)
        body = layout(horizontal=True, gap=11)
        wrap.addLayout(body, 1)
        self.left = panel()
        body.addWidget(self.left)
        self.build_list()
        middle = layout(gap=8)
        body.addLayout(middle, 1)
        self.build_center(middle)
        self.right = panel()
        body.addWidget(self.right)
        self.build_inspector()
        self.transport(wrap)
        self.refresh()
        self.set_mode(0)
        self.timer = C.QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(8)
        self.hotkeys = []
        for key, fn in [
            ("Ctrl+Z", self.undo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+S", self.save),
            ("Ctrl+O", self.load),
            ("Ctrl+K", self.library),
            ("Ctrl+D", self.compare_branch),
            ("Ctrl+P", lambda: self.hub(0)),
            ("Ctrl+Shift+P", lambda: self.hub(1)),
            ("Ctrl+E", self.export_data),
            ("Ctrl+I", self.open_adc),
            ("Ctrl+R", self.align),
            ("Ctrl+G", self.assess),
            ("Ctrl+Shift+G", self.study),
            ("Ctrl+M", self.inspect_signals),
            ("Ctrl+J", self.dashboard),
            ("Ctrl+T", self.lab),
            ("Ctrl+L", self.monitor),
            ("Space", self.toggle_play),
            ("Esc", self.escape),
        ]:
            sc = Shortcut(G.QKeySequence(key), self)
            sc.activated.connect(fn)
            self.hotkeys.append(sc)

    def header(self, root):
        bar = panel("bar")
        root.addWidget(bar)
        row = layout(bar, True, (14, 10, 14, 10), 4)
        logo = self.logo = label("")
        logo.setPixmap(icon("wave", A, 32).pixmap(32, 32))
        row.addWidget(logo)
        row.addWidget(label("mmWaveLab", 20, INK, True))
        row.addSpacing(6)
        self.tabs = []
        for j, (name, s) in enumerate([("list", "工作台"), ("graph", "节点画布"), ("monitor", "监视器")]):
            b = button(name, s, " " + s, lambda j=j: self.set_mode(j))
            b.setCheckable(True)
            self.tabs.append(b)
            row.addWidget(b)
        row.addStretch()
        self.undo_btn = button("undo", "撤销  Ctrl+Z", slot=self.undo)
        self.redo_btn = button("redo", "重做  Ctrl+Y", slot=self.redo)
        row.addWidget(self.undo_btn)
        row.addWidget(self.redo_btn)
        self.theme_btn = button("moon" if theme.light else "sun", "切换浅色 / 深色", slot=self.toggle_theme)
        row.addWidget(self.theme_btn)
        self.lab_btn = button("tune", "科研实验室  Ctrl+T", " 实验", self.lab, "solid", A)
        row.addWidget(self.lab_btn)
        row.addWidget(button("trend", "滑窗评估  Ctrl+G", " 评估", self.assess, "solid", A))
        row.addWidget(button("branch", "复制选中支路并对比  Ctrl+D", " 对比", self.compare_branch))
        tools = button("grid", "研究工具", " 研究  ", style="solid", color=A)
        menu = W.QMenu(tools)
        for name, fn in [
            ("诊断与标注    Ctrl+M", self.inspect_signals),
            ("跨被试评估    Ctrl+Shift+G", self.study),
            ("自由看板与脚本    Ctrl+J", self.dashboard),
            ("流程模板    Ctrl+P", lambda: self.hub(0)),
            ("插件中心    Ctrl+Shift+P", lambda: self.hub(1)),
        ]:
            menu.addAction(name, fn)
        tools.setMenu(menu)
        row.addWidget(tools)
        self.export_btn = button("spectrum", "导出当前两路信号", " 导出", self.export_data)
        row.addWidget(self.export_btn)
        row.addSpacing(8)
        row.addWidget(button("folder", "打开流程配置  Ctrl+O", slot=self.load))
        row.addWidget(button("save", "保存流程与观测配置  Ctrl+S", " 保存", self.save, "solid", A))

    def inspect_signals(self):
        from .inspect_signal import Inspector

        self.pause()
        if self.job or self.pending or self.scopes.data is None or len(self.scopes.data[0]) < 5:
            return self.warn("请等待至少五帧数据处理完成")
        dlg = Inspector(self)
        dlg.exec()
        dlg.deleteLater()

    def study(self):
        from .study_ui import StudyDialog

        self.pause()
        dlg = StudyDialog(self)
        dlg.exec()
        dlg.deleteLater()

    def dashboard(self):
        from .dashboard import Dashboard

        if self.deck is None:
            self.deck = Dashboard(self)
        self.deck.show()
        self.deck.raise_()
        self.deck.refresh_plots()

    def toggle_theme(self):
        theme.light = not theme.light
        theme.settings.setValue("theme", "light" if theme.light else "dark")
        self.theme_btn.glyph = ("moon" if theme.light else "sun", DIM)
        self.go.glyph = ("pause" if self.playing else "play", "#082b26")
        for k, b in enumerate(self.tabs):
            b.glyph = (["list", "graph", "monitor"][k], A if k == self.mode else DIM)
        theme.refresh_theme(self)
        self.setWindowIcon(icon("wave", A, 32))
        self.logo.setPixmap(self.windowIcon().pixmap(32, 32))

    def monitor(self):
        from .live_ui import Monitor

        self.pause()
        dialog = Monitor(self)
        dialog.exec()
        dialog.deleteLater()

    def lab(self):
        from .lab import Lab

        self.pause()
        dialog = Lab(self)
        dialog.exec()
        dialog.deleteLater()

    def assess(self):
        from .evaluation_ui import Evaluation

        self.pause()
        dialog = Evaluation(self)
        dialog.exec()
        dialog.deleteLater()

    def build_list(self):
        box = layout(self.left, margin=(1, 13, 1, 10), gap=7)
        h = layout(horizontal=True, margin=(14, 0, 10, 0))
        h.addWidget(label("算法编排", 16, INK, True))
        h.addStretch()
        h.addWidget(button("plus", "打开算法库  Ctrl+K", " 添加", self.library, "solid", A))
        box.addLayout(h)
        self.flow = ListView(self)
        sc = W.QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.flow)
        self.flow_scroll = sc
        self.flow.setAutoFillBackground(False)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.addWidget(sc, 1)
        self.quick = W.QWidget()
        q = layout(self.quick, margin=(10, 0, 10, 5), gap=6)
        q.addWidget(label("插入到选中节点之后", 12, DIM))
        for pair in [("mean", "band"), ("hampel", "median")]:
            row = layout(horizontal=True, gap=6)
            for k in pair:
                title, glyph, _ = OPS[k]
                b = button(
                    glyph,
                    "插入 " + title,
                    " " + ("Hampel" if k == "hampel" else title),
                    lambda k=k: self.add(k),
                    "solid",
                    BLUE,
                )
                b.setStyleSheet("font-size:12px;padding:3px 4px")
                row.addWidget(b, 1)
            q.addLayout(row)
        box.addWidget(self.quick)
        box.addWidget(panel("line"))
        hint = label("拖动排序   ·   右键分支   ·   开关旁路", 11, DIM)
        hint.setAlignment(Qt.AlignCenter)
        box.addWidget(hint)

    def build_center(self, box):
        h = layout(horizontal=True, gap=7)
        self.selectors = []
        for j, c in enumerate((A, B)):
            h.addWidget(label("AB"[j], 15, c, True))
            sel = Combo()
            sel.setMaximumWidth(190)
            sel.setMinimumWidth(100)
            sel.currentIndexChanged.connect(lambda index, j=j: self.pick(j, index))
            self.selectors.append(sel)
            h.addWidget(sel, 1)
            h.addSpacing(4)
        h.addStretch()
        self.refbtn = button("pulse", "参考信号与时间同步  Ctrl+R", " 参考", self.align, "solid", BLUE)
        self.refbtn.setCheckable(True)
        h.addWidget(self.refbtn)
        self.window = Combo(["5 s", "10 s", "20 s", "30 s"], 1)
        self.window.setFixedWidth(77)
        self.window.setToolTip("观测窗口长度，滚动时最多使用最近 30 秒计算")
        self.window.currentIndexChanged.connect(lambda: self.request())
        h.addWidget(label("窗口", 12, DIM))
        h.addWidget(self.window)
        box.addLayout(h)
        self.split = W.QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(9)
        box.addWidget(self.split, 1)
        self.graphbar = panel()
        g = layout(self.graphbar, margin=(1, 5, 1, 2), gap=4)
        toolbar = layout(horizontal=True, margin=(11, 0, 9, 0))
        toolbar.addWidget(label("处理流程", 14, INK, True))
        toolbar.addWidget(label("拖动端口连线  ·  滚轮缩放", 11, DIM))
        toolbar.addStretch()
        toolbar.addWidget(button("graph", "按拓扑排列", " 自动布局", lambda: self.canvas.arrange()))
        toolbar.addWidget(button("expand", "适应画布", slot=lambda: self.canvas.fit()))
        toolbar.addWidget(button("plus", "打开算法库  Ctrl+K", " 添加", self.library, "solid", A))
        g.addLayout(toolbar)
        self.canvas = Canvas(self)
        g.addWidget(self.canvas, 1)
        self.split.addWidget(self.graphbar)
        self.scopes = Scopes(self)
        self.split.addWidget(self.scopes)

    def build_inspector(self):
        box = layout(self.right, margin=(15, 13, 15, 12), gap=9)
        h = layout(horizontal=True)
        h.addWidget(label("节点参数", 16, INK, True))
        h.addStretch()
        self.power = button("power", "启用 / 旁路", slot=self.toggle, color=A)
        self.power.setCheckable(True)
        h.addWidget(self.power)
        h.addWidget(button("more", "节点操作", slot=self.menu))
        box.addLayout(h)
        box.addWidget(panel("line"))
        self.params = W.QScrollArea()
        self.params.setWidgetResizable(True)
        self.params.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.addWidget(self.params, 1)
        box.addWidget(panel("line"))
        box.addWidget(label("将此节点输出送到", 12, DIM))
        row = layout(horizontal=True)
        self.pinbuttons = []
        for j, color in enumerate((A, B)):
            btn = button(
                "wave",
                "指定观测通道",
                " 观测 " + "AB"[j],
                lambda j=j: self.pin(j, self.selected),
                "solid",
                color,
            )
            btn.setCheckable(True)
            row.addWidget(btn)
            self.pinbuttons.append(btn)
        box.addLayout(row)
        self.delete = button("trash", "移除节点并接回上下游", " 移除节点", self.remove, "flat", B)
        box.addWidget(self.delete)

    def transport(self, box):
        foot = panel()
        box.addWidget(foot)
        h = layout(foot, True, (14, 11, 14, 11), 8)
        self.filebtn = button("folder", "打开信号文件", slot=self.open_adc, color=BLUE)
        h.addWidget(self.filebtn)
        h.addWidget(button("radar", "在线监测  Ctrl+L", " 在线", self.monitor, "solid", A))
        self.filename = label("", 12, INK, True)
        h.addWidget(self.filename)
        h.addSpacing(12)
        h.addWidget(button("prev", "上一帧", slot=lambda: self.step(-1)))
        self.go = button("play", "播放 / 暂停  Space", " 播放", self.toggle_play, "primary", "#082b26")
        self.go.setFixedWidth(82)
        h.addWidget(self.go)
        h.addWidget(button("next", "下一帧", slot=lambda: self.step(1)))
        self.clock = label("", 14, A, True, True)
        self.clock.setMinimumWidth(73)
        h.addWidget(self.clock)
        self.seek = Slider(0, self.source.count - 1, self.pos)
        self.seek.valueChanged.connect(self.scrub)
        h.addWidget(self.seek, 1)
        self.end = label("", 13, DIM, False, True)
        h.addWidget(self.end)
        self.speed = Combo(["0.5 ×", "1.0 ×", "2.0 ×", "4.0 ×"], 1)
        self.speed.setFixedWidth(84)
        h.addWidget(self.speed)
        self.backend = Combo(["NumPy + SciPy", "C++ + SciPy"], int(self.source.op.backend == "cpp"))
        self.has_cpp = bool(self.backend.currentIndex())
        if not self.has_cpp:
            self.backend.model().item(1).setEnabled(False)
        self.backend.setFixedWidth(150)
        self.backend.currentIndexChanged.connect(self.change_backend)
        h.addWidget(self.backend)
        info = layout(horizontal=True, margin=(3, 0, 3, 0))
        self.status = label("", 12, A, True)
        info.addWidget(self.status)
        self.frame = label("", 12, DIM)
        info.addWidget(self.frame)
        info.addStretch()
        self.tip = label("", 12, DIM)
        info.addWidget(self.tip)
        info.addStretch()
        self.delay = label("", 12, DIM)
        self.delay.setMinimumWidth(200)
        self.delay.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        info.addWidget(self.delay)
        box.addLayout(info)
        self.set_source()
        self.backend.setEnabled(not self.source.capture or self.source.title == "ADC")

    def resizeEvent(self, e):
        width = self.width()
        self.export_btn.setText(" 导出" if width >= 1240 else "")
        self.lab_btn.setText(" 实验" if width >= 1190 else "")
        self.quick.setVisible(self.height() >= 845)
        self.left.setFixedWidth(min(294, max(242, int(width * 0.2))))
        self.right.setFixedWidth(min(286, max(246, int(width * 0.195))))
        super().resizeEvent(e)

    def set_source(self):
        self.review_cache = None
        src = self.source
        self.filename.setText(src.title + " / " + src.path.name[:20] if src.path else "模拟信号")
        self.filename.setToolTip(str(src.path) if src.path else "未加载 ADC，使用模拟信号")
        self.end.setText(f"{(src.count-1)*src.period:.2f} s")
        self.seek.setMaximum(src.count - 1)
        self.pos = min(self.pos, src.count - 1)
        self.scopes.data = None
        self.snapshot_cube = None
        self.snapshot_outputs = {}
        if self.deck:
            self.deck.refresh_plots()
        self.request()

    def change_backend(self, index):
        try:
            backend = ("numpy", "cpp")[index]
            src = self.source
            obj = Capture(src.paths, src.capture.profile, backend) if src.capture else src.path
            self.source = Recording(obj, backend)
            self.source.events = src.events.copy()
        except Exception as exc:
            self.backend.blockSignals(True)
            self.backend.setCurrentIndex(int(self.source.op.backend == "cpp"))
            self.backend.blockSignals(False)
            self.warn(str(exc))
            return
        self.set_source()

    def export_data(self):
        self.pause()
        if self.scopes.data is None or self.pending or self.job is not None:
            self.warn("请等待计算完成后再导出")
            return
        a, b = [x.copy() for x in self.scopes.data]
        t = self.scopes.start + np.arange(len(a)) * self.source.period
        name, fmt = W.QFileDialog.getSaveFileName(self, "导出观测数据", "signals", filters(EXPORTERS))
        if name:
            try:
                path = Path(name)
                if not path.suffix:
                    path = path.with_suffix(fmt.rsplit("*", 1)[-1][:-1])
                    if path.exists():
                        raise ValueError("同名文件已存在，请选择其他名称")
                if self.protected(path):
                    raise ValueError("不能覆盖输入文件")
                EXPORTERS[path.suffix.lower()][1](path, t, a, b)
                self.tip.setText("已导出观测窗口")
            except Exception as exc:
                self.warn(str(exc))

    def open_adc(self):
        self.pause()
        names, _ = W.QFileDialog.getOpenFileNames(
            self,
            "打开信号 · 可多选连续 BIN 分片",
            "",
            "采集与数组 (*.bin *.mat *.npy *.npz *.csv *.h5 *.hdf5);;" + filters(SOURCES),
        )
        if not names:
            return
        try:
            paths = [Path(n) for n in names]
            ext = paths[0].suffix.lower()
            if len(paths) > 1 or ext == ".bin" or ext not in SOURCES:
                dlg = ImportDialog(self, paths)
                try:
                    if not dlg.exec():
                        return
                    source = Recording(dlg.capture)
                finally:
                    dlg.deleteLater()
            else:
                source = Recording(paths[0], self.source.op.backend)
            self.install_source(source)
        except Exception as err:
            W.QMessageBox.warning(self, "无法打开数据", str(err))

    def set_refs(self, refs, show):
        self.review_cache = None
        self.refs = refs
        if self.deck:
            self.deck.refresh_plots()
        self.show_refs = show and any(refs)
        self.refbtn.setChecked(self.show_refs)
        self.update_tip()
        self.scopes.hover = None
        self.scopes.focused = None
        self.scopes.update()

    def align(self):
        self.pause()
        dialog = Alignment(self)
        dialog.exec()
        dialog.deleteLater()

    def install_source(self, source):
        self.pipe.check_rate(source.hz)
        self.pause()
        self.set_refs([None, None], False)
        self.source = source
        self.pos = min(round(source.hz * 10) - 1, source.count - 1)
        self.backend.setEnabled(not source.capture or source.title == "ADC")
        self.scopes.hover = None
        self.scopes.spec_bins = 1024
        self.flow.update()
        self.canvas.update()
        self.set_source()
        self.select(self.selected)

    def set_mode(self, j):
        self.mode = j
        for k, b in enumerate(self.tabs):
            b.setChecked(k == j)
            b.setIcon(icon(["list", "graph", "monitor"][k], A if k == j else DIM))
        self.left.setVisible(j == 0)
        self.right.setVisible(j != 2)
        self.graphbar.setVisible(j == 1)
        self.scopes.focused = None
        if j == 1:
            self.split.setSizes([270, 435])
            C.QTimer.singleShot(0, self.canvas.fit)
        self.scopes.update()
        self.update_tip()

    def update_tip(self):
        j = self.mode
        self.tip.setText(
            [
                "参考轨道   ·   Ctrl+R 调节或隐藏" if self.show_refs else "单击距离图选 Bin   ·   悬停联动读数",
                "右键添加分支   ·   拖动分隔条调整画布",
                "单击图表右上角放大   ·   Esc 返回",
            ][j]
        )

    def escape(self):
        if self.scopes.focused is not None:
            self.scopes.focused = None
            self.scopes.update()
        else:
            self.set_mode(0)

    def request(self):
        self.rev += 1
        self.pending = True
        self.seek.blockSignals(True)
        self.seek.setValue(self.pos)
        self.seek.blockSignals(False)
        self.clock.setText(f"{self.pos*self.source.period:.2f} s")
        cfg = self.pipe.nodes[1].params
        self.frame.setText(
            f"  {self.pos+1} / {self.source.count} 帧    ·    {self.source.hz:.4g} Hz    ·    {self.source.title}"
            if self.source.single
            else f"  {self.pos+1} / {self.source.count} 帧    ·    {self.source.hz:.4g} Hz    ·    TX {cfg['channel']//4+1} RX {cfg['channel']%4+1}    ·    Bin {cfg['bin']:02}"
        )
        if not self.playing:
            self.status.setText("●  计算中")

    def tick(self):
        if self.job:
            if not self.job.done():
                return
            job, self.job = self.job, None
            try:
                result = job.result()
            except Exception as exc:
                if self.job_rev != self.rev:
                    return
                self.pause()
                self.scopes.data = None
                self.scopes.update()
                if self.deck:
                    self.deck.refresh_plots()
                self.status.setText("●  处理失败")
                self.warn(str(exc))
                return
            if result and self.job_rev == self.rev:
                self.snapshot_outputs, self.snapshot_cube = result[:2]
                self.scopes.feed(*result)
                if self.deck and self.deck.isVisible():
                    self.deck.refresh_plots()
                self.delay.setText(f"相位处理链  {result[-1]:.2f} ms    ·    {len(self.pipe.nodes)} 节点")
                self.status.setText("●  回放中" if self.playing else "●  已暂停")
        if (
            not self.pending
            and self.playing
            and not self.seek.isSliderDown()
            and perf_counter() >= self.next_time
        ):
            if self.pos == self.source.count - 1:
                self.pause()
                return
            self.pos += 1
            self.request()
            self.next_time = max(
                perf_counter(),
                self.next_time + self.source.period / (0.5, 1, 2, 4)[self.speed.currentIndex()],
            )
        if self.pending:
            self.pending = False
            rev = self.job_rev = self.rev
            self.job = self.pool.submit(
                self.source.run,
                Pipeline(self.pipe.export()),
                self.pos,
                [5, 10, 20, 30][self.window.currentIndex()],
                lambda: rev != self.rev,
            )

    def pause(self):
        if self.playing:
            self.toggle_play()

    def toggle_play(self):
        self.playing = not self.playing
        if self.playing and self.pos == self.source.count - 1:
            self.scrub(0)
        self.next_time = perf_counter()
        self.go.setText(" 暂停" if self.playing else " 播放")
        self.go.setIcon(icon("pause" if self.playing else "play", "#082b26"))
        self.status.setText("●  回放中" if self.playing else "●  已暂停")

    def step(self, d):
        self.pause()
        self.scrub(max(0, min(self.pos + d, self.source.count - 1)))

    def scrub(self, value):
        self.pos = value
        self.request()

    def closeEvent(self, e):
        if self.deck:
            self.deck.close()
        self.timer.stop()
        self.rev += 1
        self.pool.shutdown()
        super().closeEvent(e)

    def snapshot(self):
        return dict(
            version=1,
            nodes=self.pipe.export(),
            pins=self.pins.copy(),
            selected=self.selected,
            window=self.window.currentIndex(),
            positions={str(i): [p.x(), p.y()] for i, p in self.canvas.positions.items()},
        )

    def restore(self, state):
        pipe, ids = parse(state, self.source.hz)
        positions = {
            int(i): P(x, y) for i, (x, y) in state["positions"].items() if abs(x) < 1e6 and abs(y) < 1e6
        }
        self.pipe = pipe
        self.selected = state["selected"]
        self.pins = list(ids)
        self.canvas.positions = positions
        self.window.setCurrentIndex(state["window"])
        self.refresh(auto=False)
        self.canvas.fit()
        self.last_edit = None

    def remember(self, state):
        self.past.append(state)
        del self.past[:-60]
        self.future.clear()
        self.undo_btn.setEnabled(True)
        self.redo_btn.setEnabled(False)

    def edit(self, fn, auto=True):
        before = self.snapshot()
        try:
            fn()
            self.pipe.validate()
            self.pipe.check_rate(self.source.hz)
        except ValueError as exc:
            self.restore(before)
            self.warn(str(exc))
            return
        self.last_edit = None
        self.remember(before)
        self.refresh(auto)

    def history(self, source, target):
        if not source:
            return
        before = self.snapshot()
        try:
            self.restore(source[-1])
        except ValueError as exc:
            self.warn(str(exc))
            return
        source.pop()
        target.append(before)
        self.undo_btn.setEnabled(bool(self.past))
        self.redo_btn.setEnabled(bool(self.future))

    def undo(self):
        self.history(self.past, self.future)

    def redo(self):
        self.history(self.future, self.past)

    def hub(self, tab):
        self.pause()
        dialog = Hub(self, tab)
        dialog.exec()
        if self.deck:
            self.deck.refresh_plots()
        dialog.deleteLater()

    def compare_branch(self):
        if self.selected == 1:
            self.warn("请选择相位提取之后的节点")
            return

        def change():
            ids = self.pipe.duplicate(self.selected)
            leaf = next((i for i in reversed(self.pins) if i in ids), list(ids)[-1])
            self.pins = [leaf, ids[leaf]]
            self.selected = ids[self.selected]

        self.edit(change)
        C.QTimer.singleShot(0, self.reveal_selected)

    def protected(self, path):
        inputs = list(self.source.paths) + [f for tr in self.refs if tr for f in tr.paths]
        return any(
            path.resolve() == f.resolve() or (path.exists() and f.exists() and path.samefile(f))
            for f in inputs
        )

    def save(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "保存算法、布局和观测点", "pipeline.json", "JSON (*.json)")
        if path:
            try:
                if self.protected(Path(path)):
                    self.warn("不能覆盖输入文件")
                    return
                save_workflow(path, self.snapshot())
                self.tip.setText("已保存   " + Path(path).name[:28])
            except OSError as exc:
                self.warn(str(exc))

    def load(self):
        path, _ = W.QFileDialog.getOpenFileName(
            self, "读取算法流程", str(Path(__file__).resolve().parents[1] / "examples"), "JSON (*.json)"
        )
        if path:
            before = self.snapshot()
            try:
                self.restore(load_workflow(path))
                self.remember(before)
            except (OSError, KeyError, AttributeError, TypeError, ValueError, OverflowError) as exc:
                self.restore(before)
                self.warn(f"流程文件无效：{exc}")

    def warn(self, message):
        W.QToolTip.showText(G.QCursor.pos(), message, self)

    def refresh(self, auto=True):
        if auto or set(self.canvas.positions) != set(self.pipe.nodes):
            self.canvas.arrange()
        self.undo_btn.setEnabled(bool(self.past))
        self.redo_btn.setEnabled(bool(self.future))
        self.flow.refresh()
        for j, sel in enumerate(self.selectors):
            sel.blockSignals(True)
            sel.clear()
            for i in self.pipe.walk():
                n = self.pipe.nodes[i]
                sel.addItem(f"{n.title}  ·  {i:02}", i)
            sel.setCurrentIndex(sel.findData(self.pins[j]))
            sel.blockSignals(False)
        self.select(self.selected)
        self.scopes.data = None
        self.scopes.update()
        self.request()

    def add(self, kind, branch=False):
        from .methods import IQ

        if kind in ("pca", "ica", "weighted") and self.source.single:
            return self.warn("融合需要多通道距离谱")
        if kind in IQ and self.snapshot_cube is not None and self.snapshot_cube.dtype.kind != "c":
            return self.warn("此算法需要 IQ 或复数距离谱输入")

        def change():
            if kind in IQ:
                self.selected = self.pipe.add(kind, 1, insert=False)
                self.pins[1] = self.selected
                return
            parent = self.selected
            self.selected = self.pipe.add(kind, parent, insert=not branch)
            for j, idx in enumerate(self.pins):
                if idx == parent and not branch:
                    self.pins[j] = self.selected

        self.edit(change)
        C.QTimer.singleShot(0, self.reveal_selected)

    def reveal_selected(self):
        j = list(self.pipe.walk()).index(self.selected)
        self.flow_scroll.ensureVisible(40, j * 69 + 30, 0, 35)

    def library(self):
        dialog = Library(self)
        if dialog.exec() and dialog.choice:
            self.add(dialog.choice, dialog.branch)
        dialog.deleteLater()

    def toggle(self):
        if self.selected != 1:
            n = self.pipe.nodes[self.selected]
            self.edit(lambda: setattr(n, "enabled", not n.enabled), False)

    def remove(self):
        if self.selected == 1:
            return

        def change():
            i = self.selected
            self.selected = self.pipe.remove(i)
            self.pins = [self.selected if v == i else v for v in self.pins]

        self.edit(change)

    def pick(self, j, index):
        if index >= 0:
            self.pin(j, self.selectors[j].itemData(index))

    def pin(self, j, i):
        self.edit(lambda: self.pins.__setitem__(j, i), False)

    def menu(self, point=None):
        m = W.QMenu(self)
        n = self.pipe.nodes[self.selected]
        m.addSection(f"#{self.selected:02}  {n.title}")
        for branch, label_ in [(False, "在其后插入"), (True, "从此处分支")]:
            sub = m.addMenu(icon("branch" if branch else "plus", A), label_)
            for k, (name, glyph, _) in OPS.items():
                if k == "phase":
                    continue
                sub.addAction(icon(glyph, BLUE), name).triggered.connect(
                    lambda checked=False, k=k, branch=branch: self.add(k, branch)
                )
        m.addSeparator()
        for j in (0, 1):
            m.addAction("送到观测 " + "AB"[j]).triggered.connect(
                lambda checked=False, j=j: self.pin(j, self.selected)
            )
        m.addAction("重命名").triggered.connect(self.rename)
        if self.selected != 1:
            m.addAction("复制支路并对比   Ctrl+D").triggered.connect(self.compare_branch)
            m.addAction("旁路" if n.enabled else "启用").triggered.connect(self.toggle)
            m.addAction("移除节点").triggered.connect(self.remove)
        m.exec(point or G.QCursor.pos())

    def rename(self):
        n = self.pipe.nodes[self.selected]
        s, ok = W.QInputDialog.getText(self, "重命名节点", "名称（最多 30 字）", text=n.title)
        if ok and s.strip():
            self.edit(lambda: setattr(n, "title", s.strip()), False)

    def select(self, i):
        self.selected = i
        self.flow.update()
        self.canvas.update()
        n = self.pipe.nodes[i]
        self.power.setChecked(n.enabled)
        self.power.setEnabled(i != 1)
        self.delete.setEnabled(i != 1)
        for j, b in enumerate(self.pinbuttons):
            b.setChecked(self.pins[j] == i)
        contents = W.QWidget()
        contents.setObjectName("inspector")
        box = layout(contents, margin=(0, 2, 4, 1), gap=8)
        title = layout(horizontal=True)
        title.addWidget(label(f"{i:02}", 14, tint(self, i), True, True))
        name = label(n.title, 16, INK, True)
        name.setWordWrap(True)
        title.addWidget(name, 1)
        box.addLayout(title)
        detail = "Butterworth  /  SOS" if n.kind in FILTERS else OPS[n.kind][0]
        if self.source.single and i == 1:
            detail = "直接输入 · " + self.source.title
        if not n.enabled:
            detail += "    ·    已旁路"
        box.addWidget(label(detail, 12, DIM))
        self.sliders = {}
        self.spins = {}
        self.response = None
        for key, (caption, default, low, high, step) in OPS[n.kind][2].items():
            if n.kind == "phase" and self.source.single:
                continue
            if n.kind in (*FILTERS, "notch") and key in ("hi", "lo", "freq"):
                high = min(high, (np.ceil(self.source.hz * 50) - 1) / 100)
            box.addSpacing(6)
            row = layout(horizontal=True, gap=3)
            row.addWidget(label(caption, 12, DIM), 1)
            if key == "channel":
                spin = Combo([f"TX {k//4+1} RX {k%4+1}" for k in range(12)], n.params[key])
                spin.setFixedWidth(119)
                spin.currentIndexChanged.connect(lambda value: self.param("channel", value))
                row.addWidget(spin)
                box.addLayout(row)
                continue
            spin = W.QSpinBox() if type(default) is int else W.QDoubleSpinBox()
            spin.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
            spin.setKeyboardTracking(False)
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setValue(n.params[key])
            spin.setAlignment(Qt.AlignCenter)
            spin.setFixedWidth(64)
            row.addWidget(spin)
            box.addLayout(row)
            slider = Slider(0, round((high - low) / step), round((n.params[key] - low) / step))
            slider.setFixedHeight(16)
            self.sliders[key] = slider
            self.spins[key] = spin
            slider.valueChanged.connect(
                lambda v, k=key, lo=low, d=step: self.param(k, round(lo + d * v, 3))
            )
            spin.valueChanged.connect(lambda v, k=key: self.param(k, v))
            box.addWidget(slider)
        box.addSpacing(4)
        if n.kind in FILTERS:
            box.addWidget(label("幅频响应   ·   −60 至 0 dB", 11, DIM))
            self.response = Response(n, self.source.hz)
            box.addWidget(self.response)
        notes = {
            "circle": "用选中通道的 IQ 拟合圆心，再取校正相角。建议下游添加解缠，短弧拟合可能不稳定。",
            "iqmean": "减去当前窗口的复数均值后取相角。建议下游添加相位解缠。",
            "dacm": "以差分交乘近似相位增量。弱回波和大相位步进可能放大误差。",
            "exact_dacm": "累积相邻复样本的相位差。真实帧间变化超出 π 时仍有歧义。",
            "pca": "同一距离单元的各通道解缠后去均值，主分量按选定通道投影缩放。",
            "ica": "白化后提取一个独立分量，并投影至当前通道。分量可能随窗口变化。",
            "weighted": "同一距离单元各通道的解缠相位去均值后，按窗口平均幅度加权。",
            "vmd": "三模态近似分解，按中心频率由低到高编号。切换分量检查目标频带。",
            "eemd": "固定随机种子的四对正负噪声分解。计算开销较高，建议先暂停。",
            "emd": "取第 N 个 IMF，分量不足时输出零。请同时检查窗口长度。",
            "harmonics": "回归去除呼吸二次及以上倍频，频带重叠时可能同时削弱真实心跳。",
            "ema": "权重越大，输出越接近当前样本。首次计算使用首点初始化。",
            "savgol": "用居中窗口拟合二次多项式。边缘采用最近值填充，随新帧更新。",
            "notch": "抑制中心频率附近的成分。Q 越大，陷波越窄。请同时检查相邻有效信号。",
            "phase": "取每个通道相干平均后的复数距离谱相位。也可单击距离－时间图选择 Bin。",
            "unwrap": "消除跨越 ±π 时的相位跳变。输入应为弧度相位。",
            "detrend": "在当前计算区间上拟合并减去一条直线。滚动时历史值会更新。",
            "hampel": "使用居中窗口和局部中位数替换离群点。窗口边缘会随新数据更新。",
            "median": "居中窗口，边缘值会随新数据更新。",
            "diff": "当前样本减去指定帧数之前的样本。",
            "mean": "使用当前帧及此前样本计算平均值。",
        }
        if self.source.single:
            notes["phase"] = "输入为相位或 IQ 向量，不需要选择通道和距离单元。"
        info = label(
            notes.get(
                n.kind, f"单向因果滤波，采样率 {self.source.hz:.4g} Hz。" if n.kind in FILTERS else "按当前计算区间重新处理。"
            ),
            11,
            DIM,
        )
        info.setWordWrap(True)
        box.addWidget(info)
        box.addStretch()
        self.params.setWidget(contents)
        contents.setAutoFillBackground(False)

    def param(self, key, value):
        n = self.pipe.nodes[self.selected]
        _, default, low, high, step = OPS[n.kind][2][key]
        value = low + round((value - low) / step) * step
        if type(default) is float:
            value = round(value, 3)
        if n.kind in (*FILTERS, "notch") and key in ("lo", "hi", "freq"):
            value = min(value, float((np.ceil(self.source.hz * 50) - 1) / 100))
        if n.kind == "band":
            if key == "lo":
                value = min(value, round(n.params["hi"] - 0.01, 2))
            if key == "hi":
                value = max(value, round(n.params["lo"] + 0.01, 2))
        if key in self.spins:
            for ctrl, v in ((self.spins[key], value), (self.sliders[key], round((value - low) / step))):
                ctrl.blockSignals(True)
                ctrl.setValue(v)
                ctrl.blockSignals(False)
        if value == n.params[key]:
            return
        now = perf_counter()
        if (
            not self.last_edit
            or self.last_edit[:2] != (self.selected, key)
            or now - self.last_edit[2] > 0.55
        ):
            self.remember(self.snapshot())
        self.last_edit = (self.selected, key, now)
        n.params[key] = value
        if self.response:
            self.response.update()
        self.flow.update()
        self.canvas.update()
        self.request()

    def change_bin(self, value):
        self.select(1)
        self.param("bin", value)
