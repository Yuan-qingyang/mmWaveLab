"""Batch assessment for the current pair of observation nodes."""
from threading import Event
from dataclasses import replace
from .plugins import ESTIMATORS
from .report import report

from .theme import A, B, C, DIM, INK, W, Qt, Combo, layout, label, button, panel
from .pipeline import Pipeline
from .evaluation import Target, evaluate, summary, export


from .review import Results, Timeline, fmt
from .diagnostics import paired, detail, select_rows


class Evaluation(W.QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setWindowTitle("滑窗评估  /  mmWaveLab")
        self.resize(998, 762)
        self.job = None
        self.cancel = Event()
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.rows = []
        box = layout(self, margin=16, gap=9)
        head = layout(horizontal=True)
        box.addLayout(head)
        head.addWidget(label("滑窗评估", 20, INK, True))
        head.addStretch()
        self.window = Combo(["10", "20", "30"], 1)
        self.step = Combo(["1", "2", "5", "10"], 2)
        for title, ctrl in [("窗长 / s", self.window), ("步长 / s", self.step)]:
            head.addWidget(label(title, 12, DIM))
            ctrl.setFixedWidth(76)
            head.addWidget(ctrl)
        self.run = button("", "按当前流程计算完整记录", "开始评估", self.start, "primary")
        head.addWidget(self.run)
        cards = layout(horizontal=True, gap=14)
        box.addLayout(cards)
        self.options = []
        names = []
        for kind, name in [("br", "呼吸率"), ("hr", "心率")]:
            if not host.source.paths:
                self.options.append(Target(kind, synthetic=True, slot="demo"))
                names.append(name + "  /  合成真值")
            for j, tr in enumerate(host.refs):
                if tr and (tr.kind == kind or (kind == "hr" and tr.kind == "pr")):
                    self.options.append(Target(kind, tr, slot=f"R{j+1}-{tr.kind}"))
                    names.append(name + f"  /  R{j+1} " + tr.title)
            self.options.append(Target(kind, slot="none"))
            names.append(name + "  /  仅估计")
        self.selectors = []
        self.methods = []
        self.ids = ["spectrum", *ESTIMATORS]
        self.metrics = []
        self.details = []
        for j, color in enumerate((A, B)):
            frame = panel()
            cards.addWidget(frame, 1)
            col = layout(frame, margin=14)
            node = host.pipe.nodes[host.pins[j]]
            col.addWidget(
                label(f"{'AB'[j]}    {node.title[:18]}   ·   {host.pins[j]:02}", 15, color, True)
            )
            kind = ("br", "hr")[j]
            if node.kind == "band" and node.enabled:
                if node.params["hi"] <= 0.65:
                    kind = "br"
                elif node.params["lo"] >= 0.65:
                    kind = "hr"
            sel = Combo(names, next(i for i, t in enumerate(self.options) if t.kind == kind))
            self.selectors.append(sel)
            col.addWidget(sel)
            method = Combo(["频谱主峰"] + [ESTIMATORS[k][0] for k in self.ids[1:]])
            self.methods.append(method)
            col.addWidget(method)
            metric = layout(horizontal=True)
            col.addLayout(metric)
            values = []
            for title in ["MAE", "RMSE", "配对覆盖率", "有效窗 / 总窗"]:
                cell = layout(gap=2)
                metric.addLayout(cell, 1)
                cell.addWidget(label(title, 12, DIM))
                v = label("—", 18, INK, True, True)
                cell.addWidget(v)
                values.append(v)
            self.metrics.append(values)
            info = label("", 12, DIM)
            self.details.append(info)
            col.addWidget(info)
        self.controls = [self.window, self.step, *self.selectors, *self.methods]
        for ctrl in self.controls:
            ctrl.currentIndexChanged.connect(self.clear)
        self.note = label("按窗口计算频谱主峰。参考仅接受速率列，波形请先在工作台对齐。", 12, DIM)
        box.addWidget(self.note)
        self.timeline = Timeline(self, self.seek_row)
        box.addWidget(self.timeline)
        self.tools = W.QWidget()
        tools = layout(self.tools, horizontal=True, gap=6)
        box.addWidget(self.tools)
        self.channel = Combo(["全部观测", "仅 A", "仅 B"])
        self.condition = Combo(["所有窗口", "绝对误差 ≥", "缺估计", "缺参考", "谐波候选", "可评分"])
        self.rank = Combo(["按时间", "绝对误差降序", "耗时降序"])
        self.threshold = W.QDoubleSpinBox()
        self.threshold.setRange(0, 10000)
        self.threshold.setDecimals(3)
        self.threshold.setValue(3.0)
        self.threshold.setSingleStep(0.5)
        self.threshold.setKeyboardTracking(False)
        for ctrl, width in [
            (self.channel, 111),
            (self.condition, 134),
            (self.threshold, 105),
            (self.rank, 142),
        ]:
            ctrl.setFixedWidth(width)
            tools.addWidget(ctrl)
        tools.addStretch()
        self.count = label("", 12, DIM)
        tools.addWidget(self.count)
        self.subset = button("save", "按当前筛选和排序导出", " 导出筛选", lambda: self.write(True), "solid", A)
        tools.addWidget(self.subset)
        for combo in (self.channel, self.condition, self.rank):
            combo.currentIndexChanged.connect(self.filter_rows)
        self.threshold.valueChanged.connect(self.filter_rows)
        self.table = W.QTableView()
        self.model = Results(self.table)
        self.table.setModel(self.model)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.Fixed)
        self.table.setColumnWidth(0, 170)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.doubleClicked.connect(lambda idx: self.jump(idx.row(), idx.column()))
        box.addWidget(self.table, 1)
        foot = layout(horizontal=True)
        box.addLayout(foot)
        self.feedback = label("单位 · 次/min    双击定位    导出包含参考值", 12, DIM)
        foot.addWidget(self.feedback)
        foot.addStretch()
        self.save = button("save", "保存全部窗口", " 导出 CSV", self.write, "solid", A)
        self.report_btn = button("list", "导出含参考速率的 Markdown 报告", " 报告", self.write_report, "solid", A)
        foot.addWidget(self.report_btn)
        foot.addWidget(self.save)
        foot.addWidget(button("", "关闭", "关闭", self.reject))
        self.clear()
        self.key = (host.pipe.export(), tuple(host.pins), tuple(ESTIMATORS.items()))
        cached = getattr(host, "review_cache", None)
        if cached and cached[0] == self.key:
            _, indices, filters, rows, targets, focus = cached
            for ctrl, value in zip(self.controls, indices):
                ctrl.setCurrentIndex(value)
            self.targets = targets
            for ctrl, value in zip((self.channel, self.condition, self.rank), filters):
                ctrl.setCurrentIndex(value)
            self.threshold.setValue(filters[-1])
            self.display(rows)
            position = next((i for i, r in enumerate(self.model.rows) if r is focus), None)
            if position is not None:
                self.table.selectRow(position)
                self.table.scrollTo(self.model.index(position, 0), W.QAbstractItemView.PositionAtCenter)

    def clear(self):
        self.rows = []
        self.feedback.setText("单位 · 次/min    双击定位    导出包含参考值")
        self.model.show_rows([])
        self.tools.hide()
        self.timeline.set_rows([])
        for info in self.details:
            info.clear()
        self.save.setEnabled(False)
        self.report_btn.setEnabled(False)
        for group in self.metrics:
            for v in group:
                v.setText("—")
        self.note.setText("呼吸 0.10–0.50 Hz    ·    心率 0.80–2.00 Hz    ·    参考请选择速率列，波形不参与评分")

    def start(self):
        if self.job:
            self.cancel.set()
            return
        self.clear()
        self.host.review_cache = None
        self.cancel.clear()
        self.targets = [
            replace(self.options[s.currentIndex()], method=self.ids[m.currentIndex()])
            for s, m in zip(self.selectors, self.methods)
        ]
        self.progress = (0, 0)
        for ctrl in self.controls:
            ctrl.setEnabled(False)
        self.run.setText("停止评估")
        host = self.host
        self.job = host.pool.submit(
            evaluate,
            host.source,
            Pipeline(host.pipe.export()),
            tuple(host.pins),
            self.targets,
            int(self.window.currentText()),
            int(self.step.currentText()),
            self.cancel.is_set,
            self.advance,
        )
        self.timer.start(60)

    def advance(self, i, n):
        self.progress = i, n

    def poll(self):
        if not self.job.done():
            self.note.setText("正在计算    %d / %d 窗" % self.progress)
            return
        self.timer.stop()
        job, self.job = self.job, None
        self.run.setText("开始评估")
        for ctrl in self.controls:
            ctrl.setEnabled(True)
        try:
            rows = job.result()
            if self.cancel.is_set():
                self.note.setText("已停止评估")
                return
            self.display(rows)
        except Exception as exc:
            self.note.setText(str(exc)[:95])

    def display(self, rows):
        self.rows = rows
        for j, labels in enumerate(self.metrics):
            part = rows[j::2]
            n, mae, rmse = summary(part)
            for widget, value in zip(
                labels, [fmt(mae), fmt(rmse), f"{n/len(part):.0%}", f"{n}/{len(part)}"]
            ):
                widget.setText(value)
            d = detail(part)
            self.details[j].setText(
                f"偏差 {fmt(d.bias)}    ·    绝对误差 P95 {fmt(d.p95)}    ·    缺估计 {d.no_estimate} 窗"
            )
        comparison = paired(rows, self.targets)
        self.note.setText(
            comparison.describe() if comparison else "全程统计    ·    选择相同目标与参考且有共同有效窗时显示 A/B 配对结果"
        )
        self.tools.show()
        self.timeline.set_rows(rows, self.targets)
        self.filter_rows()
        self.save.setEnabled(True)
        self.report_btn.setEnabled(True)

    def filter_rows(self):
        self.threshold.setEnabled(self.condition.currentIndex() == 1)
        if not self.rows:
            return
        view = select_rows(
            self.rows,
            self.channel.currentIndex(),
            self.condition.currentIndex(),
            self.threshold.value(),
            self.rank.currentIndex(),
        )
        self.model.show_rows(view)
        self.count.setText(f"{len(view):,} / {len(self.rows):,} 行")
        self.subset.setEnabled(bool(view))

    def jump(self, i, column):
        self.seek_row(self.model.rows[i])

    def seek_row(self, row):
        self.host.review_cache = (
            self.key,
            [ctrl.currentIndex() for ctrl in self.controls],
            [
                self.channel.currentIndex(),
                self.condition.currentIndex(),
                self.rank.currentIndex(),
                self.threshold.value(),
            ],
            self.rows,
            self.targets,
            row,
        )
        self.host.window.setCurrentIndex(self.window.currentIndex() + 1)
        self.host.scrub(round(row.end_s * self.host.source.hz) - 1)
        self.host.tip.setText("Ctrl+G 返回评估列表")
        self.accept()

    def write_report(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "导出含参考值的报告", "evaluation.md", "Markdown (*.md)")
        if not path:
            return
        try:
            report(
                path,
                self.rows,
                self.targets,
                self.host.source.hz,
                int(self.step.currentText()),
                self.host.source.events,
            )
            self.feedback.setText("报告已导出")
        except FileExistsError:
            self.feedback.setText("文件已存在，请使用新文件名")
        except OSError as exc:
            self.feedback.setText(str(exc)[:45])

    def write(self, subset=False):
        path, _ = W.QFileDialog.getSaveFileName(
            self, "导出含参考速率的评估结果", "review.csv" if subset else "evaluation.csv", "CSV (*.csv)"
        )
        if path:
            try:
                export(
                    path,
                    self.model.rows if subset else self.rows,
                    self.targets,
                    self.host.source.hz,
                    int(self.step.currentText()),
                )
                self.feedback.setText("已导出筛选结果" if subset else "已导出全部窗口")
            except FileExistsError:
                self.feedback.setText("文件已存在，请选择新文件名")
            except OSError as exc:
                self.feedback.setText(str(exc)[:45])

    def reject(self):
        if self.job:
            self.cancel.set()
            self.note.setText("正在停止，请稍后关闭")
            return
        super().reject()
