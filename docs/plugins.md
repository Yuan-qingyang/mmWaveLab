# 编写插件 · API 1

支持从插件中心（Ctrl+Shift+P）选择单个可信 Python 文件。确认执行后才会调用注册函数。一次注册的算法、来源、导出项作为一组启停。停用后保留内存中的函数，重新启用不会再次执行文件。修改插件源代码后，请重新启动应用并手动加载。当前流程或输入仍使用的插件不能停用。历史记录需要的插件若已停用，请先启用再撤销。

算法应为确定性函数。同一数据位置重复运行时，宿主可以复用已计算的节点输出。请把影响结果的选项声明为参数，避免依赖全局可变状态。

运行 `python studio.py --plugin examples/gain.py`，再按 Ctrl+K 搜索“增益”。可重复传入 --plugin。文件必须声明 `API = 1`，并提供 `register(api)`。插件由当前用户在本机显式执行，拥有 Python 进程权限，没有沙箱。只运行已审阅的代码。打开 JSON 流程不会安装或执行插件文件。

## 2.0 插件开发工具

在仓库根目录创建一个同时注册算法和看板曲线的样例。生成器拒绝覆盖已有文件。检查命令会执行目标代码，审阅后才能传入 --trusted。

```sh
python -m mmwavelab.sdk init my_plugin.py
python -m mmwavelab.sdk check my_plugin.py --trusted
python studio.py --demo --plugin my_plugin.py
```

安装 wheel 后也可使用 `mmwavelab-plugin`。在 Ctrl+J 的图表下拉框选择「插件 · A minus B」。用 `api.view(key, title, fn)` 注册，函数 `fn(nodes, fs, pins)` 接收按节点 ID 编号的只读副本、采样率和 A/B 编号，返回与输入等长的有限一维实数序列。显示时截取末尾可见段。看板回调在界面线程执行，请保持轻量。检查工具验证短窗和普通窗的算法与曲线输出，并对估计器检查两种目标。文件适配器只检查注册，真实格式需要单独测试。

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

## 速率估计器

`api.estimator("lab.rate", "速率估计", fn)` 注册滑窗评估器。函数 `fn(x, fs, kind)` 收到只读相位向量、帧率和目标字符串（br 或 hr），返回正且低于奈奎斯特频率对应速率的次/min，无法估计时返回 None。禁止使用保留 ID spectrum。

运行 `python studio.py --demo --plugin examples/autocorrelation.py`，Ctrl+G 分别选择估计器。对比两个估计器时将 A/B 指向同一节点并选相同目标。参考值由宿主在预测后匹配。示例见[自相关峰值](../examples/autocorrelation.py)。
