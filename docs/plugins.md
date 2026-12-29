# 编写插件 · API 1

运行 `python studio.py --plugin examples/gain.py`，再按 Ctrl+K 搜索“增益”。可重复传入 --plugin。文件必须声明 `API = 1`，并提供 `register(api)`。插件由当前用户在本机显式执行，拥有 Python 进程权限，没有沙箱。只运行已审阅的代码。打开 JSON 流程不会安装或执行插件文件。

## 算法

```python
API = 1

def register(api):
    api.algorithm("lab.gain", "增益", lambda x, fs, gain: x * gain,
                  {"gain": ("倍数", 1.0, 0.0, 5.0, 0.1)})
```

ID 使用小写字母、数字、点和下划线。不要复用其他插件的 ID。参数格式依次为标题、默认值、下限、上限、步长。整数默认值对应整数输入。算法接收只读实数向量副本、采样率和关键字参数。返回等长有限实数，单位保持为弧度。切换窗口、回放或调参时会重复调用，应避免依赖上一次计算的内部状态。

## 文件源

```python
import numpy as np
API = 1

def open_cube(path, frontend):
    z = np.load(path, mmap_mode="r", allow_pickle=False)
    if z.shape[1:] != (12, 20):
        raise ValueError("expected frames × 12 × 20")
    return len(z), lambda index: z[index]

def register(api):
    api.source(".npy", "复数距离谱", open_cube)
```

扩展名必须唯一。打开函数返回正整数帧数和按零基索引读帧的函数。frontend 是当前 FrontEnd 实例。每帧为有限复数矩阵，输入按 20 Hz 解读。文件源通过底栏文件夹打开。

## 导出

```python
import numpy as np
API = 1

def register(api):
    def save(path, t, a, b):
        np.savez(path, time_s=t, phase_a=a, phase_b=b)
    api.exporter(".npz", "NumPy", save)
```

通过顶部导出按钮选择格式。t 为文件开始后的秒数，a 和 b 对应当前两个观测窗口，长度一致。导出会生成数据文件，请保存在源码目录以外。
