"""Research workspace. Worker jobs receive a frozen set of controls."""
from pathlib import Path
import json
from threading import Event
from importlib.metadata import version


from .theme import A, B, INK, DIM, W, C, G, Qt, Combo, layout, label, panel, button
from .pipeline import Pipeline
from .plugins import ESTIMATORS
from .evaluation import Target
from .research import analyze, ancestors, variant, MODES, WINDOW
from .figures import csv_bytes, figure, label_change, render
from .archive import Archive


def calculate(src, state, target, cfg, stop, progress):
    data = analyze(src, Pipeline(state["nodes"]), state["pins"], target, cfg, stop, progress)
    if data is None or stop():
        return
    graph = figure(data, cfg)
    preview = render(graph, "png", 155)
    if stop():
        return
    return data.get("rows", []), graph, preview, csv_bytes(data)


class Preview(W.QLabel):
    def show_image(self, png=None):
        self.clear()
        self.image = G.QPixmap()
        if png and self.image.loadFromData(png):
            self.fit()
        else:
            self.setText("设置实验参数后运行，图表将在这里显示")

    def fit(self):
        if not self.image.isNull():
            self.setPixmap(self.image.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        self.fit()


def combo(options):
    w = Combo()
    for key, name in options:
        w.addItem(name, key)
    return w


class Lab(W.QDialog):
    def __init__(self, host, folder=None):
        super().__init__(host)
        self.host = host
        self.folder = (
            Path(folder)
            if folder
            else Path(C.QStandardPaths.writableLocation(C.QStandardPaths.GenericDataLocation))
            / "mmWaveLab"
        )
        self.store = None
        self.job = None
        self.cancel = Event()
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.setWindowTitle("科研实验室   /   mmWaveLab")
        self.resize(1130, 790)
        self.setMinimumSize(950, 640)
        box = layout(self, margin=14, gap=9)
        top = layout(horizontal=True)
        box.addLayout(top)
        top.addWidget(label("科研实验室", 18, INK, True))
        top.addStretch()
        self.tabs = []
        for i, name in enumerate(MODES + ["实验管理"]):
            b = button(
                ("grid", "branch", "radar", "spectrum", "trend", "folder")[i],
                name,
                " " + name,
                lambda i=i: self.switch(i),
                "flat",
                A,
            )
            b.setCheckable(True)
            self.tabs.append(b)
            top.addWidget(b)
        body = layout(horizontal=True, gap=12)
        box.addLayout(body, 1)
        left = panel()
        left.setFixedWidth(304)
        body.addWidget(left)
        col = layout(left, margin=12)
        self.heading = label("", 15, INK, True)
        col.addWidget(self.heading)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        col.addWidget(self.scroll, 1)
        self.fields = W.QWidget()
        self.scroll.setWidget(self.fields)
        self.fields.setAutoFillBackground(False)
        self.form = W.QFormLayout(self.fields)
        self.form.setContentsMargins(0, 0, 6, 0)
        self.form.setVerticalSpacing(7)
        self.form.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        self.widgets = {}

        def add(key, name, w):
            self.widgets[key] = w
            self.form.addRow(name, w)

        add(
            "pin",
            "观测",
            combo([(i, f"{'AB'[i]} · {host.pipe.nodes[k].title}") for i, k in enumerate(host.pins)]),
        )
        self.widgets["pin"].setCurrentIndex(
            host.pins.index(host.selected) if host.selected in host.pins else 1
        )
        add("kind", "目标", combo([("br", "呼吸率"), ("hr", "心率")]))
        add("ref", "参考", Combo())
        add(
            "estimator",
            "估计器",
            combo([("spectrum", "频谱主峰")] + [(k, v[0]) for k, v in ESTIMATORS.items()]),
        )
        add("window", "窗长 / s", combo([(n, str(n)) for n in (20, 10, 30, 5)]))
        add("step", "步长 / s", combo([(n, str(n)) for n in (5, 1, 2, 10)]))
        for axis, name in [("x", "横轴"), ("y", "纵轴")]:
            add(axis, name, Combo())
            add(axis + "s", "取值", W.QLineEdit())
        add(
            "metric",
            "图表指标",
            combo([("mae", "MAE ↓"), ("rmse", "RMSE ↓"), ("focus", "功率集中度 ↑"), ("magnitude", "平均幅度")]),
        )
        add(
            "method",
            "变换",
            combo(
                [
                    ("STFT", "STFT"),
                    ("CWT", "Morlet CWT"),
                    ("HHT", "Hilbert–Huang"),
                    ("SST", "STFT 频率重分配"),
                ]
            ),
        )
        add("segment", "分段 / s", combo([(n, str(n)) for n in (5, 2, 8, 10, 15)]))
        add("paper", "内容", combo([(0, "波形与频谱"), (1, "A/B 波形"), (2, "归一化频谱")]))
        add("family", "字体", combo([("DejaVu Sans", "Sans"), ("DejaVu Serif", "Serif")]))
        add("palette", "曲线", combo([("color", "青绿 / 橙红"), ("mono", "黑白实虚线")]))
        add("max_hz", "频谱上限", combo([(n, f"{n} Hz") for n in (3, 1, 2, 5, 10, 20, 30)]))
        add("mm", "图宽 / mm", combo([(n, str(n)) for n in (180, 150, 120, 90)]))
        add("font", "字号 / pt", combo([(n, str(n)) for n in (10, 8, 9, 11, 12)]))
        add("title", "英文标题", W.QLineEdit())
        self.widgets["title"].setMaxLength(64)
        self.history = W.QListWidget()
        self.history.setStyleSheet(
            "QListWidget {background:transparent;border:none} QListWidget::item {padding:8px}"
        )
        col.addWidget(self.history, 1)
        self.history.currentRowChanged.connect(self.view_saved)
        self.restore_btn = button("undo", "恢复算法、观测点和实验设置", " 恢复配置", self.restore, "solid", A)
        self.bundle = button("save", "导出可由工作台打开的流程和参数", " 导出配置 JSON", self.export_settings, "solid", A)
        self.remove = button("trash", "删除当前归档", " 删除记录", self.delete, "solid", B)
        col.addWidget(self.restore_btn)
        col.addWidget(self.bundle)
        col.addWidget(self.remove)
        self.run = button("", "后台计算，运行中可停止", "运行实验", self.start, "primary")
        col.addWidget(self.run)
        right = layout(gap=8)
        body.addLayout(right, 1)
        self.hint = label("", 12, DIM)
        self.hint.setWordWrap(True)
        right.addWidget(self.hint)
        self.preview = Preview()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
        self.preview.setMinimumHeight(150)
        self.preview.show_image()
        right.addWidget(self.preview, 1)
        self.table = W.QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["配置", "MAE", "RMSE", "配对/总窗", "ΔMAE", "共同窗", "集中度", "幅度"])
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.ResizeToContents)
        self.table.setFixedHeight(166)
        self.table.itemSelectionChanged.connect(self.select_result)
        right.addWidget(self.table)
        self.meta = label("", 12, DIM)
        self.meta.setWordWrap(True)
        right.addWidget(self.meta)
        actions = layout(horizontal=True)
        right.addLayout(actions)
        self.apply_btn = button("undo", "应用选中的实验设置，可 Ctrl+Z 撤销", " 应用选中行", self.apply_row, "solid", A)
        self.best = button("trend", "优先配对数，其次按所选指标定位", " 定位优选", self.choose_best, "solid", A)
        self.save = button("save", "保存流程、图表和数值结果到本机", " 归档实验", self.archive, "solid", A)
        self.format = Combo(["PDF", "SVG", "PNG · 600 dpi", "CSV"])
        self.format.setFixedWidth(138)
        self.output = button("", "将当前结果写入新文件", "导出", self.export, "primary")
        actions.addWidget(self.best)
        actions.addWidget(self.apply_btn)
        actions.addWidget(self.save)
        actions.addStretch()
        actions.addWidget(self.format)
        actions.addWidget(self.output)
        self.note = label("", 12, DIM)
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        self.mode = 0
        self.widgets["pin"].currentIndexChanged.connect(self.adjust_pin)
        self.widgets["kind"].currentIndexChanged.connect(self.references)
        self.widgets["ref"].currentIndexChanged.connect(self.default_metric)
        self.widgets["method"].currentIndexChanged.connect(self.segment)
        for axis in ("x", "y"):
            self.widgets[axis].currentIndexChanged.connect(lambda _, a=axis: self.suggest(a))
        self.adjust_pin()
        for item in self.widgets.values():
            event = item.textChanged if isinstance(item, W.QLineEdit) else item.currentIndexChanged
            event.connect(self.reset)
        self.switch(0)

    def val(self, key):
        item = self.widgets[key]
        return item.text().strip() if isinstance(item, W.QLineEdit) else item.currentData()

    def adjust_pin(self):
        pipe = self.host.pipe
        pin = self.host.pins[self.val("pin")]
        nodes = [pipe.nodes[i] for i in reversed(ancestors(pipe, pin)) if pipe.nodes[i].enabled]
        band = next((n for n in nodes if n.kind == "band"), None)
        self.widgets["kind"].setCurrentIndex(0 if band and band.params["hi"] <= 0.65 else 1)
        self.references()
        keys = [
            f"{n.id}.{key}"
            for n in nodes
            if n.id != 1 or not self.host.source.single
            for key in n.params
        ]
        for axis in ("x", "y"):
            ctrl = self.widgets[axis]
            ctrl.blockSignals(True)
            ctrl.clear()
            for key in keys:
                ctrl.addItem(key, key)
            ctrl.addItem("分析窗长 / s", WINDOW)
            ctrl.setCurrentIndex(
                0
                if axis == "x"
                else next((i for i, k in enumerate(keys) if k.endswith(".order")), len(keys))
            )
            ctrl.blockSignals(False)
            self.suggest(axis)

    def suggest(self, axis):
        key = self.val(axis)
        if not key:
            return
        if key == WINDOW:
            vals = [10, 20, 30]
        else:
            idx, name = key.split(".", 1)
            node = self.host.pipe.nodes[int(idx)]
            from .pipeline import OPS

            _, default, lo, hi, step = OPS[node.kind][2][name]
            v = node.params[name]
            stride = step if type(default) is int else max(step, round(abs(v) * 0.12, 2))
            vals = [round(v + k * stride, 5) for k in range(-2, 3) if lo <= v + k * stride <= hi]
        self.widgets[axis + "s"].setText(", ".join(f"{v:g}" for v in vals))

    def references(self):
        ref = self.widgets["ref"]
        ref.clear()
        if not self.host.source.paths:
            ref.addItem("合成真值", "demo")
        for j, tr in enumerate(self.host.refs):
            if tr and (tr.kind == self.val("kind") or self.val("kind") == "hr" and tr.kind == "pr"):
                ref.addItem(f"R{j+1} · {tr.title}", f"R{j+1}")
        ref.addItem("仅分析信号", "none")
        self.default_metric()

    def default_metric(self):
        self.widgets["metric"].setCurrentIndex(2 if self.val("ref") == "none" else 0)

    def segment(self):
        self.widgets["segment"].setEnabled(self.val("method") in ("STFT", "SST"))

    def switch(self, i):
        if self.mode == 5 and i != 5:
            self.format.setCurrentIndex(0)
        self.format.setEnabled(i != 5)
        self.mode = i
        for k, b in enumerate(self.tabs):
            b.setChecked(k == i)
        history = i == 5
        self.scroll.setVisible(not history)
        self.run.setVisible(not history)
        self.history.setVisible(history)
        self.bundle.setVisible(history)
        self.remove.setVisible(history)
        self.restore_btn.setVisible(history)
        self.save.setVisible(not history)
        self.heading.setText(["扫描设置", "逐个旁路上游节点", "距离单元 00 – 19", "时频设置", "论文图设置", "本地实验档案"][i])
        shared = ["title", "font", "mm"]
        if i < 3:
            shared += ["pin", "kind", "ref", "estimator", "window", "step", "metric"]
        shared += [
            ["x", "xs", "y", "ys"],
            [],
            [],
            ["pin", "kind", "window", "method", "segment"],
            ["window", "paper", "family", "palette", "max_hz"],
            [],
        ][i]
        for key, w in self.widgets.items():
            w.setVisible(key in shared)
            self.form.labelForField(w).setVisible(key in shared)
        self.hint.setText(
            [
                "全记录扫描 · 用逗号分隔取值。参数名前的数字是节点编号。窗长不同时按最长窗口对齐窗末。",
                "在同一记录上分别旁路一个已启用的上游节点。ΔMAE 为共同有效窗上相对基线的变化。",
                "对当前虚拟通道逐个评估距离单元。集中度仅表示频带内峰值附近的功率占比。",
                "截至当前播放位置的连续数据 · 青色为逐时刻最强频率。边缘效应和短窗会影响读数。",
                "导出当前播放位置之前的 A/B 波形和频谱。PDF、SVG 为矢量图，PNG 使用 600 dpi。",
                "本机档案包含派生信号和图。恢复时保留工作台当前输入，不加载原始文件或插件。",
            ][i]
        )
        self.reset()
        if history:
            self.list_saved()
        self.segment()

    def reset(self):
        self.rows = []
        self.graph = None
        self.data = None
        self.apply_btn.hide()
        self.best.hide()
        self.meta.clear()
        self.table.hide()
        self.preview.show_image()
        self.save.setEnabled(False)
        self.output.setEnabled(False)
        self.note.setText("使用当前工作台输入与流程副本。结果只在点击归档或导出时保存。")

    def start(self):
        if self.job:
            self.cancel.set()
            self.note.setText("正在停止…")
            return
        self.reset()
        try:
            host = self.host
            cfg = {key: self.val(key) for key in self.widgets}
            cfg.update(
                mode=self.mode,
                pos=host.pos,
                fs=host.source.hz,
                frames=host.source.count,
                backend=host.source.op.backend,
                bin=host.pipe.nodes[1].params["bin"],
                source="file" if host.source.paths else "demo",
            )
            if self.mode < 3 and cfg["metric"] in ("mae", "rmse") and cfg["ref"] == "none":
                raise ValueError("计算误差需要速率参考，请按 Ctrl+R 导入或改用集中度")
            if self.mode < 3 and cfg["metric"] == "magnitude" and host.source.single:
                raise ValueError("相位输入没有距离幅度")
            tr = host.refs[int(cfg["ref"][1]) - 1] if cfg["ref"].startswith("R") else None
            if tr:
                cfg.update(offset=tr.offset, ppm=tr.ppm, reference_kind=tr.kind)
            target = Target(cfg["kind"], tr, cfg["ref"] == "demo", cfg["ref"], cfg["estimator"])
            self.state = host.snapshot()
            self.config = cfg
            self.progress = (0, 0)
            self.cancel.clear()
            self.job = host.pool.submit(
                calculate, host.source, self.state, target, cfg, self.cancel.is_set, self.advance
            )
            self.busy(True)
            self.timer.start(60)
        except Exception as exc:
            self.note.setText(str(exc)[:155])

    def advance(self, i, n):
        self.progress = i, n

    def busy(self, value):
        for tab in self.tabs:
            tab.setEnabled(not value)
        self.scroll.setEnabled(not value)
        self.run.setText("停止实验" if value else "运行实验")

    def poll(self):
        if not self.job.done():
            a, b = self.progress
            self.note.setText(f"正在处理第 {a} / {b} 窗…" if b and a < b else "正在计算并绘图…")
            return
        job, self.job = self.job, None
        self.timer.stop()
        self.busy(False)
        try:
            result = job.result()
            if self.cancel.is_set() or not result:
                self.note.setText("已停止，未写入文件")
                return
            self.rows, self.graph, self.png, self.data = result
            self.preview.show_image(self.png)
            self.save.setEnabled(True)
            self.output.setEnabled(True)
            self.note.setText("完成 · 导出和归档可能包含研究数据，请保存在私人目录。")
            if self.rows:
                self.show_table()
            else:
                self.meta.setText(
                    "CSV 含完整数值结果。频谱按各自峰值归一化。" if self.mode == 4 else "CSV 含时间、峰频、每分钟速率和各频率的相对功率。"
                )
        except Exception as exc:
            self.note.setText(f"实验失败 · {exc}"[:180])

    def show_table(self):
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            name = label_change(r["change"])
            if self.mode == 1 and i:
                name += f" {self.host.pipe.nodes[r['change']['off']].title}"
            vals = [
                name,
                r["mae"],
                r["rmse"],
                f"{r['paired']}/{r['windows']}",
                r["delta"],
                str(r["common"]),
                r["focus"],
                r["magnitude"],
            ]
            for j, v in enumerate(vals):
                self.table.setItem(
                    i,
                    j,
                    W.QTableWidgetItem("—" if v is None else v if isinstance(v, str) else f"{v:.4g}"),
                )
        self.table.show()
        self.table.clearSelection()
        self.table.scrollToTop()
        self.apply_btn.show()
        self.best.show()
        self.apply_btn.setEnabled(False)
        self.meta.setText("选择表格行可应用配置。ΔMAE 为同窗长配对差。参考缺失时不计算误差。")

    def choose_best(self):
        key = self.config["metric"]
        error = key in ("mae", "rmse")
        valid = [i for i, r in enumerate(self.rows) if i and r[key] is not None]
        if not valid:
            self.note.setText("没有该指标的有效结果")
            return

        def score(i):
            r = self.rows[i]
            return (-r["paired"], r[key]) if error else (0, -r[key])

        i = min(valid, key=score)
        self.table.selectRow(i)
        self.table.scrollToItem(self.table.item(i, 0))
        self.note.setText("已选中候选行。误差指标先选配对窗最多的组合，再取误差最小值。请用独立记录验证。")

    def select_result(self):
        self.apply_btn.setEnabled(bool(self.table.selectedItems()) and self.table.currentRow() > 0)

    def apply_row(self):
        i = self.table.currentRow()
        if i <= 0:
            return
        ch = self.rows[i]["change"]
        p = variant(self.host.pipe, ch)
        seconds = ch.get(WINDOW)
        if seconds and seconds not in (5, 10, 20, 30):
            self.note.setText("工作台仅支持 5、10、20、30 秒显示窗。该组合仅供评估。")
            return

        def commit():
            self.host.pipe = p
            if seconds:
                self.host.window.setCurrentIndex([5, 10, 20, 30].index(seconds))

        self.host.edit(commit, auto=False)
        self.accept()

    def export(self):
        fmt = ("pdf", "svg", "png", "csv")[self.format.currentIndex()]
        path, _ = W.QFileDialog.getSaveFileName(
            self, "导出本地研究结果", "experiment." + fmt, f"{fmt.upper()} (*.{fmt})"
        )
        if not path:
            return
        try:
            data = self.data if fmt == "csv" else render(self.graph, fmt, 600)
            with Path(path).open("xb") as f:
                f.write(data)
            self.note.setText("已导出")
        except Exception as exc:
            self.note.setText(str(exc)[:150])

    def storage(self):
        if self.store is None:
            self.store = Archive(self.folder / "experiments.sqlite3")
        return self.store

    def archive(self):
        name, ok = W.QInputDialog.getText(self, "归档至本机 · 包含派生曲线和结果", "实验名（可包含本地记录编号）")
        if not ok:
            return
        try:
            from . import __version__

            self.config["app_version"] = __version__
            self.config["versions"] = {
                k: version(k) for k in ("numpy", "scipy", "matplotlib", "PyWavelets")
            }
            idx = self.storage().save(name, self.config, self.state, self.png, self.data)
            self.note.setText(f"已归档 #{idx} · 在实验管理中查看")
        except Exception as exc:
            self.note.setText(str(exc)[:150])

    def list_saved(self):
        self.history.clear()
        self.bundle.setEnabled(False)
        self.restore_btn.setEnabled(False)
        self.remove.setEnabled(False)
        try:
            self.entries = self.storage().entries()
            for idx, name, when, ver in self.entries:
                self.history.addItem(f"#{idx}   {name[:22]}\n{when[:16]}   ·   v{ver}")
            if self.entries:
                self.history.setCurrentRow(0)
            else:
                self.note.setText("暂无归档。实验完成后点「归档实验」保存本机副本。")
        except Exception as exc:
            self.note.setText(str(exc)[:150])

    def view_saved(self, i):
        self.reset()
        self.bundle.setEnabled(False)
        self.restore_btn.setEnabled(False)
        self.remove.setEnabled(i >= 0)
        if i < 0:
            return
        try:
            self.saved, png, self.data = self.storage().read(self.entries[i][0])
            self.preview.show_image(png)
            c = self.saved["config"]
            self.meta.setText(
                f"{MODES[c['mode']]}    ·    {c['fs']} Hz    ·    {c['frames']} 帧    ·    {c['window']} s    ·    {c['estimator']}    ·    {c['ref']}"
            )
            self.meta.setText(
                self.meta.text()
                + f"    ·    播放位置 {c['pos']/c['fs']:.2f} s    ·    {c['backend']}    ·    {c['source']}"
            )
            self.format.setCurrentIndex(3)
            self.format.setEnabled(False)
            self.output.setEnabled(True)
            self.bundle.setEnabled(True)
            self.restore_btn.setEnabled(True)
            self.note.setText("可导出历史数值 CSV。恢复配置后请核对当前输入和参考信号，再重新计算。")
        except Exception as exc:
            self.note.setText(str(exc)[:150])

    def export_settings(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "导出实验配置（含节点名称）", "settings.json", "JSON (*.json)")
        if not path:
            return
        try:
            with Path(path).open("x", encoding="utf8") as f:
                json.dump(self.saved, f, ensure_ascii=False, indent=2, allow_nan=False)
            self.note.setText("已导出。Ctrl+O 可读取其中的算法流程。")
        except OSError as exc:
            self.note.setText(str(exc)[:150])

    def restore(self):
        if self.history.currentRow() < 0:
            return
        host = self.host
        prev = host.snapshot()
        try:
            cfg = self.saved["config"]
            if cfg["estimator"] != "spectrum" and cfg["estimator"] not in ESTIMATORS:
                raise ValueError("请先加载归档所用估计器插件")
            if cfg["mode"] == 2 and host.source.single:
                raise ValueError("当前输入无距离维度")
            host.restore(self.saved["state"])
            self.switch(cfg["mode"])
            self.widgets["pin"].setCurrentIndex(cfg["pin"])
            self.adjust_pin()
            for key, w in self.widgets.items():
                if key == "pin":
                    continue
                if isinstance(w, W.QLineEdit):
                    w.setText(cfg[key])
                else:
                    i = w.findData(cfg[key])
                    if i >= 0:
                        w.setCurrentIndex(i)
                    elif key == "ref":
                        w.setCurrentIndex(w.findData("none"))
                    elif key in ("x", "y") and cfg["mode"] == 0:
                        raise ValueError("当前数据源不支持归档参数")
            if cfg["mode"] >= 3:
                host.scrub(min(cfg["pos"], host.source.count - 1))
            host.remember(prev)
            self.note.setText("已恢复流程和实验设置。请重新核对参考来源和对齐参数，原始文件不会自动切换。")
        except Exception as exc:
            host.restore(prev)
            self.note.setText(str(exc)[:155])

    def delete(self):
        i = self.history.currentRow()
        if i < 0:
            return
        if W.QMessageBox.question(self, "删除实验", "删除这条本机归档？") == W.QMessageBox.Yes:
            try:
                self.storage().delete(self.entries[i][0])
                self.list_saved()
            except Exception as exc:
                self.note.setText(str(exc)[:150])

    def reject(self):
        if self.job:
            self.cancel.set()
            return
        super().reject()
