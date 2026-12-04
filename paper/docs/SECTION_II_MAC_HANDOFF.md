# AFDM-GFRA 第二章修改交接稿（Mac 写作用）

本稿合并了第二章原修改方案、几何符号修正和作者确认的投稿范围。Mac 改稿使用这份文件即可。基准稿是 AFDM-GFRA 的 `paper-code` 分支提交 `319f06ce3afad29c936a859a9aa4a375f8692338`。正文入口为 `paper/main.tex`，第二章为 `paper/sections/02_system_model.tex`。以下旧式号均对应这份基准稿，实际编辑用 LaTeX 标签定位。 [基准稿第二章](https://github.com/RESET-cpu/afdm-gfra/blob/319f06ce3afad29c936a859a9aa4a375f8692338/paper/sections/02_system_model.tex)

## 1. 本轮采用的模型和正文主线

主模型采用 **Luo 式（35）对应的周期傅里叶插值、336 样点循环前缀、16 样点有效段和理想点采样**。噪声在离散接收样点上定义为白高斯噪声。单帧区间相对于有效段起点为 \([-336,16)T_s\)，帧长为 352 个采样间隔。当前投稿采用 Shen 式的块内准静态处理，未知相位实验使用原 GP-MP-EP 前端和固定的设备级帧间相位斜率。准静态假设的轨道运动对照留作审稿备查。

第二章围绕一个问题展开。在大差分时延和分数时延下，为什么多个 AFDM 导频帧仍能观测同一个设备有效信道？每一步承担一项明确的任务。

1. **分数时延要求定义样点之间的波形。** 对 IDAFT 样点作周期傅里叶插值，得到与原调制一致且能在任意实数时刻求值的连续表示。
2. **多个帧的导频不同，必须保证有效采样来自当前帧。** 通过连续时间区间的包含关系证明长前缀覆盖全部延迟取样。
3. **跨帧合并需要明确帧间变化。** 在块内固定路径参数及设备各径共享多普勒的假设下，导出帧间差异为一个标量相位，将它并入导频后得到原 MMV 形式。

Luo 的式（33）、（35）–（37）是分数循环时延算子的文献依据。本项目从该算子对应的周期插值出发，补充长前缀的有限帧定义、连续取样覆盖条件和多用户多帧关系。论文中的波形表述采用 **periodic Fourier interpolation of the IDAFT samples**，信道表述采用 **fractional cyclic delay**。 [Luo 等，§IV-A](https://arxiv.org/html/2610.40107v1#S4.SS1)

带收发滤波、344 样点前缀、8 样点后缀和白化的结果属于独立的收发滤波敏感性对照。该对照的保护条件、噪声模型和频谱指标按它自身的输入定义引用。

## 2. 符号和参数

| 符号 | 含义及本稿参数 |
| --- | --- |
| \(N\)、\(\Delta f\)、\(F_s\)、\(T_s\) | \(N=16\)，\(\Delta f=30\) kHz，标称采样率 \(F_s=N\Delta f=480\) kHz，\(T_s=1/F_s\) |
| \(c_1,c_2\) | \(7/32,1/320\)，因此 \(2Nc_1=7\) 且 \(c_1N^2=56\) |
| \(N_{\rm CPP}\)、\(T_{\rm frame}\) | \(N_{\rm CPP}=336\)，\(N_{\rm CPP}T_s=700\,\mu\mathrm{s}\)，\(T_{\rm frame}=(N+N_{\rm CPP})T_s=733.333\ldots\,\mu\mathrm{s}\) |
| \(q,r,n,m,\ell\) | 帧索引、帧内有效采样索引、DAFT 输入索引、插值谐波索引、物理多径索引 |
| \(t_{\mathrm c}\) | 相对于传输块起点的连续物理时间，单位秒 |
| \(t_{0,q}\) | 第 \(q\) 帧第一个有效样点的块内整数索引，以采样间隔为单位，\(t_{0,q}=N_{\rm CPP}+q(N+N_{\rm CPP})\) |
| \(\xi\) | 任意时刻相对于该帧有效段起点的实数坐标，\(\xi=t_{\mathrm c}/T_s-t_{0,q}\) |
| \(\tau_{k\ell},d_{k\ell},\nu_k\) | 补偿共同传播时延后的路径时延、归一化时延 \(d_{k\ell}=\tau_{k\ell}/T_s\)、设备多普勒，单位分别为秒、样点、Hz |
| \(\mathbf F, \mathbf F_{\rm A}\) | 单位酉 DFT 和 DAFT 矩阵。\([\mathbf F]_{m,r}=N^{-1/2}e^{-\mathrm j2\pi mr/N}\) |
| \(M,K,Q\) | 接收天线数、候选设备数、导频帧数。默认数值分别为 16、40、16，默认活动概率 \(p=0.1\) |

使用 \(m=0,\ldots,N-1\) 表示连续插值采用的谐波。这套频率索引同时进入波形和分数时延相移。改变连续频率代表值会改变分数时延响应，即使整数样点彼此一致。全文沿用物理信道式（1）的正多普勒相位 \(e^{\mathrm j2\pi\nu_k t_{\mathrm c}}\)。

## 3. II-A 地面–卫星链路模型

式（1）保留物理时变冲激响应，式（2）保留 UPA 阵列响应。补上两式共用的正频载波约定。令 \(\mathbf r_s(t_{\rm c})\) 和 \(\mathbf r_k\) 分别是卫星及地面设备的位置，块内按地面设备位置固定建模。令 \(\mathbf v_s\) 为卫星速度，\(\rho_k=\|\mathbf r_s-\mathbf r_k\|\)，\(\mathbf u_k=(\mathbf r_k-\mathbf r_s)/\rho_k\) 指向设备。正频载波 \(e^{\mathrm j2\pi f_c t_{\rm c}}\) 经传播后在基带产生 \(e^{-\mathrm j2\pi f_c\rho_k/c}\)，因此块参考时刻的有符号多普勒为

$$
\dot\rho_k=-\mathbf u_k^{\mathsf T}\mathbf v_s,\qquad
\nu_k=-\frac{f_c}{c}\dot\rho_k
=\frac{f_c}{c}\mathbf u_k^{\mathsf T}\mathbf v_s.
$$

若阵元位移为 \(\mathbf b_m\)，远场下其斜距近似为 \(\rho_k-\mathbf u_k^{\mathsf T}\mathbf b_m\)。从同一传播相位得到阵列项 \(e^{+\mathrm j2\pi f_c\mathbf u_k^{\mathsf T}\mathbf b_m/c}\)，与式（2）的阵列指数一致。固定 UPA 法向指向天底，局部 \(z\) 轴与块起点的卫星速度方向相反。仿真采用全局 \(+X\) 作阵列 \(z\) 轴、全局 \(+Y\) 作阵列 \(y\) 轴，卫星初始速度沿全局 \(-X\) 方向。图注、阵列方向余弦和速度箭头使用这套约定。

命题及当前投稿实验采用下列物理假设。

- 每个设备的所有路径共享 \(\nu_k\) 和 \(\mathbf a_k\)。
- 一个多帧导频块内，路径增益、时延、阵列响应及多普勒视为近似恒定。推导按这些参数在该块内固定来写，跨帧的载波相位持续累积。这里引用 Shen 的准静态讨论。设备各径共享 \(\nu_k\) 和 \(\mathbf a_k\) 属于本文的路径模型假设。 [Shen 等，§II-B，式（8）–（11）](https://arxiv.org/html/2412.20806v1#S2.SS2)
- 卫星采用块内固定的共同传播时延参考。扣除该参考后，差分时延满足 \(0\le\tau_{k\ell}\le\tau_{\max}\)，保护设计上界为 \(\tau_{\max}=699\,\mu\mathrm{s}\)。

这一节的物理模型直接供下一节代入分数时延。Huang 继续作为 LEO 分数时延、多普勒与有效信道估计的相关工作引用。 [Huang 等，§II 式（4）–（5）](https://doi.org/10.1109/LWC.2026.3689601)

## 4. II-B 多帧传输方案

### 4.1 用周期插值定义连续波形

式（3）用现有的 IDAFT 样点定义。令 \(\mathbf p_{qk}\in\mathbb C^N\) 为第 \(q\) 帧设备 \(k\) 的导频列向量，\(\mathbf s_{qk}=\mathbf F_{\rm A}^{\mathsf H}\mathbf p_{qk}\)。将式（4）改写为

$$
\varphi_n(\xi)
=\frac{1}{\sqrt N}\sum_{m=0}^{N-1}
[\mathbf F\mathbf F_{\rm A}^{\mathsf H}]_{m,n}\,
e^{\mathrm j2\pi m\xi/N},
\qquad
u_{qk}(\xi)=\sum_{n=0}^{N-1}[\mathbf p_{qk}]_n\varphi_n(\xi).
$$

用一两句给出两个性质。对任意整数 \(r\)，\(\varphi_n(r)=[\mathbf F_{\rm A}^{\mathsf H}]_{r\bmod N,n}\)，因为该指数行在整数点就是 \(\mathbf F^{\mathsf H}\) 的相应行。对任意实数 \(\xi\)，因谐波索引 \(m\) 是整数，\(\varphi_n(\xi+N)=\varphi_n(\xi)\)。前一个性质保证与式（3）一致，后一个性质保证可延拓到整个长前缀。

当前参数下，离散 chirp-periodic prefix（CPP）化为普通循环前缀。对整数 \(r\)，将 \(r\) 改为 \(r+N\)，式（3）的相位周期数变化为 \(2Nc_1r+c_1N^2+n\in\mathbb Z\)。因此整数前缀样点与 Bemani 的 CPP 规则一致。连续时间周期性由上式的谐波构造给出。 [Bemani 等，§III-A 式（20）–（21）](https://arxiv.org/pdf/2204.12798#page=4) · [Luo 等，式（33）、（35）–（37）](https://arxiv.org/html/2610.40107v1#S4.SS1)

在第 \(q\) 帧，从 \(\xi=-N_{\rm CPP}\) 到 \(\xi=N\) 之前发射 \(u_{qk}(\xi)\)。正文可用这句定义。需要写出整个有限传输块时，使用

$$
s_k^{\rm tx}(t_{\mathrm c})
=\sum_{q=0}^{Q-1}
u_{qk}\!\left(\frac{t_{\mathrm c}}{T_s}-t_{0,q}\right)
\mathbf 1_{[-N_{\rm CPP},N)}\!\left(\frac{t_{\mathrm c}}{T_s}-t_{0,q}\right).
$$

这里的 \(s_k^{\rm tx}\) 描述设备被激活时的导频信号，活动掩码 \(\alpha_k\) 在 MMV 模型里引入。

### 4.2 在命题前给出前缀充分性

第 \(q\) 帧第 \(r\) 个有效样点的接收时刻为 \(t_{\mathrm c}=(t_{0,q}+r)T_s\)。对于时延 \(\tau=dT_s\) 的路径，引用的发射时刻在该帧内的坐标为 \(r-d\)。当 \(r=0,\ldots,N-1\) 且 \(0\le d\le\tau_{\max}/T_s\) 时，

$$
r-d\in[-\tau_{\max}/T_s,\,N-1]\subseteq[-N_{\rm CPP},\,N)
\quad\text{if}\quad N_{\rm CPP}T_s\ge\tau_{\max}.
$$

所以整个有效段只引用当前帧的周期延拓。在本稿参数下，\(\tau_{\max}/T_s=335.52\)，区间为 \([-335.52,15]\subset[-336,16)\)。这一段既是长 CPP 的理由，也是跨帧分解的条件。标称采样率与子载波间隔决定这里的时间尺度。

### 4.3 式（7）的闭式

定义两个互不相同的对角矩阵。第一个以傅里叶谐波 \(m\) 为索引，第二个以有效时间样点 \(r\) 为索引。

$$
\boldsymbol\Gamma(d)=
\mathop{\rm diag}_{m=0}^{N-1}\!\left(e^{-\mathrm j2\pi m d/N}\right),\qquad
\mathbf D_\nu(t_0)=
\mathop{\rm diag}_{r=0}^{N-1}\!\left(e^{\mathrm j2\pi\nu T_s(t_0+r)}\right).
$$

将旧式（7）替换为

~~~latex
\begin{equation}
 \mathbf G(d,\nu;t_0)
 =\mathbf F_{\rm A}\mathbf D_\nu(t_0)\mathbf F^{\mathsf H}
 \boldsymbol\Gamma(d)\mathbf F\mathbf F_{\rm A}^{\mathsf H}.
 \label{eq:path-operator-system}
\end{equation}
~~~

按这个顺序解释矩阵乘法。IDAFT 样点先变到普通 DFT 域，以相移实现实数时延，再返回时间域施加多普勒，最后作接收 DAFT。延迟的负相位来自 \(\xi\mapsto \xi-d\)，多普勒的正相位来自式（1）。式（7）定义的是单位路径增益的算子。

整数 \(d\) 时 \(\mathbf F^{\mathsf H}\boldsymbol\Gamma(d)\mathbf F\) 退化为循环移位。所有实数 \(d\) 下有 \(\boldsymbol\Gamma(d+N)=\boldsymbol\Gamma(d)\)。这说明在给定保护区间内，单径有效矩阵关于时延以 \(N\) 个样点为周期。计算保护长度时仍使用完整物理时延。

### 4.4 命题 1 与简短证明

命题前提为覆盖全部差分时延的前缀、第 3 节的共同多普勒及固定传播参数、每帧相同的调制与点采样规则。式（6）仍按现有维度组装第 0 帧信道，其单径矩阵使用新式（7）

$$
\mathbf H_k=\mathbf a_k^{\mathsf T}\otimes
\left[\sum_{\ell=1}^{L_k}g_{k\ell}
\mathbf G(d_{k\ell},\nu_k;N_{\rm CPP})\right]^{\mathsf T}
\in\mathbb C^{N\times MN}.
$$

这里是普通转置。每根接收天线对应的 \(N\times N\) 矩阵转置后，在 \(\mathbf H_k\) 中沿列拼接，从而每个导频行用 \(\mathbf p_{qk}^{\mathsf T}\) 左乘。

命题证明可用下列短证组织正文。将前缀覆盖条件放在命题前，矩阵乘法的详细检查可引用本文件第 4.2–4.3 节。

~~~latex
\begin{IEEEproof}
The prefix condition places every delayed useful sample in the periodic
extension of its own frame. For a path of normalized delay $d$, evaluating
the Fourier interpolation at $r-d$ introduces the factor
$e^{-\mathrm j2\pi md/N}$ on harmonic $m$, which gives
\eqref{eq:path-operator-system} after Doppler modulation and the DAFT.
Changing the useful-sample origin from $N_{\rm CPP}$ to
$N_{\rm CPP}+qT_{\rm frame}/T_s$ multiplies the path matrix by
$e^{\mathrm j2\pi\nu_k qT_{\rm frame}}$. This factor is common to all
paths of device $k$, so it is preserved by their weighted sum and yields
\eqref{eq:twc-frame-channel}. Absorbing the factor into the rows of
$\mathbf P_k$ gives \eqref{eq:effective-pilot}.
\end{IEEEproof}
~~~

式（8）和式（9）的具体量为

$$
\beta_k=\operatorname{wrap}(2\pi\nu_kT_{\rm frame}),\qquad
\mathbf H_k^{(q)}=e^{\mathrm jq\beta_k}\mathbf H_k,\qquad
\mathbf A_k=\mathop{\rm diag}_{q=0}^{Q-1}(e^{\mathrm jq\beta_k})\mathbf P_k.
$$

这里 \(\operatorname{wrap}\) 取值于 \([-\pi,\pi)\)。\(\mathbf P_k\) 的第 \(q\) 行为 \(\mathbf p_{qk}^{\mathsf T}\)。每增加一帧，\(\mathbf Y\) 和 \(\mathbf A\) 各增加一行，待估信道仍由 \(K\) 个 \(N\times MN\) 设备块组成。

### 4.5 命题后的两段说明

- **准静态算例。** \(Q=16\) 时块长为 \(11.733333\) ms。600 km 圆轨道及初始仰角 \(50^\circ\) 的算例给出传播时延变化约 \(0.174\,\mu\mathrm s\)、多普勒变化约 \(3.33\) Hz。以块起点的多普勒作为常量，块末端累积相位偏差约 \(0.123\) rad。这组数值用于说明近似的时间尺度，接收性能由第六章的实验评估。
- **与 OTFS 的表示尺寸比较。** 在相同子载波间隔、相同有效样点数和相同每符号 CP 时长下，\(L\) 个 AFDM 帧与 \(L\) 个带 CP 的 OFDM 符号具有相同时长。沿用现稿对两种表示的定义，可描述每设备 AFDM 矩阵的 \(MN^2\) 个条目与 OTFS 张量的 \(MLN^2\) 个条目。这个比值描述所比较的信道表示尺寸。Shen 式（3）按每个 OFDM 符号使用同一个 \(T_{\rm sym}=T+T_{\rm cp}\) 定时。 [Shen 等，§II-B](https://arxiv.org/html/2412.20806v1#S2.SS2)

## 5. II-C MMV 观测和噪声

在每个天线的理想接收样点上加入零均值、独立的正则复高斯噪声，复噪声方差为 \(\sigma^2=\mathbb E|w|^2\)。DAFT 为单位酉变换，因此变换后的噪声仍为同方差的白高斯噪声。用这一句连接物理采样与式（10）即可。

对各帧按现稿的天线和 DAFT 索引顺序堆叠，定义 \(\mathbf X_k=\alpha_k\mathbf H_k\) 与 \(\mathbf X=[\mathbf X_1^{\mathsf T},\ldots,\mathbf X_K^{\mathsf T}]^{\mathsf T}\)，得到

$$
\mathbf Y=\sum_{k=1}^K\mathbf A_k\mathbf X_k+\mathbf W
=\mathbf A\mathbf X+\mathbf W,\qquad
\mathbf A\in\mathbb C^{Q\times KN},\quad
\mathbf X\in\mathbb C^{KN\times MN},\quad
\mathbf Y,\mathbf W\in\mathbb C^{Q\times MN}.
$$

式（11）的按列似然继续用 \(\mathcal{CN}(\mathbf y_j;\mathbf A\mathbf x_j,\sigma^2\mathbf I_Q)\)。信道先验 \(p(\mathbf H_k)\) 在本稿语义中指由新式（7）组装的有效信道分布。后续归一化标量、先验功率和模型权重从匹配该定义的训练数据取得。

## 6. 原稿公式标签和编辑定位

| 标签或位置 | 编辑说明 |
| --- | --- |
| `eq:physical-channel`、`eq:upa` | 用同一正频载波约定定义接收多普勒和 UPA 响应。阵列 \(z\) 轴与初始速度相反 |
| `eq:afdm-time-signal`、`eq:daft` | 沿用原 IDAFT、DAFT 的归一化和索引约定。可在式（4）前用文字提前定义 \(\mathbf F\) |
| `eq:continuous-waveform` | 将带 \(w_\xi\) 和 \(\zeta_n\) 的折返式替换为第 4.1 节的周期傅里叶表达式 |
| `prop:multiframe-channel`、`eq:channel`、`eq:path-operator-system` | 代入新单径算子及覆盖条件，按第 4.4 节重写短证 |
| `eq:twc-frame-channel`、`eq:effective-pilot` | 继续承载 \(e^{\mathrm jq\beta_k}\) 与有效导频，时间基准按第 2 节定义 |
| `eq:mmv`、`eq:working-posterior` | 明确采样域白噪声的来源，沿用堆叠维度和按列似然 |
| 图 1 `fig:system-multiframe` | CPP 后接 AFDM 有效段。图中若同时标注速度方向和阵列 \(z\) 轴，两箭头方向按第 3 节定义 |

正文篇幅建议集中在周期插值、前缀区间包含式、单径矩阵和命题 1 的短证。取整检查、测试脚本与额外滤波对照适合附录或内部技术记录。 [原稿的推导篇幅约定](https://github.com/RESET-cpu/afdm-gfra/blob/fb2815c5b10a753b12e3bdecd4d4659d4f49b692/paper/docs/DERIVATION_PRESENTATION_20261104.md)

## 7. 第五章、第六章及摘要引言的关联

### 第五章的相位原子

在 `paper/sections/05_overall_algorithm.tex` 的 `eq:phase-atom` 处，采用与新单径式一致的公共相位约定。将 \(e^{\mathrm j2\pi\nu N_{\rm CPP}T_s}\) 吸收到自由复天线增益中，使用

$$
[\mathbf h_k^{\rm p}(d,\nu)]_{qN+r}
=e^{\mathrm j2\pi\nu qT_{\rm frame}}
[\mathbf G(d,\nu;0)\mathbf p_{qk}]_r.
$$

用这一表达式替换旧式中的折返原子与 \(c_1d^2\) 相位补偿。这里的采样时间原点平移到第 0 帧首个有效样点，所以 \(\mathbf G(d,\nu;0)=e^{-\mathrm j2\pi\nu N_{\rm CPP}T_s}\mathbf G(d,\nu;N_{\rm CPP})\)。相位搜索使用 \(d\in[0,N)\) 和 \(|\nu|\le\nu_{\max}\)，周期性来自 \(\boldsymbol\Gamma(d+N)=\boldsymbol\Gamma(d)\)。在固定 \(\beta\) 时，多普勒混叠候选为 \(\nu_j=(\beta/(2\pi)+j)/T_{\rm frame}\)，候选间距为 \(1/T_{\rm frame}=1363.636\ldots\) Hz。GP-MP-EP 使用原边缘似然搜索与精修，更新为同一个 Luo 单径算子。

如需展开导数，\(\partial_d\boldsymbol\Gamma(d)=(-\mathrm j2\pi/N)\operatorname{diag}(m)\boldsymbol\Gamma(d)\)，\(\partial_\nu\mathbf D_\nu(t_0)=\mathrm j2\pi T_s\operatorname{diag}(t_0+r)\mathbf D_\nu(t_0)\)。对多帧原子求 \(\nu\) 导数时再用乘积法则计入 \(e^{\mathrm j2\pi\nu qT_{\rm frame}}\)。这些矩阵是关于实数时延的光滑周期函数。论文中使用归一化多普勒时需一并注明单位和导数的换算。

### 第六章和主张

- **表 II 与 VI-A。** 使用 \(N_{\rm CPP}=336\)、\(N=16\)、\(F_s=480\) kHz 和 \(T_{\rm frame}=352T_s\)。带宽措辞采用标称采样率、子载波间隔和有效样点数的匹配口径。VI-A 中相位搜索的周期性引用新式（7）或 \(\boldsymbol\Gamma(d+N)=\boldsymbol\Gamma(d)\)。
- **训练和评分。** 训练库为 50,000 个样本，验证库为 5,000 个样本，采用原训练与验证场景及用户 ID。新训练库的复数 RMS 为约 \(0.2648333\)。修正几何符号后，55,000 个样本重算均与已生成的 Luo 训练库逐元素一致。Off-grid SBL 的字典、导数和重建均用同一个 Luo 单径算子。正式接收实验沿用配对场景、导频和采样域噪声口径。
- **结果状态。** 基准提交的既有 NMSE、AER、收敛曲线和耗时描述的是原连续折返模型及其权重。新版的数字取自匹配权重验收后的准静态实验摘要，写作时随该摘要统一更新正文、摘要、引言和结论。权重配套状态由新候选目录的 `LINK_STATUS.json` 记录。
- **贡献描述。** 第一条仍以适用于大差分时延的多帧 AFDM 免授权接入为中心。具体写出长前缀下的实数时延、设备级相位分解和共享信道结构。频域分数时延的构造按 Luo 正确归因。

## 8. 已验证证据与 Mac 复核

已在理想点采样、336 样点前缀的设定下复算配对场景 0，实际种子为 202610219100001，\(Q=16\)、\(K=40\)、活动概率 0.1，实际有 4 个活跃设备，阵列为 \(4\times4\)。在每条路径上分别读取有限发送帧并用 Dirichlet 核求实数时延的波形，所得无噪观测与矩阵形式 \(Y=AX\) 的相对 Frobenius 误差为 \(5.30\times10^{-13}\)。这是矩阵推导的核验指标。

修正后的候选实现还核验了 70 个时延–多普勒组合，单径与独立时域计算的最大相对误差约 \(1.31\times10^{-13}\)。18 个多用户配置的最大观测误差约 \(1.98\times10^{-12}\)。在 \(d=335.52\) 个采样间隔的边界用例中，把前缀从 336 缩至 335 会跨入前一帧。已知相位、多帧物理原子和 Off-grid SBL 的程序入口检查均已通过。

以下 Python 可在装有 NumPy 的 Mac 上独立复算。它使用本文件的公式和参数，核对正频载波的多普勒符号、准静态算例的块内变化、长前缀整数样点、真实分数时延取样、跨帧相位和时延周期性。观测对照直接读取有限发送帧并用 Dirichlet 核插值。

~~~python
import numpy as np

N, Ncp, Q = 16, 336, 16
c1, c2, Fs = 7/32, 1/320, 480_000.
Ts = 1/Fs
slot = N + Ncp
index = np.arange(N)
row, col = index[:, None], index[None, :]
F = np.fft.fft(np.eye(N), axis=0, norm="ortho")
FA = np.exp(-2j*np.pi*(c2*row**2 + row*col/N + c1*col**2))/np.sqrt(N)
tone_basis = F @ FA.conj().T / np.sqrt(N)

earth_r, orbit_r, light_speed, fc = 6_371_000., 6_971_000., 299_792_458., 2e9
omega = np.sqrt(3.986004418e14 / orbit_r**3)
elevation = np.deg2rad(50.)
central_angle = np.arccos(earth_r / orbit_r * np.cos(elevation)) - elevation
ground = earth_r * np.array([np.sin(central_angle), 0., np.cos(central_angle)])

def range_and_doppler(t):
    angle = omega * t
    position = orbit_r * np.array([-np.sin(angle), 0., np.cos(angle)])
    velocity = -omega * orbit_r * np.array([np.cos(angle), 0., np.sin(angle)])
    slant = position - ground
    rho = np.linalg.norm(slant)
    return rho, -fc / light_speed * np.dot(slant, velocity) / rho

block_time = Q * slot * Ts
rho_0, nu_0 = range_and_doppler(0.)
rho_t, nu_t = range_and_doppler(block_time)
step = 1e-4
signed_check = -fc / light_speed * (
    range_and_doppler(step)[0] - range_and_doppler(-step)[0]
) / (2 * step)
assert nu_0 < 0 and abs(nu_0 - signed_check) < 1e-3
delay_change = abs(rho_t - rho_0) / light_speed
phase_defect = abs(-2 * np.pi * fc * (rho_t - rho_0) / light_speed
                   - 2 * np.pi * nu_0 * block_time)
print(f"delay change = {delay_change * 1e6:.3f} us, "
      f"Doppler change = {abs(nu_t - nu_0):.2f} Hz, "
      f"end phase deviation = {phase_defect:.3f} rad")

def waveform_basis(u):
    return np.exp(2j*np.pi*np.asarray(u)[..., None]*index/N) @ tone_basis

def path(d, nu, q):
    time = (q*slot + Ncp + index)*Ts
    phase = np.exp(2j*np.pi*nu*time)
    delay = np.exp(-2j*np.pi*index*d/N)
    shifted = (F.conj().T * delay) @ F @ FA.conj().T
    return FA @ (phase[:, None]*shifted)

def dirichlet(x):
    x = (x + .5) % 1 - .5
    return np.exp(1j*np.pi*(N-1)*x)*np.sinc(N*x)/np.sinc(x)

samples = np.arange(-Ncp, N)
assert np.max(abs(waveform_basis(samples) - FA.conj().T[samples % N])) < 1e-12
rng = np.random.default_rng(518)
pilots = rng.normal(size=(Q, N)) + 1j*rng.normal(size=(Q, N))
tx = pilots @ FA.conj()
largest = 0.
for d in [0., .5, 16.125, 335.52]:
    for nu in [-41_000., 0., 41_000.]:
        g0 = path(d, nu, 0)
        assert np.allclose(g0.conj().T@g0, np.eye(N), rtol=0, atol=1e-12)
        assert np.allclose(g0, path(d % N, nu, 0), rtol=0, atol=1e-12)
        for q in [0, 1, Q-1]:
            clock = q*slot + Ncp + index
            src = clock - d
            assert np.all(np.floor(src/slot) == q)
            local = src - q*slot - Ncp
            delayed = dirichlet((local[:, None] - index)/N) @ tx[q]
            direct = FA @ (np.exp(2j*np.pi*nu*clock*Ts)*delayed)
            g = path(d, nu, q)
            estimate = g @ pilots[q]
            assert np.allclose(g, np.exp(2j*np.pi*nu*q*slot*Ts)*g0,
                               rtol=0, atol=1e-12)
            largest = max(largest, np.linalg.norm(direct-estimate)/np.linalg.norm(direct))
assert largest < 1e-10
print(f"maximum relative waveform-to-matrix error = {largest:.3e}")
~~~

交接时复算的舍入值为 \(0.174\,\mu\mathrm s\)、\(3.33\) Hz 和 \(0.123\) rad。独立单径自检的最大相对误差约 \(1.69\times10^{-12}\)。

## 9. 引用与提交前检查

在 `paper/references.bib` 增加一个与现有键不冲突的 Luo 条目，例如 `luo2026fdfd`。下列作者、卷号和页码已与 DOI 登记核对。保留现有 `bemani2022`、`huang2026` 和 `shen2025` 的适用引用。

~~~bibtex
@article{luo2026fdfd,
  author = {Q. Luo and Q. Peng and Z. Lin and M. Elkashlan and
            P. Xiao and R. Tafazolli and L. Hanzo},
  title = {{AFDM-ISAC} design amalgamating {FMCW} radar and carrier aggregation},
  journal = {IEEE J. Sel. Areas Commun.},
  year = {2026},
  volume = {44},
  pages = {6677--6693},
  doi = {10.1109/JSAC.2026.3749531}
}
~~~

[Luo 作者稿与完整作者表](https://arxiv.org/abs/2610.40107) · [期刊 DOI](https://doi.org/10.1109/JSAC.2026.3749531)

- [ ] 顺序为连续插值、前缀覆盖、单径算子、多帧相位和 MMV 观测。
- [ ] \(\mathbf F\) 与 \(\mathbf F_{\rm A}\) 使用同一单位酉归一化。分数时延指数为负，物理多普勒指数为正。
- [ ] 从 \(-f_c\dot\rho_k/c\) 到 \(\nu_k\) 的符号与 UPA 空间相位一致。仿真中阵列 \(z\) 轴指向反航向。
- [ ] 正文将块内固定路径参数表述为准静态假设。未知相位入口使用原 GP-MP-EP，帧间相位继续进入有效导频。
- [ ] 式（4）对整数 \(\xi\) 恢复式（3），式（7）对整数 \(d\) 恢复循环移位，长 CPP 的覆盖证明采用完整实数时延。
- [ ] \(\mathbf H_k\)、\(\mathbf A_k\)、\(\mathbf Y\) 和 \(\mathbf X\) 的维度及转置约定与接收机一致。
- [ ] 图 1、命题 1、相位原子、表 II 和帧时长都对应 336 样点前缀、352 样点帧。
- [ ] 摘要、第一条贡献和第六章使用同一波形定义与标称采样率口径，量化结果标明实际对应的实验模型。
- [ ] 在 `paper/` 下按现稿 IEEEtran 模板编译 `main.tex`，检查公式编号、文献引用、双栏公式和图 1 的帧标注。
