"""Version 1 workflow reader, including the original local template envelope."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from .pipeline import Pipeline


def load_workflow(path):
    obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError("无效的流程")
    if "state" in obj:
        obj = obj["state"]
    if not isinstance(obj, dict) or obj.get("version") != 1:
        raise ValueError("不支持的流程版本")
    obj.setdefault("positions", {})
    obj.setdefault("window", 1)
    obj.setdefault("selected", 1)
    return obj


def parse(state, hz):
    if state["version"] != 1:
        raise ValueError("无法读取该版本的流程")
    pipe = Pipeline(state["nodes"])
    pipe.check_rate(hz)
    pins = state["pins"]
    if (
        len(pins) != 2
        or any(type(i) is not int or i not in pipe.nodes for i in [*pins, state["selected"]])
        or type(state["window"]) is not int
        or state["window"] not in range(4)
    ):
        raise ValueError("无效的观测设置")
    return pipe, list(pins)


def save_workflow(path, state):
    path = Path(path)
    text = json.dumps(state, ensure_ascii=False, indent=2, allow_nan=False)
    temp = NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8")
    try:
        with temp:
            temp.write(text)
        Path(temp.name).replace(path)
    finally:
        Path(temp.name).unlink(missing_ok=True)
