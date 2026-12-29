# mmWaveLab

一个用 Python、Qt 和可选 C++ 后端构建的毫米波雷达信号分析工作台。拖动算法节点，观察中间信号，把两条处理流程放在同一条时间轴上比较。

**v0.1.0 · 桌面预览版**　[架构设计](docs/architecture.md) · [插件开发](docs/plugins.md) · [示例插件](examples/gain.py) · [MIT](LICENSE)

![使用合成信号运行的工作台](docs/demo.png)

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
| 单帧形状 | 32 轮 × 12 通道 × 128 采样 × 2，每帧 196608 字节 |
| 前端 | Hann 窗、距离 FFT、相干平均，保留前 20 个距离单元 |
| 算法 | 解缠、去趋势、差分、均值、中值、Hampel、Butterworth 带通及高低通等 |
| 多路观测 | 双路时域、归一化频谱、距离时间图、5–30 秒可选窗口 |

使用 `python studio.py capture.bin` 或底部文件夹打开兼容文件。上述布局是演示约定，原始板卡文件可能需要先进行通道和 I/Q 重排。当前支持按采样时钟回放文件，尚未实现在线硬件采集。频谱峰值没有经过生命体征判定，不能作为医学测量结果。

## 测试与贡献

```sh
python build_native.py
python -m unittest -v
```

第一条可选，需要 g++，按本机 CPU 编译。未编译时使用 NumPy，原生库专项测试会跳过。无桌面的测试环境设置 QT_QPA_PLATFORM=offscreen。已在 Windows 和 Python 3.11 上测试。

欢迎提交算法、数据源适配器和可重复的合成测试。提交前请检查暂存文件，避免分享真实采集记录、设备标识、私人路径或含有实验数据的截图。导出文件和私人插件请放在仓库外。MIT 许可适用于本仓库代码，第三方依赖沿用各自许可。
