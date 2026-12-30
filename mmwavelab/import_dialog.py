"""Inspect a local frame stream before committing a change of source."""
from pathlib import Path
from .theme import A, DIM, INK, W, Combo, button, label, layout, panel
from .imports import Capture, Profile, variables, ordered
import numpy as np


class ImportDialog(W.QDialog):
    def __init__(self, host, paths):
        super().__init__(host)
        self.paths = ordered(paths)
        self.backend = host.source.op.backend
        self.capture = None
        path = self.paths[0]
        self.binary = path.suffix.lower() == ".bin"
        self.setMinimumWidth(550)
        self.setWindowTitle("导入数据  /  mmWaveLab")
        box = layout(self, margin=20, gap=12)
        top = layout(horizontal=True)
        top.addWidget(label("采集配置", 18, INK, True))
        top.addStretch()
        top.addWidget(button("folder", "读取参数", " 读取配置", self.load, "solid"))
        top.addWidget(button("save", "只保存参数", " 保存配置", self.save, "solid"))
        box.addLayout(top)
        summary = label(
            f"{path.name[:32]}   ·   {len(paths)} 个文件   ·   {sum(p.stat().st_size for p in self.paths)/1048576:.2f} MiB",
            13,
            A,
        )
        summary.setToolTip("\n".join(p.name for p in self.paths))
        box.addWidget(summary)
        group = panel()
        box.addWidget(group)
        form = W.QFormLayout(group)
        form.setSpacing(12)
        self.hz = W.QDoubleSpinBox()
        self.hz.setDecimals(6)
        self.hz.setRange(5, 60)
        self.hz.setValue(20)
        self.hz.setSuffix(" Hz")
        form.addRow("慢时间采样率", self.hz)
        self.loops = W.QSpinBox()
        self.loops.setRange(1, 1024)
        self.loops.setValue(32)
        self.samples = W.QSpinBox()
        self.samples.setRange(20, 4096)
        self.samples.setValue(128)
        self.packing = Combo(["IQ", "QI", "IIQQ", "QQII"])
        names = variables(path)
        self.var = Combo(names)
        if self.binary:
            form.addRow("每帧循环次数", self.loops)
            form.addRow("每个 Chirp 的采样点", self.samples)
            form.addRow("16 位小端排列", self.packing)
            desc = "3 TX × 4 RX，按发射时隙、接收通道、采样点排列。IIQQ 表示 I₁ I₂ Q₁ Q₂。请核对配置，文件长度无法证明通道和 IQ 顺序正确。"
        else:
            if names:
                form.addRow("信号变量", self.var)
            desc = "实数向量按弧度读取，复数向量按 IQ 读取。复数距离谱维度为 N × 12 × 20。CSV 无表头，单列为相位，两列为 I、Q。"
        note = label(desc, 12, DIM)
        note.setWordWrap(True)
        box.addWidget(note)
        self.report = label("预览会检查首帧、末帧和不完整帧。", 13, INK)
        self.report.setWordWrap(True)
        self.report.setMinimumHeight(56)
        box.addWidget(self.report)
        self.allow = W.QCheckBox("忽略末尾残帧，只读取完整帧")
        self.allow.hide()
        box.addWidget(self.allow)
        bottom = layout(horizontal=True)
        bottom.addWidget(button("wave", "检查数据", " 检查数据", self.preview, "solid", A))
        bottom.addStretch()
        bottom.addWidget(button("", "取消", "取消", self.reject))
        bottom.addWidget(button("", "载入", "载入工作台", self.submit, "primary"))
        box.addLayout(bottom)
        for w in (self.loops, self.samples, self.hz):
            w.valueChanged.connect(self.clear)
        for w in (self.packing, self.var):
            w.currentIndexChanged.connect(self.clear)

    def clear(self):
        self.capture = None
        self.allow.setChecked(False)
        self.allow.hide()
        self.report.setText("参数已更改，载入前将重新检查。")

    def profile(self):
        return Profile(
            self.hz.value(),
            self.loops.value(),
            self.samples.value(),
            self.packing.currentText(),
            self.var.currentText(),
        )

    def preview(self):
        try:
            cap = Capture(self.paths, self.profile(), self.backend)
            for i in (0, cap.count - 1):
                if not np.isfinite(cap.reader(i)).all():
                    raise ValueError("首帧或末帧包含无效值")
            self.capture = cap
            self.allow.setVisible(bool(cap.tail))
            self.report.setText(
                f"{cap.kind}   ·   {cap.count:,} 帧   ·   {cap.count/cap.profile.hz:.3f} s\n"
                + (f"末尾有 {cap.tail:,} 字节不完整，请核对分片或明确选择忽略。" if cap.tail else "首尾检查通过")
            )
        except Exception as exc:
            self.capture = None
            self.report.setText(f"检查失败   {str(exc)[:180]}")

    def submit(self):
        if not self.capture:
            self.preview()
        if self.capture and (not self.capture.tail or self.allow.isChecked()):
            self.accept()

    def save(self):
        name, _ = W.QFileDialog.getSaveFileName(self, "保存采集参数", "capture.json", "JSON (*.json)")
        if name:
            try:
                if Path(name).suffix.lower() != ".json" or any(
                    Path(name).resolve() == p.resolve() for p in self.paths
                ):
                    raise ValueError("请保存为独立的 .json 配置文件")
                self.profile().save(name)
            except Exception as exc:
                self.report.setText(str(exc))

    def load(self):
        name, _ = W.QFileDialog.getOpenFileName(
            self, "选择采集配置", "", "采集配置 (*.json *.cfg)" if self.binary else "JSON (*.json)"
        )
        if name:
            try:
                cli = Path(name).suffix.lower() == ".cfg"
                p = (
                    Profile.from_cli(name, self.packing.currentText())
                    if cli
                    else Profile.load(Path(name))
                )
                self.hz.setValue(p.hz)
                self.loops.setValue(p.loops)
                self.samples.setValue(p.samples)
                self.packing.setCurrentText(p.packing)
                if self.var.count() and self.var.findText(p.variable) < 0:
                    raise ValueError("配置中的变量不存在，请重新选择")
                self.var.setCurrentText(p.variable)
                self.preview()
                if cli:
                    self.report.setText(self.report.text() + "\n已读取帧参数。I/Q 排列仍需手动确认，TX 编号按时隙顺序。")
            except Exception as exc:
                self.report.setText(str(exc))
