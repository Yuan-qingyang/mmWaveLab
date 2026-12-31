"""Two reference slots with reversible, non-destructive clock alignment."""
from copy import copy
from pathlib import Path


from .theme import A, B, BLUE, VIOLET, INK, DIM, W, Qt, Combo, layout, label, button, panel
from .reference import TYPES, read_table, table_names, bioharness, demonstration


def spin(lo, hi, value, digits=3, step=0.01):
    box = W.QDoubleSpinBox()
    box.setDecimals(digits)
    box.setRange(lo, hi)
    box.setSingleStep(step)
    box.setValue(value)
    box.setKeyboardTracking(False)
    return box


class ColumnDialog(W.QDialog):
    def __init__(self, host, path):
        super().__init__(host)
        self.path = path
        self.track = None
        names = table_names(path)
        if not names:
            raise ValueError("未发现数值通道")
        self.setWindowTitle("参考信号 · 列映射")
        self.setMinimumWidth(450)
        box = layout(self, margin=18, gap=12)
        box.addWidget(label(path.name[:46], 15, INK, True))
        form = W.QFormLayout()
        box.addLayout(form)
        self.kind = Combo([v[0] for v in TYPES.values()])
        self.unit = W.QLineEdit("counts")
        self.values = Combo(names)
        self.clock = Combo(["按固定采样率"] + names)
        self.mode = Combo(["秒", "毫秒", "微秒", "ISO 8601"])
        self.hz = spin(0.001, 100000, 100, 3, 1)
        for title, ctrl in [
            ("信号类型", self.kind),
            ("信号列", self.values),
            ("数值单位", self.unit),
            ("时间列", self.clock),
            ("时间格式", self.mode),
            ("采样率 · Hz", self.hz),
        ]:
            form.addRow(title, ctrl)
        self.kind.currentIndexChanged.connect(lambda i: self.unit.setText(list(TYPES.values())[i][1]))
        self.clock.currentIndexChanged.connect(self.clock_changed)
        self.clock_changed(0)
        for k, name in enumerate(names):
            if name.lower() in ("time", "timestamp", "time_s", "time_ms", "ms"):
                self.clock.setCurrentIndex(k + 1)
                if name.lower().endswith("ms"):
                    self.mode.setCurrentIndex(1)
                break
        for k, name in enumerate(names):
            if name.lower() in TYPES:
                self.kind.setCurrentIndex(list(TYPES).index(name.lower()))
                self.values.setCurrentIndex(k)
                break
        self.note = label("时间列以首行归零。单位仅作标注，请先确认量纲。", 12, DIM)
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        box.addWidget(button("", "读取", "读取通道", self.submit, "primary"))

    def clock_changed(self, index):
        self.mode.setEnabled(bool(index))
        self.hz.setEnabled(not index)

    def submit(self):
        try:
            self.track = read_table(
                self.path,
                list(TYPES)[self.kind.currentIndex()],
                self.values.currentText(),
                self.clock.currentText() if self.clock.currentIndex() else None,
                self.mode.currentText(),
                self.hz.value(),
                self.unit.text().strip()[:12],
            )
            self.accept()
        except Exception as exc:
            self.note.setText(str(exc)[:150])


class Alignment(W.QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setWindowTitle("参考信号   /   时间同步")
        self.setMinimumWidth(630)
        self.original = host.refs
        self.original_view = host.show_refs
        self.draft = [copy(tr) for tr in host.refs]
        box = layout(self, margin=18, gap=12)
        head = layout(horizontal=True)
        box.addLayout(head)
        head.addWidget(label("参考信号与时间同步", 18, INK, True))
        head.addStretch()
        if not host.source.paths:
            head.addWidget(button("pulse", "载入两路模拟参考", " 模拟参考", self.demo, "solid", A))
        head.addWidget(
            button("folder", "读取配对的 General 与 BR_RR", " BioHarness", self.belt, "solid", BLUE)
        )
        box.addWidget(label("雷达时间 = 偏移秒数 + 参考相对秒数 × (1 + 漂移 ppm / 1 000 000)", 12, DIM))
        self.rows = []
        for j, c in enumerate([BLUE, VIOLET]):
            frame = panel()
            box.addWidget(frame)
            col = layout(frame, margin=14)
            row = layout(horizontal=True)
            col.addLayout(row)
            title = label("", 14, c, True)
            row.addWidget(title, 1)
            row.addWidget(button("folder", "选择表格或数组", " 选择通道", lambda j=j: self.choose(j), "solid"))
            row.addWidget(button("trash", "移除此通道", slot=lambda j=j: self.replace(j, None), color=B))
            detail = label("", 12, DIM)
            col.addWidget(detail)
            opts = layout(horizontal=True)
            col.addLayout(opts)
            offset = spin(-1e7, 1e7, 0, 4)
            offset.setMinimumWidth(130)
            drift = spin(-50000, 50000, 0, 2, 1)
            for text, ctrl in [("偏移 · s", offset), ("漂移 · ppm", drift)]:
                opts.addWidget(label(text, 12, DIM))
                opts.addWidget(ctrl, 1)
                ctrl.valueChanged.connect(lambda v, j=j: self.adjust(j))
            reset = button("undo", "偏移与漂移归零", slot=lambda j=j: self.zero(j))
            opts.addWidget(reset)
            span = label("", 12, A)
            col.addWidget(span)
            self.rows.append((title, detail, offset, drift, span))
        self.note = label("调节时主图同步预览。正偏移向右移动，负偏移向左移动。取消可恢复。", 12, DIM)
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        bottom = layout(horizontal=True)
        box.addLayout(bottom)
        bottom.addWidget(button("", "主图恢复频谱和距离视图", "隐藏参考", self.hide_tracks, "solid"))
        bottom.addStretch()
        bottom.addWidget(button("", "放弃更改", "取消", self.reject))
        bottom.addWidget(button("", "应用", "应用到工作台", self.apply, "primary"))
        self.finished.connect(self.finish)
        self.refresh()

    def refresh(self):
        for j, (title, detail, offset, drift, span) in enumerate(self.rows):
            tr = self.draft[j]
            title.setText(f"R{j+1}    " + (tr.title if tr else "未设置"))
            detail.setText(
                f"{tr.valid.sum():,} / {len(tr.time):,} 个有效点    ·    {tr.unit}    ·    起点 {tr.origin or '0 s'}"
                if tr
                else "支持带表头的 CSV / TSV、MAT、NumPy 与 HDF5 数值向量"
            )
            span.setText("")
            for ctrl, value in [(offset, tr.offset if tr else 0), (drift, tr.ppm if tr else 0)]:
                ctrl.blockSignals(True)
                ctrl.setEnabled(bool(tr))
                ctrl.setValue(value)
                ctrl.blockSignals(False)
            self.adjust(j)
        self.host.set_refs(self.draft, True)

    def adjust(self, j):
        tr = self.draft[j]
        if not tr:
            return
        _, _, offset, drift, span = self.rows[j]
        tr.offset, tr.ppm = offset.value(), drift.value()
        end = (self.host.source.count - 1) * self.host.source.period
        start = max(0, tr.radar_time(tr.time[0]))
        stop = min(end, tr.radar_time(tr.time[-1]))
        span.setText(f"与雷达记录重叠   {start:.3f} – {stop:.3f} s" if stop >= start else "当前偏移下没有时间重叠")
        self.host.scopes.update()

    def zero(self, j):
        for ctrl in self.rows[j][2:4]:
            ctrl.setValue(0)

    def replace(self, j, track):
        self.draft[j] = track
        self.refresh()

    def demo(self):
        self.draft = demonstration()
        self.refresh()

    def choose(self, j):
        name, _ = W.QFileDialog.getOpenFileName(
            self, "选择本地参考通道", "", "参考数据 (*.csv *.tsv *.npy *.npz *.mat *.h5 *.hdf5)"
        )
        if not name:
            return
        try:
            dialog = ColumnDialog(self, Path(name))
            try:
                if dialog.exec():
                    self.replace(j, dialog.track)
            finally:
                dialog.deleteLater()
        except Exception as exc:
            self.note.setText(str(exc)[:150])

    def belt(self):
        name, _ = W.QFileDialog.getOpenFileName(
            self, "选择同一会话中的任一文件", "", "BioHarness (*_General.csv *_BR_RR.csv)"
        )
        if not name:
            return
        try:
            tracks = bioharness(name)
            if not tracks:
                raise ValueError("无有效参考通道")
            dialog = W.QDialog(self)
            dialog.setWindowTitle("胸带 · 选择两路观测")
            box = layout(dialog, margin=18)
            choices = []
            for j in range(2):
                sel = Combo(
                    ["未设置"] + [tr.title for tr in tracks.values()],
                    min(j + 1, len(tracks)) if j < len(tracks) else 0,
                )
                sel.setMinimumWidth(260)
                box.addWidget(label(f"参考 R{j+1}"))
                box.addWidget(sel)
                choices.append(sel)
            box.addWidget(button("", "载入", "载入", dialog.accept, "primary"))
            if dialog.exec():
                self.draft = [copy([None, *tracks.values()][s.currentIndex()]) for s in choices]
                self.refresh()
        except Exception as exc:
            self.note.setText(str(exc)[:150])

    def hide_tracks(self):
        self.host.set_refs(self.draft, False)
        self.accept()

    def apply(self):
        self.host.set_refs(self.draft, True)
        self.accept()

    def finish(self, result):
        if not result:
            self.host.set_refs(self.original, self.original_view)
