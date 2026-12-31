"""Modeless, user-arranged linked plots and an opt-in trusted Python scratchpad."""
import contextlib, io, traceback, json
from pathlib import Path
import numpy as np
from .theme import C, Qt, W, A, B, DIM, BLUE, VIOLET, Color, button, label, layout, Combo
from .inspect_signal import plot
from .bridge import export_session
from .plugins import VIEWS


class Dashboard(W.QMainWindow):
    def __init__(self, host):
        super().__init__(host, Qt.Window)
        self.host = host
        self.resize(1170, 735)
        self.setWindowTitle("多窗口观测 · mmWaveLab")
        self.setDockOptions(
            W.QMainWindow.AllowNestedDocks | W.QMainWindow.AllowTabbedDocks | W.QMainWindow.AnimatedDocks
        )
        self.panels = []
        bar = W.QToolBar()
        self.addToolBar(bar)
        bar.setMovable(False)
        for glyph, title, fn in [
            ("plus", "增加图表", self.add_chart),
            ("play", "播放 / 暂停", host.toggle_play),
            ("expand", "重置缩放", self.fit),
            ("save", "保存布局", lambda: self.layout_file(True)),
            ("folder", "恢复布局", lambda: self.layout_file(False)),
            ("list", "Python 控制台", self.console),
            ("save", "Python / MATLAB", self.export),
        ]:
            bar.addWidget(button(glyph, title, " " + title, fn))
        self.statusBar().showMessage("拖动标题栏停靠或双击浮动。滚轮缩放，右键查看绘图菜单。")
        self.add_chart()
        self.add_chart()

    def choices(self):
        return (
            [(k, f"{k:02} · {n.title}") for k, n in self.host.pipe.nodes.items()]
            + [(f"R{i+1}", f"R{i+1} · {r.title}") for i, r in enumerate(self.host.refs) if r]
            + [("view." + key, "插件 · " + value[0]) for key, value in VIEWS.items()]
        )

    def add_chart(self, keys=None):
        import pyqtgraph as pg

        choices = self.choices()
        index = len(self.panels)
        if index >= 64:
            return
        if not keys:
            keys = [self.host.pins[index % 2], None]
        dock = W.QDockWidget(f"观测 {index+1:02}", self)
        dock.setObjectName(f"wave{index}")
        item = W.QWidget()
        dock.setWidget(item)
        box = layout(item, margin=6)
        row = layout(horizontal=True)
        box.addLayout(row)
        selectors = []
        for j, key in enumerate(keys):
            sel = Combo()
            if j:
                sel.addItem("不叠加", None)
            for k, name in choices:
                sel.addItem(name, k)
            sel.setCurrentIndex(max(0, sel.findData(key)))
            row.addWidget(sel, 1)
            selectors.append(sel)
        status = label("", 12, DIM)
        row.addWidget(status)
        chart = plot("时间 / s")
        chart.setMinimumSize(270, 145)
        box.addWidget(chart, 1)
        cursor = pg.InfiniteLine(angle=90, movable=False, pen=Color(BLUE))
        chart.addItem(cursor, ignoreBounds=True)
        curves = [chart.plot(pen=pg.mkPen(Color(c), width=1.6)) for c in (A, B)]
        if self.panels:
            chart.setXLink(self.panels[0][1])
        self.panels.append((dock, chart, selectors, cursor, curves, status))
        self.addDockWidget(Qt.LeftDockWidgetArea if index % 2 == 0 else Qt.RightDockWidgetArea, dock)
        dock.visibilityChanged.connect(lambda visible: self.refresh_plots() if visible else None)
        chart.scene().sigMouseMoved.connect(lambda p: self.cursor_at(chart, p))
        for sel in selectors:
            sel.currentIndexChanged.connect(self.refresh_plots)
        self.refresh_plots()

    def cursor_at(self, chart, p):
        if not chart.sceneBoundingRect().contains(p):
            return
        t = chart.plotItem.vb.mapSceneToView(p).x()
        for _, _, _, line, curves, status in self.panels:
            line.setValue(t)
            vals = []
            for curve in curves:
                x, y = curve.getData()
                if x is None or not len(x) or t < x[0] or t > x[-1]:
                    continue
                i = min(len(x) - 1, np.searchsorted(x, t))
                if i and abs(x[i - 1] - t) < abs(x[i] - t):
                    i -= 1
                vals.append(f"{y[i]:.3g}" if np.isfinite(y[i]) else "—")
            status.setText(f"{t:.2f}s   " + " / ".join(vals))

    def refresh_plots(self):
        host = self.host
        valid = host.scopes.data is not None and not host.pending and not host.job
        choices = self.choices()
        for dock, chart, selectors, _, curves, _ in self.panels:
            for j, (sel, curve) in enumerate(zip(selectors, curves)):
                key = sel.currentData()
                if getattr(sel, "catalog", None) != choices:
                    sel.blockSignals(True)
                    sel.catalog = choices
                    sel.clear()
                    if j:
                        sel.addItem("不叠加", None)
                    for k, name in choices:
                        sel.addItem(name, k)
                    sel.setCurrentIndex(max(0, sel.findData(key)))
                    sel.blockSignals(False)
                    key = sel.currentData()
                if not valid or key is None:
                    curve.clear()
                    continue
                a, b = host.scopes.start, host.scopes.stop
                if isinstance(key, str) and key.startswith("view."):
                    try:
                        from .sdk import view_data

                        y = view_data(
                            VIEWS[key[5:]][1], host.snapshot_outputs, host.source.hz, host.pins
                        )
                        y = y[-len(host.scopes.data[0]) :]
                        curve.setData(np.linspace(a, b, len(y)), y, pen=pg_pen(j), symbol=None)
                    except Exception as exc:
                        curve.clear()
                        self.statusBar().showMessage(str(exc))
                elif isinstance(key, int):
                    y = host.snapshot_outputs[key][-len(host.scopes.data[0]) :]
                    curve.setData(np.linspace(a, b, len(y)), y, pen=pg_pen(j), symbol=None)
                else:
                    ref = host.refs[int(key[1]) - 1]
                    x, y, mask = ref.window(a, b)
                    y = np.where(mask, y, np.nan)
                    gaps = np.flatnonzero(np.diff(x) > 1.5 * ref.step * ref.factor) + 1
                    if len(gaps):
                        y = np.insert(y, gaps, np.nan)
                        x = np.insert(x, gaps, (x[gaps - 1] + x[gaps]) / 2)
                    curve.setData(
                        x,
                        y,
                        connect="finite",
                        pen=None if ref.kind == "ibi" else pg_pen(j),
                        symbol="o" if ref.kind == "ibi" else None,
                    )

    def fit(self):
        for _, chart, *_ in self.panels:
            chart.enableAutoRange()

    def layout_file(self, save):
        fn = W.QFileDialog.getSaveFileName if save else W.QFileDialog.getOpenFileName
        path, _ = fn(self, "布局", "panels.json" if save else "", "JSON (*.json)")
        if not path:
            return
        try:
            if save:
                state = dict(
                    keys=[[s.currentData() for s in panel[2]] for panel in self.panels],
                    layout=bytes(self.saveState().toBase64()).decode("ascii"),
                )
                with Path(path).open("x", encoding="utf8") as f:
                    json.dump(state, f)
            else:
                state = json.loads(Path(path).read_text(encoding="utf8"))
                keys = state["keys"]
                if not 1 <= len(keys) <= 64 or any(len(pair) != 2 for pair in keys):
                    raise ValueError("布局无效")
                for dock, *_ in self.panels:
                    self.removeDockWidget(dock)
                    dock.deleteLater()
                self.panels = []
                for pair in keys:
                    self.add_chart(pair)
                if not self.restoreState(C.QByteArray.fromBase64(state["layout"].encode())):
                    raise ValueError("布局无效")
        except Exception as exc:
            self.statusBar().showMessage(str(exc))

    def console(self):
        if (
            W.QMessageBox.question(
                self,
                "本地 Python",
                "代码具有当前账户全部权限，仅运行自己审阅过的代码。打开控制台？",
                W.QMessageBox.Yes | W.QMessageBox.No,
                W.QMessageBox.No,
            )
            != W.QMessageBox.Yes
        ):
            return
        if not self.ready():
            return
        self.host.pause()
        dlg = Console(self.host)
        dlg.exec()
        dlg.deleteLater()

    def ready(self):
        if self.host.pending or self.host.job or self.host.scopes.data is None:
            self.statusBar().showMessage("请暂停并等待本窗计算完成")
            return False
        return True

    def export(self):
        h = self.host
        h.pause()
        if not self.ready():
            return
        folder, _ = W.QFileDialog.getSaveFileName(self, "指定新目录 · 将包含复数输入和各节点波形", "replay")
        if not folder:
            return
        try:
            export_session(folder, h.snapshot(), h.snapshot_cube, h.snapshot_outputs, h.source.hz, h.pos)
            self.statusBar().showMessage("已导出工作流、Python 回放、MAT 和 MATLAB 检查脚本")
        except Exception as exc:
            self.statusBar().showMessage(str(exc))


def pg_pen(i):
    import pyqtgraph as pg

    return pg.mkPen(Color([A, B][i]), width=1.6)


class Console(W.QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.resize(830, 620)
        self.setWindowTitle("可信本地 Python · 当前计算窗副本")
        box = layout(self, margin=12)
        box.addWidget(label("变量 nodes、cube、fs、t、a、b、np 及 plot(y) 可用。仅执行可信短代码，运行时界面会等待。"))
        self.chart = plot("输出")
        box.addWidget(self.chart, 2)
        self.text = W.QPlainTextEdit("print(fs, list(nodes))\nplot(b)")
        self.log = W.QPlainTextEdit()
        self.log.setReadOnly(True)
        box.addWidget(self.text, 1)
        box.addWidget(button("play", "运行编辑区", " 运行", self.execute, "solid", A))
        box.addWidget(self.log, 1)
        nodes = {k: y.copy() for k, y in host.snapshot_outputs.items()}
        a, b = [nodes[k] for k in host.pins]
        self.env = dict(
            np=np,
            nodes=nodes,
            fs=host.source.hz,
            cube=host.snapshot_cube.copy(),
            a=a,
            b=b,
            t=(np.arange(len(a)) + host.pos + 1 - len(a)) / host.source.hz,
            plot=lambda y: self.chart.plot(np.asarray(y), pen=pg_pen(0), clear=True),
        )

    def execute(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                exec(self.text.toPlainText(), self.env)
            except (Exception, SystemExit, KeyboardInterrupt):
                traceback.print_exc()
        self.log.setPlainText(out.getvalue()[-20000:])
