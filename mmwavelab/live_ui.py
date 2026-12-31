"""Session-local passive monitoring. No board configuration commands."""
from pathlib import Path
from time import perf_counter

from .theme import A, C, DIM, INK, W, Combo, button, label, layout
from .charts import Scopes
from .imports import Profile
from .live import Stream
from .pipeline import Pipeline
from .evaluation import estimate


class Monitor(W.QDialog):
    show_refs = False

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.pipe = Pipeline(host.pipe.export())
        self.pins = host.pins.copy()
        self.profile = Profile(loops=1, packing="IIQQ")
        self.source = None
        self.job = None
        self.setWindowTitle("在线监测   /   mmWaveLab")
        self.resize(1060, 750)
        box = layout(self, margin=16, gap=10)
        head = layout(horizontal=True)
        box.addLayout(head)
        head.addWidget(label("在线监测", 18, INK, True))
        self.mode = Combo(["合成 ADC", "DCA1000 UDP · 实验"])
        self.mode.setFixedWidth(182)
        self.local = W.QLineEdit("192.168.33.30")
        self.peer = W.QLineEdit("192.168.33.180")
        self.port = W.QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(4098)
        head.addWidget(self.mode)
        for key, w in (("本机", self.local), ("端口", self.port), ("来源", self.peer)):
            head.addWidget(label(key, 12, DIM))
            head.addWidget(w)
        self.run = button("", "开始或停止接收", "开始监测", self.toggle, "primary")
        head.addWidget(self.run)
        row = layout(horizontal=True)
        box.addLayout(row)
        self.load = button("folder", "读取导入向导保存的采集参数", " 参数 JSON", self.configure, "solid")
        row.addWidget(self.load)
        self.description = label("", 12, DIM)
        row.addWidget(self.description)
        row.addStretch()
        self.record = W.QCheckBox("录制原始 BIN")
        row.addWidget(self.record)
        row.addWidget(label("距离 Bin", 12, DIM))
        self.bin = W.QSpinBox()
        self.bin.setRange(0, 19)
        self.bin.setValue(self.pipe.nodes[1].params["bin"])
        row.addWidget(self.bin)
        self.bin.valueChanged.connect(self.change_bin)
        self.scopes = Scopes(self)
        box.addWidget(self.scopes, 1)
        self.info = label("", 13, A, True)
        box.addWidget(self.info)
        self.status = label("", 12, DIM)
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        active = self.source is not None
        for w in (self.mode, self.load, self.record):
            w.setEnabled(not active)
        for w in (self.local, self.peer, self.port):
            w.setEnabled(not active and bool(self.mode.currentIndex()))
        p = self.profile
        self.description.setText(f"{p.hz:g} Hz   ·   {p.loops} 轮 × 12 × {p.samples}   ·   {p.packing}")
        self.run.setText("停止" if active else "开始监测")
        self.status.setText(
            "仅接收原始 UDP，不控制设备。先核对采集参数和网卡，接收端口需独占。"
            if self.mode.currentIndex()
            else "本地合成 ADC，不连接网络。A/B 沿用工作台节点，单击距离图可切换 Bin。"
        )

    def configure(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "读取采集参数", "", "JSON (*.json)")
        if path:
            try:
                self.profile = Profile.load(path)
                self.refresh()
            except Exception as exc:
                self.status.setText(str(exc))

    def change_bin(self, index):
        if self.bin.value() != index:
            self.bin.setValue(index)
        self.pipe.nodes[1].params["bin"] = index

    def select(self, index):
        self.status.setText(self.pipe.nodes[index].title)

    def toggle(self):
        if self.source:
            self.source.stop.set()
            self.run.setEnabled(False)
            return
        try:
            self.pipe.check_rate(self.profile.hz)
            record = None
            if self.record.isChecked():
                path, _ = W.QFileDialog.getSaveFileName(self, "指定新的录制目录，已有目录不会被覆盖", "recording")
                if not path:
                    return
                record = Path(path)
            endpoint = (
                (self.local.text().strip(), self.port.value(), self.peer.text().strip())
                if self.mode.currentIndex()
                else None
            )
            self.source = Stream(self.profile, endpoint, record)
            self.source.thread.start()
            self.scopes.data = None
            self.scopes.hover = None
            self.scopes.update()
            self.info.setText("等待完整帧…")
            self.refresh()
            self.timer.start(33)
        except Exception as exc:
            self.source = None
            self.status.setText(str(exc))

    def tick(self):
        s = self.source
        stats = s.stats
        stalled = s.last is not None and perf_counter() - s.last > 1
        state = "断流 · 保留末帧" if stalled else "接收中" if s.last else "等待数据"
        self.status.setText(
            f"{state}    ·    完整帧 {stats.frames}    ·    缺帧 {stats.missing}    ·    迟到 {stats.late}    ·    重复 {stats.duplicate}    ·    异常 {stats.bad}    ·    队列丢帧 {stats.overflow}    ·    UDP {stats.packets}"
        )
        if self.job and self.job.done():
            job, self.job = self.job, None
            try:
                result, bin_id, values = job.result()
                if bin_id == self.bin.value():
                    self.scopes.feed(*result)
                    self.info.setText(
                        f"第 {result[2]+1} 帧    ·    处理延迟 {result[-1]:.1f} ms    ·    {values}"
                    )
            except Exception as exc:
                s.error = str(exc)
                s.stop.set()
        if not self.job and not s.thread.is_alive():
            self.timer.stop()
            self.source = None
            self.run.setEnabled(True)
            msg = self.status.text().split("·    完整帧")[-1]
            self.refresh()
            self.status.setText((s.error or "已停止") + "    ·    完整帧" + msg)
        elif not self.job and s.queue and not s.stop.is_set():
            self.job = self.host.pool.submit(analyze, s, Pipeline(self.pipe.export()), tuple(self.pins))

    def reject(self):
        if self.source:
            self.source.stop.set()
            self.source.thread.join()
            if self.job:
                from concurrent.futures import wait

                wait([self.job])
            self.timer.stop()
        super().reject()


def analyze(stream, pipe, pins):
    result = stream.compute(pipe)
    values = []
    for letter, key in zip("AB", pins):
        v = result[0][key]
        if len(v) < round(10 * stream.hz):
            continue
        node = pipe.nodes[key]
        if node.kind != "band" or not node.enabled:
            continue
        if node.params["hi"] <= 0.65:
            kind = "br"
        elif node.params["lo"] >= 0.65:
            kind = "hr"
        else:
            continue
        rate = estimate(v, stream.hz, kind)
        if rate is not None:
            title = "呼吸" if kind == "br" else "心率"
            values.append(f"{letter} {title} {rate:.1f} 次/min")
    return result, pipe.nodes[1].params["bin"], "    ·    ".join(values) or "连续 10 秒后显示带通节点的谱峰估计"
