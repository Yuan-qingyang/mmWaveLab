"""Batch assessment for the current pair of observation nodes."""
from threading import Event
from dataclasses import replace
from .plugins import ESTIMATORS
from .report import report

from .theme import A, B, C, DIM, INK, W, Qt, Combo, layout, label, button, panel
from .pipeline import Pipeline
from .evaluation import Target, evaluate, summary, export


def fmt(v):
    return "—" if v is None else f"{v:.3f}" if abs(v) >= 0.0005 else "0.000"


class Evaluation(W.QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setWindowTitle("滑窗评估  /  mmWaveLab")
        self.resize(930, 630)
        self.job = None
        self.cancel = Event()
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.rows = []
        box = layout(self, margin=20, gap=13)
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
        self.controls = [self.window, self.step, *self.selectors, *self.methods]
        for ctrl in self.controls:
            ctrl.currentIndexChanged.connect(self.clear)
        self.note = label("按窗口计算频谱主峰。参考仅接受速率列，波形请先在工作台对齐。", 12, DIM)
        box.addWidget(self.note)
        self.table = W.QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["窗口 / s", "节点", "目标", "估计", "参考", "误差", "谐波候选", "耗时 / ms"])
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.Fixed)
        self.table.setColumnWidth(0, 170)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.cellDoubleClicked.connect(self.jump)
        box.addWidget(self.table, 1)
        foot = layout(horizontal=True)
        box.addLayout(foot)
        foot.addWidget(label("单位 · 次/min     双击定位窗末     CSV 含参考值，请妥善保管", 12, DIM))
        foot.addStretch()
        self.save = button("save", "保存全部窗口", " 导出 CSV", self.write, "solid", A)
        self.report_btn = button("list", "导出含参考速率的 Markdown 报告", " 报告", self.write_report, "solid", A)
        foot.addWidget(self.report_btn)
        foot.addWidget(self.save)
        foot.addWidget(button("", "关闭", "关闭", self.reject))
        self.clear()

    def clear(self):
        self.rows = []
        self.table.setRowCount(0)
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
            self.rows = rows
            for j, labels in enumerate(self.metrics):
                part = rows[j::2]
                n, mae, rmse = summary(part)
                for widget, value in zip(
                    labels, [fmt(mae), fmt(rmse), f"{n/len(part):.0%}", f"{n}/{len(part)}"]
                ):
                    widget.setText(value)
            self.table.setRowCount(min(1000, len(rows)))
            for i, r in enumerate(rows[:1000]):
                for j, value in enumerate(
                    [
                        f"{r.start_s:.2f} – {r.end_s:.2f}",
                        r.pin,
                        "呼吸率" if r.kind == "br" else "心率",
                        fmt(r.estimate),
                        fmt(r.reference),
                        fmt(r.error),
                        f"{r.harmonic} × 呼吸" if r.harmonic else "—",
                        fmt(r.elapsed_ms),
                    ]
                ):
                    item = W.QTableWidgetItem(value)
                    item.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(i, j, item)
            self.note.setText(
                f"共 {len(rows)//2} 窗    ·    耗时为每窗两路合计    ·    谐波仅作提示，未扣除"
                + ("    ·    表格仅显示前 500 窗" if len(rows) > 1000 else "")
            )
            self.save.setEnabled(True)
            self.report_btn.setEnabled(True)
        except Exception as exc:
            self.note.setText(str(exc)[:95])

    def jump(self, i, column):
        self.host.window.setCurrentIndex(self.window.currentIndex() + 1)
        self.host.scrub(round(self.rows[i].end_s * self.host.source.hz) - 1)
        self.accept()

    def write_report(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "导出含参考值的报告", "evaluation.md", "Markdown (*.md)")
        if not path:
            return
        try:
            report(path, self.rows, self.targets, self.host.source.hz, int(self.step.currentText()))
            self.note.setText("报告已导出")
        except FileExistsError:
            self.note.setText("文件已存在，请使用新文件名")
        except OSError as exc:
            self.note.setText(str(exc)[:95])

    def write(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "导出含参考速率的评估结果", "evaluation.csv", "CSV (*.csv)")
        if path:
            try:
                export(path, self.rows, self.targets, self.host.source.hz, int(self.step.currentText()))
                self.note.setText("已导出全部窗口")
            except FileExistsError:
                self.note.setText("文件已存在，请选择新文件名")
            except OSError as exc:
                self.note.setText(str(exc)[:95])

    def reject(self):
        if self.job:
            self.cancel.set()
            self.note.setText("正在停止，请稍后关闭")
            return
        super().reject()
