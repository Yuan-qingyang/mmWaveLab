# mmWaveLab

一个用 Python、Qt 和可选 C++ 后端构建的毫米波雷达信号分析工作台。拖动算法节点，观察中间信号，把两条处理流程放在同一条时间轴上比较。

**v1.1.0 · 桌面分析版**　[架构设计](docs/architecture.md) · [插件开发](docs/plugins.md) · [示例插件](examples/gain.py) · [MIT](LICENSE)

![浅色工作台与合成雷达信号](docs/demo.png)

## 启动与在线监测

Windows 安装 Python 3.11 后，下载并解压[发布源码](https://github.com/Yuan-qingyang/mmWaveLab/releases/tag/v1.1.0)，双击 `start_windows.cmd`。首次启动在当前文件夹建立虚拟环境并联网安装依赖。也可以安装下载的 wheel 后运行 `mmwavelab --demo`。默认浅色，本地分析无需账号。

按 **Ctrl+L → 合成 ADC → 开始监测**。可观察两路算法输出、频谱、距离图和延迟。单击距离图选择 Bin。默认流程连续积累 10 秒后显示呼吸和心率谱峰估计。需要更改算法时关闭监测，编辑流程再打开。

![在线监测合成 ADC](docs/live.png)

**版本范围**　1.1 桌面分析覆盖文件回放、流程编排、参考对齐、评估与报告。DCA1000 被动 UDP 接收属于实验功能，已做本机回环与合成测试。IWR1843、IWR6843 与采集卡的连续实机验收仍未完成。仅供研究。

[采集配置和兼容表](docs/live.md) · [验证记录与升级说明](docs/roadmap.md) · [批量实验与报告](docs/evaluation.md)

## 1.1 定位问题窗口

- **查异常**　在 Ctrl+G 评估后按绝对误差降序查看最差时段，或筛选缺估计、缺参考、疑似呼吸谐波和超阈值窗口。表格可以浏览全部结果。导出筛选只写当前列表。
- **看原始波形**　点全程图或双击表格行，工作台定位到相同窗口。再按 Ctrl+G 返回，保留筛选与选中行。
- **对比两条算法**　目标与参考相同时，在双方共同有效的窗口上比较 MAE，结合偏差、绝对误差 P95 和覆盖率检查结果。
- **批量评分**　用 `--reference-dir` 匹配同名速率 CSV，结果目录的 `summary.csv` 汇总各记录。参见[批处理配置与统计说明](docs/evaluation.md)。

## 浅色主题与滑窗评估

首次启动默认浅色。点顶栏月亮或太阳切换主题，选择保存在本机。工作台、节点画布、监视器和弹窗同步切换。

运行 `python studio.py --demo`，按 **Ctrl+G → 开始评估**。默认以 20 秒窗、5 秒步长扫描完整记录。查看呼吸率和心率的 MAE、RMSE 与配对覆盖率，双击结果定位原始窗口。想对比两条心率算法，可以先选中「心跳带通」按 **Ctrl+D**，调整副本，再为两路选择同一参考。

![合成信号滑窗评估](docs/evaluation.png)

[评估原理、复现实验与限制](docs/evaluation.md) · [双参考轨道截图](docs/reference.png)

本版使用频谱主峰作基线，仅验证合成信号。评估 CSV 包含逐窗参考速率，请保存在仓库外。

## 参考信号

运行 `python studio.py --demo`，按 **Ctrl+R → 模拟参考 → 应用到工作台**。按空格播放或暂停，把光标移到第 7.5 至 8.2 秒的空白处，观察 PPG 缺失时其他三条曲线的读数。再次按 **Ctrl+R → 隐藏参考** 回到[频谱与距离图](docs/demo.png)。

支持配对 BioHarness 胸带文件，或从表格和数组选择 ECG、PPG、呼吸、逐搏间期和速率等通道。每路可独立调节偏移和时钟漂移。参考仅在本次会话使用，切换雷达记录时清空。[格式、时钟和缺失值规则](docs/reference.md)

## 数据接入

按 **Ctrl+I** 导入相位、复数 IQ、距离谱或多段 BIN。支持 MAT、HDF5、NPY、NPZ 和无表头 CSV。采集参数可保存为独立 JSON。慢时间采样率支持 5–60 Hz，滤波器、插件、频谱、回放时钟和 CSV 导出共用同一时间基准。频谱上滚轮缩放低频区。

[导入指南与合成样例](docs/import.md) · [1.0 验收路线图](docs/roadmap.md)

旧环境升级请重新运行 `python -m pip install -r requirements.txt` 安装 h5py 和 pandas。当前仅验证了合成数据，不代表 TI 板卡已通过实测。

## 快速对比与复用

选中「心跳带通」，按 **Ctrl+D**，把副本的低截止频率从 0.80 调到 1.10 Hz。A 保留原来的参数，B 显示改动。暂停时，调整 B 不会重复计算未受影响的 A。按 **Ctrl+P** 保存为本地模板，下次启动后从模板列表套用即可。

| 快捷键 | 用法 |
| --- | --- |
| Ctrl+L | 打开合成 ADC 或被动 UDP 监测与分段录制 |
| Ctrl+G | 评估当前 A/B 节点，导出逐窗结果 |
| Ctrl+R | 选择并对齐参考通道 |
| Ctrl+D | 复制当前节点及下游支路。优先对比支路内已观测的 B、A 节点，否则选择最后一个叶节点 |
| Ctrl+P | 应用内置实验，保存、套用或删除本地模板 |
| Ctrl+Shift+P | 加载、启用或停用本次会话的可信 Python 插件 |
| Ctrl+K | 按名称、英文关键词或插件 ID 过滤算法，回车插入首个匹配项 |
| Ctrl+E | 导出当前两路观测窗口 |

模板保存在系统用户数据目录的 mmWaveLab/presets 下，与 Git 仓库分开。模板包含节点名称、参数和画布布局，不包含原始数据或插件代码。应用模板时保留当前输入和播放位置。需要的插件须事先加载。

## 从一次对照实验开始

需要 Python 3.11，推荐在虚拟环境运行。默认生成模拟信号，无需雷达、账号或额外数据集。

```sh
git clone https://github.com/Yuan-qingyang/mmWaveLab.git
cd mmWaveLab
python -m venv .venv
```

Windows PowerShell 运行 `.venv\Scripts\Activate.ps1`，macOS / Linux 运行 `source .venv/bin/activate`。然后执行

```sh
python -m pip install -r requirements.txt
python studio.py
```

1. 用 Ctrl+O 打开 [phase_difference.json](examples/phase_difference.json)。A、B 使用相同的带通参数，B 在滤波前多了一步相位差分。
2. 按空格开始回放，切换差分节点右侧的开关。旁路后两路输出应相同。频谱分别归一化，比较幅度请看时域纵轴。
3. 按 Ctrl+K 搜索算法，可在当前节点之后插入，也可以并联新分支。列表拖动仅移动该节点，画布拖动端口可改接整条支路。
4. 把任意节点送到 A 或 B。将鼠标移到波形上读取同一时刻的数值，单击距离时间图切换距离单元。小窗口可拖动画布下方分隔条扩大观测区。
5. Ctrl+Z / Ctrl+Y 撤销和重做。Ctrl+S 保存 JSON 配置。顶部「导出」将当前观测窗口写成 CSV，包含时间和两路相位。

## 扩展算法、文件源和导出

```sh
python studio.py --plugin examples/gain.py
```

在算法库搜索「增益」。参数控件由插件声明自动生成。可以重复指定 --plugin，仅加载自己信任的文件。插件在进程内运行，有权读写本地文件。工作台本身不需要联网，不会从流程文件自动安装插件。详见[插件 API 与代码示例](docs/plugins.md)。

## 数据与计算

| 项目 | 当前版本 |
| --- | --- |
| 演示 | 确定性合成信号，20 Hz，75 秒 |
| 文件回放 | 只读、帧边界对齐的小端 int16，逐样本 I/Q 交错 |
| 默认单帧形状 | 32 轮 × 12 通道 × 128 采样 × 2，每帧 196608 字节 |
| 前端 | Hann 窗、距离 FFT、相干平均，保留前 20 个距离单元 |
| 算法 | 14 种处理算法，新增指数平滑、Savitzky–Golay 平滑和窄带陷波 |
| 多路观测 | 双路时域、归一化频谱、距离时间图、5–30 秒可选窗口 |

使用 `python studio.py capture.bin` 或底部文件夹打开兼容文件。上述布局是演示约定，原始板卡文件可能需要先进行通道和 I/Q 重排。当前支持按采样时钟回放文件，在线接收请单独打开 Ctrl+L。频谱峰值没有经过生命体征判定，不能作为医学测量结果。

## 测试与贡献

```sh
python build_native.py
python -m unittest -v
```

第一条可选，需要 g++，按本机 CPU 编译。未编译时使用 NumPy，原生库专项测试会跳过。无桌面的测试环境设置 QT_QPA_PLATFORM=offscreen。已在 Windows 和 Python 3.11 上测试。

欢迎提交算法、数据源适配器和可重复的合成测试。提交前请检查暂存文件，避免分享真实采集记录、设备标识、私人路径或含有实验数据的截图。导出文件和私人插件请放在仓库外。MIT 许可适用于本仓库代码，第三方依赖沿用各自许可。
