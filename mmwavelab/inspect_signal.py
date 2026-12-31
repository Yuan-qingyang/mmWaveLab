"""Window diagnostics. Warnings describe samples and do not assert a clinical cause."""
from pathlib import Path
import numpy as np
from scipy import signal
from .methods import circle
from .evaluation import estimate
from .theme import W, A, B, BLUE, VIOLET, DIM, INK, Qt, layout, label, button, Combo, Color
from .events import Event, save_events, read_events


def diagnose(cube, params, fs):
    z = cube if cube.ndim == 1 else cube[:, params["channel"], params["bin"]]
    iq = np.iscomplexobj(z)
    phase = np.angle(z) if iq else z
    unwrapped = np.unwrap(phase)
    d = np.diff(unwrapped)
    mad = 1.4826 * np.median(abs(d - np.median(d)))
    outliers = np.flatnonzero(abs(d - np.median(d)) > max(0.12, 6 * mad)) + 1
    y = signal.detrend(unwrapped)
    f, p = signal.periodogram(y, fs, window="hann", nfft=max(2048, len(z)))
    br = estimate(y, fs, "br")
    hr = estimate(y, fs, "hr")
    power = p.max()
    peaks = [j * br / 60 for j in range(2, 6) if br and j * br / 60 < fs / 2]
    match = any(abs(h - hr / 60) < 0.5 * fs / len(y) for h in peaks) if hr else False
    levels = drift = locking = None
    if cube.ndim == 3:
        amp = abs(cube[:, params["channel"], :])
        levels = amp.mean(axis=0)
        drift = amp.argmax(axis=1)
        raw = cube[:, :, params["bin"]]
        unit = raw / np.maximum(abs(raw), 1e-12)
        locking = abs(unit.T.conj() @ unit) / len(raw)
    return dict(
        z=z,
        fit=circle(z) if iq else None,
        phase=phase,
        unwrapped=unwrapped,
        jumps=int(np.sum(abs(np.diff(phase)) > np.pi)),
        outliers=outliers,
        levels=levels,
        drift=drift,
        locking=locking,
        f=f,
        p=10 * np.log10(np.maximum(p / max(power, 1e-20), 1e-8)),
        harmonics=peaks,
        match=match,
        br=br,
        hr=hr,
    )


def plot(title):
    import pyqtgraph as pg
    from .theme import PANEL

    w = pg.PlotWidget(background=Color(PANEL))
    w.setTitle(title, color=Color(INK).name(), size="11pt")
    w.showGrid(x=True, y=True, alpha=0.16)
    for side in ("bottom", "left"):
        w.getAxis(side).setTextPen(Color(DIM))
    return w


class Inspector(W.QDialog):
    def __init__(self, host):
        import pyqtgraph as pg

        super().__init__(host)
        self.host = host
        src = host.source
        self.src = src
        self.setWindowTitle("信号诊断与事件标注")
        self.resize(1210, 830)
        outer = layout(self, margin=14, gap=9)
        t = host.scopes.stop
        cube = host.snapshot_cube[-len(host.scopes.data[0]) :]
        start = t - (len(cube) - 1) / src.hz
        end = t + 1 / src.hz
        times = start + np.arange(len(cube)) / src.hz
        info = diagnose(cube, host.pipe.nodes[1].params, src.hz)
        head = layout(horizontal=True)
        outer.addLayout(head)
        head.addWidget(label("信号诊断", 18, INK, True))
        head.addWidget(
            label(
                f"  {start:.2f} – {end:.2f} s    ·    {src.hz:g} Hz    ·    Bin {host.scopes.bin:02}",
                13,
                DIM,
            )
        )
        head.addStretch()
        head.addWidget(
            label("呼吸倍频接近心率候选" if info["match"] else "未发现倍频重合或缺少候选", 13, B if info["match"] else A)
        )
        grid = W.QGridLayout()
        outer.addLayout(grid, 3)
        panels = []
        for i, title in enumerate(
            [
                "相位 · 原始 / 解缠（rad）",
                "IQ 轨迹 · 最小二乘圆",
                "距离谱 · 平均幅度",
                "慢时间频谱 · 竖线为呼吸倍频（Hz）",
                "最强距离单元轨迹（s）",
                "通道相位锁定值 · 0–1",
            ]
        ):
            w = plot(title)
            grid.addWidget(w, i // 3, i % 3)
            panels.append(w)
        phase, iq, levels, spec, drift, plv = panels
        phase.plot(times, info["phase"], pen=pg.mkPen(Color(BLUE), width=1))
        phase.plot(times, info["unwrapped"], pen=pg.mkPen(Color(A), width=1.7))
        idx = info["outliers"]
        phase.plot(
            times[idx], info["unwrapped"][idx], pen=None, symbol="o", symbolBrush=Color(B), symbolSize=7
        )
        z = info["z"]
        residual = "无圆拟合"
        if np.iscomplexobj(z):
            iq.setAspectLocked()
            iq.plot(z.real, z.imag, pen=Color(A), symbol="o", symbolSize=3, symbolBrush=Color(A))
            if info["fit"]:
                c, r, err = info["fit"]
                arc = c + r * np.exp(1j * np.linspace(0, 2 * np.pi, 300))
                iq.plot(arc.real, arc.imag, pen=Color(B))
                residual = f"圆心 {c.real:.3g} {c.imag:+.3g}i    ·    半径 {r:.3g}    ·    相对残差 {err:.2%}"
        else:
            iq.setTitle("相位输入无 IQ 轨迹")
        if info["levels"] is not None:
            levels.addItem(
                pg.BarGraphItem(x=np.arange(20), height=info["levels"], width=0.72, brush=Color(BLUE))
            )
            drift.plot(times, info["drift"], pen=pg.mkPen(Color(VIOLET), width=1.7))
            image = pg.ImageItem(info["locking"])
            image.setLookupTable(pg.ColorMap([0, 1], [(230, 241, 255), (0, 117, 107)]).getLookupTable())
            image.setLevels([0, 1])
            plv.addItem(image)
            plv.setAspectLocked()
        else:
            for w in (levels, drift, plv):
                w.setTitle("需要多通道距离谱")
        spec.plot(info["f"], info["p"], pen=pg.mkPen(Color(A), width=1.7))
        spec.setXRange(0, min(3, src.hz / 2))
        for v in info["harmonics"]:
            spec.addLine(x=v, pen=Color(B))
        outer.addWidget(
            label(
                f"{residual}    ·    相位跨 π {info['jumps']} 次    ·    差分异常 {len(idx)} 点（橙色）    ·    仅作复核提示",
                12,
                DIM,
            )
        )
        bar = layout(horizontal=True)
        outer.addLayout(bar)
        bar.addWidget(label("事件标注", 15, INK, True))
        self.tag = Combo(["静息", "屏息", "深呼吸", "体动", "姿态变化", "参考异常"])
        self.tag.setEditable(True)
        self.tag.setFixedWidth(126)
        bar.addWidget(self.tag)
        self.bounds = []
        for v in (max(0, start), end):
            spin = W.QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(0, src.count / src.hz)
            spin.setValue(v)
            self.bounds.append(spin)
            bar.addWidget(spin)
        self.region = pg.LinearRegionItem(
            (max(0, start), end), bounds=(0, src.count / src.hz), brush=(40, 135, 211, 35)
        )
        phase.addItem(self.region, ignoreBounds=True)
        self.region.sigRegionChangeFinished.connect(self.drag)
        for spin in self.bounds:
            spin.editingFinished.connect(self.sync)
        self.memo = W.QLineEdit()
        self.memo.setPlaceholderText("备注")
        bar.addWidget(self.memo, 1)
        self.exclude = W.QCheckBox("排除评估")
        bar.addWidget(self.exclude)
        bar.addWidget(button("plus", "添加事件", " 添加", self.add, "solid", A))
        bar.addWidget(button("trash", "移除选中标注", slot=self.remove, color=B))
        self.table = W.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["起点 / s", "终点 / s", "事件", "排除", "备注"])
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.cellDoubleClicked.connect(self.seek)
        outer.addWidget(self.table, 1)
        foot = layout(horizontal=True)
        outer.addLayout(foot)
        self.note = label("拖动相位图选区或填写秒数。标注仅保留在当前记录，请在切换前保存。双击行定位。", 12, DIM)
        self.note.setWordWrap(True)
        foot.addWidget(self.note, 1)
        foot.addWidget(button("folder", "读取并替换当前标注", " 读取", self.load))
        foot.addWidget(button("save", "写入新的 JSON", " 保存标注", self.save, "solid", A))
        foot.addWidget(button("", "关闭", "完成", self.accept, "primary"))
        self.update_events()

    def drag(self):
        for spin, value in zip(self.bounds, self.region.getRegion()):
            spin.setValue(value)

    def sync(self):
        a, b = [s.value() for s in self.bounds]
        if a < b:
            self.region.setRegion([a, b])

    def update_events(self):
        self.table.setRowCount(len(self.src.events))
        for i, e in enumerate(self.src.events):
            for j, val in enumerate(
                [f"{e.start:.4f}", f"{e.stop:.4f}", e.label, "是" if e.exclude else "否", e.note]
            ):
                self.table.setItem(i, j, W.QTableWidgetItem(val))
        self.host.scopes.update()

    def commit(self, events):
        self.src.events = sorted(events, key=lambda e: e.start)
        self.host.review_cache = None
        self.update_events()
        self.note.setText("标注已应用到本次记录。保存后可用于跨被试分析。")

    def add(self):
        try:
            a, b = [s.value() for s in self.bounds]
            end = self.src.count / self.src.hz
            event = Event(
                a,
                min(b, end),
                self.tag.currentText().strip(),
                self.exclude.isChecked(),
                self.memo.text(),
            ).check(end)
            self.commit([*self.src.events, event])
        except ValueError as exc:
            self.note.setText(str(exc))

    def seek(self, row, col):
        self.host.scrub(
            max(0, min(self.src.count - 1, round(self.src.events[row].stop * self.src.hz) - 1))
        )
        self.accept()

    def remove(self):
        i = self.table.currentRow()
        if i >= 0:
            self.commit([e for j, e in enumerate(self.src.events) if j != i])

    def save(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "保存含备注的标注", "events.json", "JSON (*.json)")
        if path:
            try:
                save_events(path, self.src, self.src.events)
                self.note.setText("已保存标注")
            except Exception as exc:
                self.note.setText(str(exc))

    def load(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "打开此记录的标注", "", "JSON (*.json)")
        if path:
            try:
                items = read_events(path, self.src)
                if (
                    self.src.events
                    and W.QMessageBox.question(self, "替换标注", "替换本次会话的标注？") != W.QMessageBox.Yes
                ):
                    return
                self.commit(items)
            except Exception as exc:
                self.note.setText(str(exc))
