# 导入与复现实验

**Ctrl+I** 打开采集文件。填写慢时间采样率（每秒产生的相位样本数，5–60 Hz）。它通常对应帧率，与 ADC 快时间采样频率不同。选好变量或采集参数后，点击「检查数据」，确认总时长和帧数再载入。

## 先用合成数据试一次

```python
import numpy as np
from scipy.io import savemat

t = np.arange(750) / 25
phase = 1.5 * np.sin(2*np.pi*0.3*t) + 0.16 * np.cos(2*np.pi*1.2*t)
savemat("example.mat", {"phase": phase, "iq": np.exp(1j*phase)})
```

选择 example.mat，采样率填 25，变量选择 phase。预览应显示 750 帧、30 秒。右下角显示输入相位。鼠标在频谱图上向上滚动可放大靠近零频的区域，向下滚动恢复。缩放不改变归一化口径，若全谱主峰移出视窗，标记会隐藏。切换到 iq 后可观察相位提取的结果。

| 文件 | 约定 |
| --- | --- |
| CSV | 无标题行，一列是弧度，两列是 I、Q。带时间列的表请先转换。工作台导出的三列对照表不属于此格式 |
| NPY、NPZ | 实数相位向量、复数 IQ 向量或复数 (N,12,20) 距离谱。拒绝 pickle 对象 |
| MAT | 传统 MAT 的顶层数值变量，或 v7.3 HDF5 数值数据集。v7.3 按 MATLAB 维序反转轴，复数支持 real、imag 字段 |
| H5、HDF5 | 以 HDF5 中的轴顺序为准，支持分组内的数值数据集 |

向量支持一维或行、列向量。已经解缠的相位可以旁路「相位解缠」。CSV、传统 MAT、NPZ、HDF5 会将选中的数组读入内存，HDF5 单变量上限 512 MiB。仅使用来自可信来源的文件。检查数据只测试首尾，中途遇到无效样本会暂停。

## DCA1000 文件

仅处理已去包头、已重排的小端 int16 复数流。每帧按「循环、三个 TDM 发射时隙、四个 RX、快时间采样、I/Q」排列。程序以时隙顺序显示 TX 编号，不能据此推断物理天线编号。保留前 20 个距离单元。采集卡原始 UDP 包、BPM、实数 ADC、混合 profile 和高级帧暂不支持。

- IQ、QI 表示逐点交织。IIQQ 表示 I₁ I₂ Q₁ Q₂，QQII 顺序相反。双点排列要求偶数个采样点。
- 多选同一目录、同一前缀的分片，例如 adc_data_0.bin 到 adc_data_12.bin。程序按数字排序，缺号、重复、空文件会中止。支持帧跨分片，甚至单个 int16 跨分片。单选时假定文件从帧边界开始。仅勾选忽略残帧才会丢弃末尾不足一帧的字节。
- 「读取配置」可提取常见 TI SDK 文本 .cfg 中的 profileCfg 采样点数、frameCfg 循环次数与周期。仅支持单 profile、16 位复数、三发四收、每轮三个独立发射时隙。文件不执行。**I/Q 排列需手动核对**。如果只有 mmWave Studio 的配置，请按实际采集设置手动填写，再保存应用自己的 JSON。
- 字节数整除只是必要条件。请用已知目标比对通道、相位方向、距离峰和时长。当前测试使用合成数据，尚未在 1843 或 6843 实机上验收。

格式参考 [TI ADC 数据布局说明](https://www.ti.com/lit/an/swra581b/swra581b.pdf) 与 [TI mmWave SDK 用户指南](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/1023/8512.mmwave_5F00_sdk_5F00_user_5F00_guide-_2800_1_2900_.pdf)。

## 两种配置

采集向导的「保存配置」写入采样率、循环次数、点数、排列和变量名。它与 Ctrl+S 保存的算法流程独立。配置不包含原始文件路径和信号，但变量名与节点命名仍可能含有私人信息。请在仓库外保存。

```sh
python studio.py --profile capture.json adc_data_0.bin adc_data_1.bin
python studio.py --profile phase.json example.mat
```

命令行仅接受完整帧。未指定配置的单文件输入沿用 v0.2 的默认 BIN 布局或已注册的数据源插件。导入后如果滤波截止频率超过或等于新采样率的一半，工作台保留原数据，提示先调整流程。
