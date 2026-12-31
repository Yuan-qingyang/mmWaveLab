from pathlib import Path
from threading import Event
from . import study
from .pipeline import Pipeline
from .plugins import ESTIMATORS
from .figures import render
from .lab import Preview, combo
from .theme import A, INK, DIM, C, W, Qt, label, button, layout


def score(records, state, config, stop, progress):
    partitions = study.folds(records, config["mode"], config["k"])
    data = study.observations(
        records,
        Pipeline(state["nodes"]),
        state["pins"],
        config["kind"],
        config["methods"],
        config["window"],
        config["step"],
        stop,
        progress,
    )
    if stop():
        return
    result = study.compare(records, data, partitions)
    fig = study.plots(result)
    return result, fig, render(fig, "png", 125)


class StudyDialog(W.QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setWindowTitle("跨被试验证与论文统计")
        self.resize(1100, 800)
        box = layout(self, margin=15)
        top = layout(horizontal=True)
        box.addLayout(top)
        top.addWidget(label("跨被试验证", 19, INK, True))
        self.data_label = label("", 12, DIM)
        top.addWidget(self.data_label, 1)
        self.demo = button(
            "pulse",
            "六位模拟被试",
            " 合成示例",
            lambda: self.use([study.Record(f"S{i:02}", None, None) for i in range(1, 7)], True),
            "solid",
            A,
        )
        self.read = button("folder", "参考相对清单定位", " 读取清单", self.open_manifest, "solid", A)
        self.template = button("save", "生成 CSV 表头", " 清单模板", self.save_template)
        for w in (self.demo, self.read, self.template):
            top.addWidget(w)
        self.options = W.QWidget()
        opts = layout(self.options, horizontal=True)
        box.addWidget(self.options)
        methods = [("spectrum", "频谱主峰")] + [(k, v[0]) for k, v in ESTIMATORS.items()]
        self.pick = {}
        for key, title, values, width in [
            ("mode", "方案", [("loso", "留一被试"), ("group", "分组 K 折"), ("holdout", "独立测试")], 116),
            ("k", "K", [(i, str(i)) for i in (3, 2, 4, 5, 6, 10)], 64),
            ("kind", "目标", [("hr", "心率"), ("br", "呼吸率")], 95),
            ("A", "A", methods, 133),
            ("B", "B", methods, 133),
            ("window", "窗 s", [(i, str(i)) for i in (20, 10, 30)], 72),
            ("step", "步 s", [(i, str(i)) for i in (5, 1, 2, 10)], 69),
        ]:
            field = combo(values)
            self.pick[key] = field
            field.setFixedWidth(width)
            opts.addWidget(label(title, 12, DIM))
            opts.addWidget(field)
            field.currentIndexChanged.connect(self.clear)
        self.run = button("", "运行或停止", "运行验证", self.start, "primary")
        top.addWidget(self.run)
        self.methods = label("", 13, A, True)
        box.addWidget(self.methods)
        self.preview = Preview()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
        self.preview.setMinimumHeight(210)
        self.preview.image = None
        box.addWidget(self.preview, 1)
        self.table = W.QTableWidget()
        self.table.setFixedHeight(152)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        box.addWidget(self.table)
        bottom = layout(horizontal=True)
        box.addLayout(bottom)
        self.note = label("", 12, DIM)
        self.note.setWordWrap(True)
        bottom.addWidget(self.note, 1)
        self.page = combo(
            [("subjects", "被试明细"), ("scores", "误差与一致性"), ("folds", "分组与选择"), ("contrast", "配对统计")]
        )
        self.page.setFixedWidth(150)
        self.page.currentIndexChanged.connect(self.show_data)
        bottom.addWidget(self.page)
        self.save = button("save", "输出含标签和速率的私人数据", " 导出统计包", self.write, "solid", A)
        bottom.addWidget(self.save)
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.stop = Event()
        self.job = None
        self.pick["B"].setCurrentIndex(1)
        self.demo.click()

    def clear(self):
        if hasattr(self, "records"):
            self.update_nodes()
        self.result = None
        self.save.setEnabled(False)
        self.table.setRowCount(0)
        self.preview.show_image()
        self.preview.setText("载入本地匿名清单，或直接运行合成示例")
        self.pick["k"].setEnabled(self.pick["mode"].currentData() == "group")
        self.note.setText("两路均评分同一目标。每折按开发被试平均 MAE 选 A 或 B，平局取 A。默认节点分别用于呼吸和心率，请先调整观测点。")

    def use(self, records, demo):
        self.clear()
        self.records = records
        self.synthetic = demo
        self.data_label.setText(
            ("合成示例" if demo else "本地清单")
            + f"   ·   {len(set(r.subject for r in records))} 人   /   {len(records)} 条"
        )
        self.update_nodes()

    def update_nodes(self):
        pins = self.host.pins
        if self.synthetic:
            pins = [pins[1]] * 2 if self.pick["kind"].currentData() == "hr" else [pins[0]] * 2
        self.methods.setText(
            "     ".join(f"{k}   {self.host.pipe.nodes[i].title}  #{i}" for k, i in zip("AB", pins))
        )
        return pins

    def open_manifest(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "打开本地被试清单", "", "CSV (*.csv)")
        if path:
            try:
                self.use(study.manifest(path), False)
            except Exception as exc:
                self.note.setText(str(exc)[:150])

    def save_template(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "清单模板", "study.csv", "CSV (*.csv)")
        if path:
            try:
                with Path(path).open("x", encoding="utf-8-sig") as f:
                    f.write(
                        "subject,radar,reference,profile,events,scene,posture,distance_m,angle_deg,split,offset,ppm\n"
                    )
                self.note.setText("雷达与参考文件按清单目录解析。参考表需要 time_s 和 hr 或 br。")
            except Exception as exc:
                self.note.setText(str(exc))

    def start(self):
        if self.job:
            self.stop.set()
            return
        self.clear()
        self.stop.clear()
        self.config = {key: w.currentData() for key, w in self.pick.items()}
        self.config.update(methods=[self.config["A"], self.config["B"]], synthetic=self.synthetic)
        self.state = self.host.snapshot()
        self.state["pins"] = self.update_nodes().copy()
        self.progress = ""
        self.job = self.host.pool.submit(
            score, self.records, self.state, self.config, self.stop.is_set, self.advance
        )
        self.busy(True)
        self.timer.start(80)

    def advance(self, i, n, j, m):
        self.progress = f"记录 {i}/{n}    ·    窗口 {j}/{m}"

    def busy(self, yes):
        for w in (self.options, self.read, self.demo):
            w.setEnabled(not yes)
        self.run.setText("停止" if yes else "运行验证")

    def poll(self):
        if not self.job.done():
            self.note.setText(self.progress or "正在验证分组…")
            return
        job, self.job = self.job, None
        self.timer.stop()
        self.busy(False)
        try:
            result = job.result()
            if self.stop.is_set():
                self.note.setText("已停止")
                return
            self.result, self.fig, png = result
            self.preview.show_image(png)
            self.show_data()
            self.save.setEnabled(True)
            delta = self.result["contrast"][0][1]
            self.note.setText(f"共同有效窗 · 按被试平均 MAE 差 B − A {delta:+.3f} 次/min。图中为窗口描述统计，重叠窗口非独立样本。")
        except Exception as exc:
            self.note.setText(str(exc)[:170])

    def show_data(self):
        if not self.result:
            return
        key = self.page.currentData()
        headers = study.HEADERS[key].split()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self.result[key]))
        for i, row in enumerate(self.result[key]):
            for j, v in enumerate(row):
                item = W.QTableWidgetItem(
                    "—" if v is None else f"{v:.4g}" if isinstance(v, float) else str(v)
                )
                item.setToolTip(item.text())
                self.table.setItem(i, j, item)

    def write(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "选择新的私人目录（含匿名编号和参考值）", "study-results")
        if path:
            try:
                study.export(path, self.result, self.fig, dict(state=self.state, config=self.config))
                self.note.setText("已导出工作簿、CSV、PDF、SVG、LaTeX 和流程配置")
            except Exception as exc:
                self.note.setText(str(exc)[:160])

    def reject(self):
        if self.job:
            self.stop.set()
            return
        super().reject()
