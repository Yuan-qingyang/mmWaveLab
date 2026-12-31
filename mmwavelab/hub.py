"""Local workflow presets and explicitly trusted session plugins."""
import json
from pathlib import Path
from uuid import uuid4

from . import plugins
from .theme import A, B, C, DIM, INK, Qt, W, button, label, layout, panel


class Presets:
    def __init__(self, folder=None):
        self.folder = (
            Path(folder)
            if folder
            else Path(C.QStandardPaths.writableLocation(C.QStandardPaths.GenericDataLocation))
            / "mmWaveLab"
            / "presets"
        )

    def save(self, name, state):
        name = name.strip()
        if not 1 <= len(name) <= 50:
            raise ValueError("请输入 1 到 50 个字符的名称")
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / (uuid4().hex + ".json")
        with path.open("x", encoding="utf8") as file:
            json.dump(dict(name=name, state=state), file, ensure_ascii=False, indent=2)
        return path

    def entries(self):
        for path in sorted(self.folder.glob("*.json"), key=lambda f: f.stat().st_mtime_ns, reverse=True):
            try:
                obj = json.loads(path.read_text(encoding="utf8"))
                yield path, str(obj["name"]), obj["state"]
            except (OSError, ValueError, KeyError, TypeError):
                yield path, "无法读取的模板", None


class Hub(W.QDialog):
    def __init__(self, host, tab=0, store=None):
        super().__init__(host)
        self.host = host
        self.store = store or Presets()
        self.setWindowTitle("mmWaveLab   /   效率中心")
        self.resize(650, 478)
        self.setMinimumSize(540, 390)
        box = layout(self, margin=20, gap=12)
        h = layout(horizontal=True)
        self.tabs = []
        for j, (g, title) in enumerate([("list", "流程模板"), ("grid", "插件中心")]):
            b = button(g, title, "  " + title, lambda j=j: self.switch(j), "flat", A)
            b.setCheckable(True)
            h.addWidget(b)
            self.tabs.append(b)
        h.addStretch()
        self.action = button("plus", "添加", slot=self.add, title=" 添加", style="solid", color=A)
        h.addWidget(self.action)
        box.addLayout(h)
        self.hint = label("", 12, DIM)
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        box.addWidget(self.scroll, 1)
        self.note = label("", 12, DIM)
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        self.switch(tab)

    def row(self, title, description, buttons):
        item = panel()
        row = layout(item, True, (14, 11, 14, 11))
        info = layout(gap=4)
        info.addWidget(label(title[:33], 14, INK, True))
        desc = label(description, 12, DIM)
        desc.setWordWrap(True)
        info.addWidget(desc)
        row.addLayout(info, 1)
        for b in buttons:
            row.addWidget(b)
        self.rows.addWidget(item)

    def switch(self, index):
        self.tab = index
        for j, b in enumerate(self.tabs):
            b.setChecked(j == index)
        body = W.QWidget()
        self.rows = layout(body)
        self.scroll.setWidget(body)
        body.setAutoFillBackground(False)
        if index == 0:
            self.action.setText(" 保存当前流程")
            self.hint.setText("一键套用流程，保留当前数据和回放位置。Ctrl+Z 可恢复上一次配置。")
            self.note.setText("本地模板不包含信号和文件路径，不会自动加载插件。")
            path = Path(__file__).resolve().parents[1] / "examples" / "phase_difference.json"
            if not path.exists():
                path = Path(__file__).with_name("phase_difference.json")
            if path.exists():
                self.row(
                    "相位差分对照",
                    "内置   ·   同一带通参数，B 路增加差分",
                    [
                        button(
                            "branch",
                            "应用",
                            " 应用",
                            lambda p=path: self.apply(json.loads(p.read_text(encoding="utf8"))),
                            "solid",
                            A,
                        )
                    ],
                )
            for path, name, state in self.store.entries():
                use = button("branch", "应用", " 应用", lambda s=state: self.apply(s), "solid", A)
                use.setEnabled(state is not None)
                self.row(
                    name,
                    "本地   ·   " + path.stem[:8],
                    [use, button("trash", "删除本地模板", slot=lambda p=path: self.remove(p), color=B)],
                )
        else:
            self.action.setText(" 加载本地插件")
            self.hint.setText("插件仅在本次启动中有效。停用会撤销功能注册，不能撤销插件已执行的代码。")
            self.note.setText("正在使用的节点和文件源受保护。停用后，依赖该插件的历史操作需要先重新启用。")
            self.row("内置组件", "算法与估计器   ·   模拟源、ADC、CSV、MAT", [label("内置", 12, A)])
            for ext in plugins.LOADED.values():
                b = button(
                    "power",
                    "切换状态",
                    " 停用" if ext.enabled else " 启用",
                    lambda e=ext: self.toggle(e),
                    "solid",
                    B if ext.enabled else A,
                )
                b.setToolTip(str(ext.path))
                self.row(
                    ext.path.name,
                    ext.detail(),
                    [label("已启用" if ext.enabled else "已停用", 12, A if ext.enabled else DIM), b],
                )
        self.rows.addStretch()

    def add(self):
        try:
            if self.tab == 0:
                title, ok = W.QInputDialog.getText(self, "保存模板", "名称")
                if not ok:
                    return
                self.store.save(title, self.host.snapshot())
            else:
                path, _ = W.QFileDialog.getOpenFileName(self, "加载可信插件", "", "Python (*.py)")
                if not path:
                    return
                if (
                    W.QMessageBox.question(
                        self,
                        "运行本地代码",
                        f"插件将以当前账户权限执行，可以读写文件和访问网络。仅加载已审阅的代码。\n\n{path}\n\n确认执行？",
                        W.QMessageBox.Yes | W.QMessageBox.No,
                        W.QMessageBox.No,
                    )
                    != W.QMessageBox.Yes
                ):
                    return
                plugins.load(path)
            self.switch(self.tab)
        except (Exception, SystemExit) as exc:
            self.note.setText(f"加载或保存失败 · {str(exc)[:130]}")

    def apply(self, state):
        try:
            before = self.host.snapshot()
            self.host.restore(state)
            self.host.remember(before)
            self.accept()
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
            self.note.setText(f"无法应用 · {exc}")

    def remove(self, path):
        if (
            W.QMessageBox.question(
                self, "删除模板", "确认删除此本地模板？", W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No
            )
            == W.QMessageBox.Yes
        ):
            try:
                path.unlink()
                self.switch(0)
            except OSError as exc:
                self.note.setText(str(exc))

    def toggle(self, ext):
        try:
            path = self.host.source.path
            ext.toggle(
                {n.kind for n in self.host.pipe.nodes.values()}, path.suffix.lower() if path else ""
            )
            self.switch(1)
        except ValueError as exc:
            self.note.setText(str(exc))
