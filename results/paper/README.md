# 图 4–7 和表 IV

此目录只保留定稿用到的汇总值和终点数组。四张图和表 IV 共用以下四个数据文件。

| 论文位置 | 数据 | 用途 |
|---|---|---|
| [图 4](../../paper/figures/channel_denoising.pdf) | [denoising.json](denoising.json) | 7 种方法在 6 个信噪比下的 NMSE，每点 400 个信道 |
| [图 5](../../paper/figures/pilot_frames.pdf) | [pilot.json](pilot.json) | 8 种方法在 6 个导频帧数下的 NMSE，每点 100 个配对场景 |
| [图 6](../../paper/figures/convergence_ma3.pdf) 和 [表 IV](../../paper/tables/aer.tex) | [convergence.json](convergence.json) | 四组合前 50 轮的 NMSE 和第 50 轮的漏检、虚警数 |
| [图 7](../../paper/figures/activity_estimates.pdf) | [activity.npz](activity.npz) | 场景编号、真实活动状态、分类器与高斯更新的终点概率 |

在仓库根目录运行以下命令。第一条仅使用 Python 标准库，校验[文件哈希](manifest.json)并按每组 20,000 次判决复算表 IV。重绘需要 NumPy、Matplotlib、PyMuPDF 和 Times New Roman 字体。省略图号会重绘全部四张图。

```sh
python src/plot/paper/check.py
python src/plot/paper/render.py
python src/plot/paper/render.py 4 7
```

[绘图入口](../../src/plot/paper/render.py) 在临时目录生成图形。PDF 尺寸和 300 dpi 像素通过定稿比对后，程序将 PDF、PNG、SVG 写入 `paper/build/figures_04_07/`。图 5 调用原导频绘图脚本并校验参考 PNG 的 SHA-256。字体和渲染库版本差异可能导致严格比对失败。

图 6、表 IV 和图 7 共用场景 500–999，Q=12，0 dB，阻尼 0.3，已知逐径相位和噪声方差。图 6 在绘图时对第 2–49 轮的 NMSE（dB）取居中三点平均，保留端点。表 IV 取第 50 轮原始判决，提前停止沿用末值。图 7 取收敛或第 100 轮的输出。数据包用于重绘与复算，未包含整批推断记录。
