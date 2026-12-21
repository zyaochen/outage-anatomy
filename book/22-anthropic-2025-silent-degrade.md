# PM-22｜云原生与AI时代｜Anthropic 2025 静默劣化：上下文误路由、硬件异常与编译错误绕过 5xx 告警

> 传统分布式系统的故障会大声呼救——节点崩溃、TCP 重置、HTTP 503 飙升、P99 延迟冲破阈值，监控面板在几分钟内染红。2025 年 8 月至 9 月发生在 Anthropic 的三起并发基础设施缺陷，彻底打破了这一运行三十年的可观测前提：全程没有服务宕机，绝大多数受影响请求按时返回 HTTP 200 OK 且延迟正常，但模型在静默地输出退化代码、跨语种乱码与断裂推理。更反直觉的是，原本用来提升 KV Cache 命中率的粘性会话路由，把单小时 16% 的误路由放大成 30% 用户踩坑与单会话持续崩坏，撕裂社区口碑，在 5xx 监控全绿掩护下拖延了整整六周才清零。

## 核心结论

- **HTTP 200 在大模型推理时代不再等价于服务健康**：RFC 9110 定义的 HTTP 200 OK 仅代表协议层成功处理请求，不承载任何语义正确性约定 [[1]](https://datatracker.ietf.org/doc/html/rfc9110)。当推理链路在上下文池路由、TPU 运行时采样或 XLA 近似算子层发生静默偏差时，状态码与延迟全绿，传统黄金信号告警体系会出现长达数周的盲区 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[3]](https://sre.google/sre-book/monitoring-distributed-systems/)。
- **粘性会话亲和在跨池误路由下会反转为故障放大器与复现屏障**：定量复算表明，当短上下文请求以 $`p=16\%`$ 峰值概率落入错误服务器池时，无状态路由下 10 轮会话发生半数以上退化的概率仅 $`1.30\%`$，纯粘性路由将其拉升至 $`16.00\%`$（放大 $`12.3`$ 倍），并把用户间体验方差扩大 $`K=10`$ 倍，既将约 $`30\%`$ 的 Claude Code 用户拖入至少一次踩坑，又让内部随机抽检大概率落入健康池 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **全局聚合评测在微弱稀释面前存在数学硬墙，池级分层隔离的价值高出统计算法四个数量级**：8 月 5 日缺陷一初期仅 $`0.8\%`$ 请求误路由 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。即使坏池评测通过率暴跌 $`25`$ 个百分点（示意：$`85\% \to 60\%`$），全局跌幅也被稀释至 $`0.2`$ 个百分点，双样本 z 检验需每臂 $`834{,}377`$ 次评测（$`69.5`$ 天）；而池级隔离直测（$`100\%`$ 浓度）样本骤降至 $`81`$ 次/臂（压缩 $`10{,}301`$ 倍），叠加 Wald SPRT 仅需 $`21`$ 次（$`2.52`$ 分钟）。
- **三异构硬件叠加三独立并发缺陷，会摧毁黑盒口碑归因并制造「修不好」假象**：8 月 25 日至 9 月 2 日期间，1M 误路由、TPU 乱码与 XLA 近似 top-k 误编译在第一方 API 同时活跃 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。缺少拓扑标签的黑盒工单误归因率高达 $`46.25\%`$，单点回滚后残余缺陷继续发声，令外界误以为平台暗中降质。
- **跨硬件等价承诺必须靠单元化独立金丝雀与语义校验机制买单**：按 4 模型 × 3 硬件 × 2 上下文池拆分为 $`24`$ 个逻辑单元，维持 $`2.0\%`$ 静态金丝雀、$`0.8\%`$ 连续语义评测与 $`0.5\%`$ 跨硬件等价校验，总算力开销约 $`3.3\%`$（示意），可把异常字符检出压进 $`1.24`$ 秒、把单次变更爆炸半径死锁在 $`2.0\%`$ 内。

| 维度 | 档案记录 |
|---|---|
| 事故窗口 | 2025-08-05 至 2025-09-18（44 天，三项缺陷于 8 月下旬至 9 月初重叠；官方按日历日期披露，未公布分钟级 UTC） [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) |
| 影响范围 | 缺陷一：08-31 峰值波及 16% Sonnet 4 请求与约 30% Claude Code 用户（Bedrock 0.18%，Vertex <0.0004%）；缺陷二：1P TPU Opus 4.1/4 与 Sonnet 4；缺陷三：1P Haiku 3.5 及疑似 Sonnet 4 / Opus 3 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) |
| 跨越层级 | 流量路由与负载均衡层 → 推理运行时采样层 → XLA:TPU 编译器算子层 → 可观测与发布校验层 |
| 直接触发源 | 08-05 1M 池误路由与 08-29 例行 LB 变更；08-25 TPU 运行时配置失误；08-25 token 选择优化触发 XLA 误编译 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) |
| 核心放大器 | HTTP 200 绕过 5xx/延迟告警；粘性会话锁死错误池；三缺陷重叠混淆黑盒口碑归因 |
| 恢复瓶颈 | 缺少按「模型 × 硬件 × 池 × 编译版本」切片的语义指标，叠加密级隐私约束与多云分级滚动收口 |
| 一手来源 | Anthropic Engineering 官方复盘 *A postmortem of three recent issues*（2025-09） [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

传统云原生基础设施的可靠性边界相对清晰：节点宕机、连接重置、HTTP 503 飙升或 P99 延迟抬头，几乎总会把底层异常迅速翻译为可被监控捕获的硬信号 [[3]](https://sre.google/sre-book/monitoring-distributed-systems/) [[4]](https://sre.google/workbook/alerting-on-slos/)。2025 年夏天的 Claude 生产推理架构，把这条隐含公理推到了失效边缘。

### 1.1 多云三平台推理拓扑与「严格等价」约定

2025 年中，Anthropic 通过第一方 Claude API（含 Claude.ai 与 Claude Code）、Amazon Bedrock 与 Google Cloud Vertex AI 三条通道服务数百万用户，底层算力横跨 AWS Trainium、NVIDIA GPU 与 Google TPU 三大异构加速器平台 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[5]](https://cloud.google.com/tpu/docs/system-architecture-tpu-vm)。Anthropic 对外做出严格的产品约定：无论请求调度至哪类芯片，同一模型版本都遵守严格跨平台等价输出标准（equivalence standards），且绝不因负载或时段主动降质 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。

这份约定在底层工程上承受着极高张力。NVIDIA GPU 依赖 CUDA、Tensor Core 与 FlashAttention；Google TPU 围绕脉动阵列（MXU）与 XLA 整图静态编译器构建 [[6]](https://openxla.org/xla) [[5]](https://cloud.google.com/tpu/docs/system-architecture-tpu-vm)；AWS Trainium 拥有独立的 Neuron 编译栈与集合通信原语。三平台在低精度浮点舍入、张量并行切分与采样排序近似实现上天生异构。在自回归解码中，单步 logits 微小偏移一旦翻转词表前两名候选 token，后续输出便会彻底分叉，令每一次面向特定硬件的性能优化都带有高隐性回归风险。

![三大异构算力与三条分发通道共享等价约定，三类静默缺陷藏身 HTTP 200](assets/22-anthropic-2025-silent-degrade/fig-01.svg)

### 1.2 潜伏脆弱点一：1M 上下文池共享路由域与粘性亲和耦合

2025 年夏季，Anthropic 为 Claude Sonnet 4 推出 100 万（1M）token 扩展上下文窗口 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[7]](https://docs.anthropic.com/en/docs/build-with-claude/context-windows)。相较标准 200K 窗口，1M 上下文在 KV Cache 显存布局、上下文并行度与分块预填充调度上差异巨大，因此平台为其配置了专门的服务器池。然而在网关与负载均衡层，1M 池与标准短上下文池共享动态分流规则，缺乏物理级或协议约定级的硬隔离守卫。

更具放大效应的是广泛启用的粘性会话路由（sticky routing） [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。面向 Claude Code 等多轮编码代理，将同一会话持续路由到持有热 Prefix KV Cache 的同一后端节点，能大幅削减重复 Prefill 计算与首字延迟。但该优化隐含「后端池语义完全等价」前提；一旦首轮请求因配置失误落入 1M 错误池，粘性路由便会把该会话后续所有追问死死锁在错误节点上。

### 1.3 潜伏脆弱点二：编译器与采样运行时的「数值静默失败」面

传统系统代码若编译出错或配置损坏，往往触发段错误或协议解析异常并快速暴露。大模型推理栈却存在宽广的「合法但退化」数值静默失败面：只要未出现 NaN/Inf 硬件异常，前向传播仍会输出十万维合法 logits，经采样选出合法 UTF-8 词元 ID，以标准 SSE 流和 HTTP 200 OK 优雅结束 [[1]](https://datatracker.ietf.org/doc/html/rfc9110)。

在 Google TPU 栈上，这一风险集中在两层：其一，运行时采样性能优化配置一旦失误，会偶发抬高词表长尾极低概率 token 的权重，导致英文输出突兀夹杂泰语 `"สวัสดี"`、中文或代码语法错误 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)；其二，为绕开 TPU 全词表精确排序的高开销，推理管线常借助 XLA:TPU 的近似 top-k 算子 [[6]](https://openxla.org/xla) [[5]](https://cloud.google.com/tpu/docs/system-architecture-tpu-vm)，一旦上层 token 选择代码触及特定精度或张量边界，就会激发潜伏的编译器误编译（miscompilation），而小批量离线单测极难命中。

### 1.4 潜伏脆弱点三：监控停留在传输层，语义评测受限于聚合稀释与隐私红线

Google SRE 的延迟、流量、错误率、饱和度四大黄金信号对协议可达性极度敏感，却对开放域自然语言与代码的语义正确性完全失明 [[3]](https://sre.google/sre-book/monitoring-distributed-systems/)。事发前，离线基准测试难以覆盖真实多轮代理分布与生产动态批处理条件 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[8]](https://sre.google/sre-book/testing-reliability/)；全局聚合看板会把 0.8% 局部退化稀释进白噪声；同时，Anthropic 严格遵循不随意窥探用户对话明文的隐私红线，工程师无法像排查普通接口那样直接批量翻看用户提示词与回复，从而在自动化隐私友好探针补齐之前，极难将早期社区差评同正常主观波动区分开来 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。

---

## 第 2 章 · 逐分钟全栈时间线

先申明一条严格的事实边界：Anthropic 2025 年 9 月官方复盘 *A postmortem of three recent issues* 公布了三项缺陷的精确日历日期、受影响比例与各渠道收口节点，但未披露分钟级 UTC 操作时刻 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。本章严格以官方日历日期与阶段窗口还原全栈演进，涉及传播与排障节奏的补全均标明「机制推演」，不杜撰未公布的分钟时间戳。

PM-22 跨越 44 天（2025-08-05 至 2025-09-18），真正将其推向高潮的是三个彼此独立的基础设施变更在 8 月下旬完成了时间轴上的叠加交汇。

![六周三缺陷重叠交织：从 8 月 5 日微弱误路由到 9 月 18 日全平台收口](assets/22-anthropic-2025-silent-degrade/fig-02.svg)

### 2.1 第一阶段：0.8% 微弱渗漏与三周潜伏期（2025-08-05 至 2025-08-24）

- **2025-08-05（缺陷一引入）**：部分 Sonnet 4 短上下文请求因路由配置失误被送往即将上线的 1M 上下文配置服务器池，初期仅波及约 0.8% 的 Sonnet 4 请求 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。由于响应全部返回 HTTP 200 OK 且延迟正常，5xx 告警与健康检查全程绿灯。
- **2025-08-12（外溢至 Bedrock）**：同一误路由模式开始波及 Amazon Bedrock 渠道的 Sonnet 4 流量，峰值占比约 0.18% [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **2025-08-05 至 2025-08-24（机制推演）**：在粘性会话锁死作用下，少数落入 0.8% 的 Claude Code 开发者在多轮编程任务中遭遇持续退化并开始在社区吐槽；但超过 99% 的会话全程留在健康 200K 池，正常用户纷纷反驳。外部声音互相抵消、内部监控全绿、合成基准未报红，早期信号无法从常态口碑噪声中剥离 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。

### 2.2 第二阶段：8 月 25 日双重撞车、8 月 29 日放大与 8 月 31 日峰值（2025-08-25 至 2025-08-31）

- **2025-08-25（缺陷二引入：TPU 运行时 token 概率损坏）**：面向第一方 API TPU 服务器部署的一项运行时性能优化配置出现失误，偶发赋予低概率 token 极高采样概率，导致英文回复中突兀出现泰语 `"สวัสดี"`、中文字符或明显代码语法错误 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。受影响范围为第一方 API 上的 Opus 4.1、Opus 4（至 08-28）及 Sonnet 4（至 09-02）；第三方平台未受影响。
- **2025-08-25 同日（缺陷三引入：XLA:TPU 近似 top-k 误编译）**：一项优化 token 选择逻辑的代码变更触发了底层 XLA:TPU 编译器近似 top-k 算子在特定精度与张量边界下的潜伏误编译缺陷 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[6]](https://openxla.org/xla)。确认影响第一方 API 的 Claude Haiku 3.5，疑似波及部分 Sonnet 4 与 Opus 3；第三方平台未受影响。
- **2025-08-27（极微量触及 Vertex AI）**：1M 误路由极微量波及 Vertex AI，直至 09-16 始终低于 0.0004% [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **2025-08-28（缺陷二退出 Opus 4/4.1）**：Opus 4.1 与 Opus 4 脱离 TPU 乱码影响窗口，但 Sonnet 4 TPU 节点仍受波及至 09-02 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **2025-08-29（缺陷一被 LB 变更放大）**：一次例行负载均衡变更无意中大幅提升了短上下文流向 1M 服务器池的比例，彻底引爆潜伏 24 天的缺陷一 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **8 月下旬（立项深查与机制推演）**：乱码截图与代码退化投诉集中爆发，Anthropic 正式立项深查 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。此时三个独立缺陷在第一方 API 并行发声，按传统单一根因思路排查频频碰壁 [[9]](https://sre.google/sre-book/managing-incidents/)。
- **2025-08-31（最差峰值小时）**：1M 池误路由触及单小时 16% Sonnet 4 峰值；受粘性路由锁死放大，窗口期内约 30% 的 Claude Code 用户至少有一条消息落入错误服务器 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。

### 2.3 第三阶段：分线止血、审慎回滚与多云收口（2025-09-02 至 2025-09-18）

- **2025-09-02（缺陷二回滚）**：回滚 TPU 运行时性能优化配置，终结 Sonnet 4 乱码，并在发布流水线中补齐异常字符输出检测 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **2025-09-04（缺陷一部署修复 + 缺陷三 Haiku 3.5 回滚）**：开始部署 1M 上下文路由修复，同日将已确认受 XLA 误编译影响的 Haiku 3.5 回滚至安全版本 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **2025-09-12（缺陷三全面收口）**：回滚 Opus 3；Sonnet 4 虽未复现仍出于审慎同步回滚；同时联合 XLA:TPU 团队修复编译器缺陷，并在生产链路切换为更高精度的 exact top-k 实现 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[6]](https://openxla.org/xla)。
- **2025-09-16 与 2025-09-18（全渠道清零）**：1M 路由修复于 09-16 在第一方 API 与 Vertex AI 全量完成，于 09-18 在 Amazon Bedrock 全量完成，跨越 44 天的三缺陷事件正式落幕 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[10]](https://sre.google/sre-book/release-engineering/)。

| 日期 | 缺陷与层面 | 核心事件 | 影响面变化 / 止血进展 |
|---|---|---|---|
| 2025-08-05 | 缺陷一（路由层） | 短上下文误路由至 1M 池 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 1P Sonnet 4 约 0.8% 受损，5xx/延迟全绿 |
| 2025-08-12 | 缺陷一（Bedrock） | 外溢至 Bedrock 托管渠道 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 峰值 0.18% |
| 2025-08-25 | 缺陷二（TPU 运行时） | 性能优化配置引发 token 概率损坏 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 1P TPU Opus 4.1/4、Sonnet 4 偶发泰语/中文乱码与语法错 |
| 2025-08-25 | 缺陷三（XLA 编译器） | token 选择优化触发近似 top-k 误编译 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 1P Haiku 3.5 确认受损，Sonnet 4 / Opus 3 疑似受损 |
| 2025-08-27 | 缺陷一（Vertex AI） | 极微量触及 Vertex AI [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 全程 <0.0004% |
| 2025-08-28 | 缺陷二（Opus 4/4.1） | Opus 4.1 / Opus 4 退出影响窗口 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | Sonnet 4 TPU 乱码延续至 09-02 |
| 2025-08-29 | 缺陷一（LB 层） | 例行负载均衡变更放大误路由权重 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 流量大量涌入错池，正式立项深查 |
| 2025-08-31 | 缺陷一（峰值） | 误路由达最差单小时峰值 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | Sonnet 4 达 16%，约 30% Claude Code 用户踩坑 |
| 2025-09-02 | 缺陷二（收口） | 回滚 TPU 配置并补异常字符检测 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 缺陷二清零 |
| 2025-09-04 | 缺陷一 + 缺陷三 | 部署 1M 路由修复；Haiku 3.5 回滚 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 两大主战线止血启动 |
| 2025-09-12 | 缺陷三（收口） | Opus 3 回滚、Sonnet 4 审慎回滚并切 exact top-k [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 协同 XLA 修复编译器，缺陷三清零 |
| 2025-09-16 | 缺陷一（1P/Vertex） | 第一方 API 与 Vertex AI 路由修复完成 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 主力入口清零 |
| 2025-09-18 | 缺陷一（Bedrock） | Amazon Bedrock 路由修复完成 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) | 全案三缺陷彻底收官 |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

真正把三个常规配置与编译缺陷演变成六周信任危机的，是三条可用数学精确刻画的跨层放大与自锁机制。以下定量结果全部由纯 Python 3 标准库脚本 `calc/22.py` 实跑生成；除官方披露的一手比例外，模型输入参数均明确标为「示意」。

### 3.1 机理一：粘性会话对用户触达率与单会话崩坏的双重放大

官方复盘并列给出了三组数字：初期误路由 0.8%、峰值单小时 16%，以及窗口内约 30% Claude Code 用户至少踩坑一次且体验呈极端两极分化 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。背后支配这一现象的是跨会话几何累积律与单会话马尔可夫粘性锁死律。

![粘性会话把 16% 请求误路由放大为 30% 用户踩坑与 12.3 倍半数轮次崩坏](assets/22-anthropic-2025-silent-degrade/fig-03.svg)

跨会话维度上，若开发者在误路由率 $`p`$ 下开启 $`S`$ 次独立会话，至少踩坑 1 次的概率为 $`P = 1 - (1 - p)^S`$；跨越基线期（$`S_1, p_1=0.008`$）与峰值期（$`S_2, p_2=0.16`$）的复合概率为：

$$P_{\text{复合}} = 1 - (1 - p_1)^{S_1}(1 - p_2)^{S_2}$$

经 `calc/22.py` 计算（会话次数 $`S`$ 为示意）：仅在 16% 峰值窗口新开 $`S=2`$ 次会话，至少踩坑概率即达 29.44%（$`S=5`$ 时达 58.18%）；若在 24 天 0.8% 基线期开 24 次会话叠加峰值期 1 次会话，复合踩坑率恰好为 30.73%；即便停留在纯 0.8% 期，累计 44–45 次会话也会触及 `29.77%–30.33%`。这直观解释了 16% 单小时请求比例如何迅速覆盖约三成活跃编程用户。

更致命的放大发生在单场 $`K=10`$ 轮编程会话内部（示意轮次）。构建二状态马尔可夫链（状态 $`G`$ 健康池、$`B`$ 错池；首轮 $`P(B)=p`$；后续以粘性保持率 $`s \in [0, 1]`$ 留在原节点，以 $`1-s`$ 重新采样）：

$$P(B \to B) = s + (1 - s)p, \qquad P(G \to B) = (1 - s)p$$

定义至少半数轮次受损（$`C_{\text{bad}} \ge 5`$）为整场会话崩坏，记个体坏轮占比 $`\hat{f}_u = C_{\text{bad}}/K`$。通过精确动态规划求解：

| 路由策略与粘性 $`s`$（示意 $`K=10`$ 轮） | 误路由率 $`p`$ | 至少 1 轮受损 $`P(\ge 1)`$ | 半数以上崩坏 $`P(\ge 5)`$ | 全程 10 轮崩坏 $`P(=10)`$ | 踩坑条件期望坏轮数 | 个体比例方差 $`\text{Var}(\hat{f}_u)`$ |
|---|---|---|---|---|---|---|
| 无状态（$`s=0.00`$） | 0.8% | 7.72% | `7.99e-09` | 0.00% | 1.04 轮 | 0.000794 |
| 强粘性（$`s=0.90`$） | 0.8% | 1.51% | 0.79% | 0.31% | 5.29 轮 | 0.005774 |
| 强粘性（$`s=0.95`$） | 0.8% | 1.16% | 0.81% | 0.51% | 6.92 轮 | 0.006749 |
| 纯粘性（$`s=1.00`$） | 0.8% | 0.80% | 0.80% | 0.80% | 10.00 轮 | 0.007936 |
| 无状态（$`s=0.00`$） | 16.0% | 82.51% | 1.30% | 0.00% | 1.94 轮 | 0.013440 |
| 强粘性（$`s=0.90`$） | 16.0% | 27.35% | 16.22% | 7.26% | 5.85 轮 | 0.097792 |
| 强粘性（$`s=0.95`$） | 16.0% | 21.86% | 16.36% | 10.87% | 7.32 轮 | 0.114294 |
| 纯粘性（$`s=1.00`$） | 16.0% | 16.00% | 16.00% | 16.00% | 10.00 轮 | 0.134400 |

计算结果揭示三条关键机理：
1. **灾难形态质变**：无条件期望坏轮数恒为 $`Kp`$（0.8% 期 0.08 轮，16% 期 1.60 轮），但无状态路由将其摊薄为偶发毛刺（16% 峰值期半数崩坏率仅 1.30%，踩坑期望仅 1.94 轮）；纯粘性路由将其打包砸向同一批会话，半数崩坏率跃升至 16.00%（放大 12.3 倍，$`s=0.95`$ 时达 16.36%），0.8% 初期更是放大约 1,001,749 倍（超 100 万倍）。
2. **方差放大 $`K`$ 倍制造口碑撕裂**：纯粘性个体受损比例方差 $`p(1-p)`$ 是无状态 $`p(1-p)/K`$ 的整整 10 倍（0.1344 对比 0.01344）。84% 的会话全程丝滑，16% 的会话连续十轮受挫，内部工程师随手新建测试会话有 84%–99.2% 概率落进健康池，严重干扰复现判断。
3. **亚稳态锁定与边界条件**：与 Huang 等人在 OSDI 2022 揭示的亚稳态退化机理同构，稳态优化（KV Cache 亲和）在偏离假设后沦为劣化锁定器 [[11]](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)。模型假设用户不立即销毁旧会话——在 Claude Code 场景下，丢弃已加载代码上下文成本极高，用户倾向原会话反复追问纠错，恰好迎合了粘性锁死。

### 3.2 机理二：HTTP 200 静默劣化与全局稀释下的统计检出硬墙

全部三项缺陷在协议层均返回 HTTP 200 OK 且延迟正常 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[1]](https://datatracker.ietf.org/doc/html/rfc9110)，直接绕过了基于错误预算燃烧率的传统 5xx SLO 告警 [[4]](https://sre.google/workbook/alerting-on-slos/)。即便转向语义质量评测，全局混合观测仍会撞上分母平方律的统计硬墙。

![HTTP 200 静默劣化穿透传统告警的四重演化链：从全局绿灯到分层序贯拦截](assets/22-anthropic-2025-silent-degrade/fig-04.svg)

在 `calc/22.py` 模型 2 中取工程示意参数：健康池编码评测基线通过率 $`q_0 = 0.85`$，错误 1M 池内暴跌 $`\Delta_{\text{pool}} = 0.25`$（降至 0.60），坏池在观测流量中占比 $`\alpha`$，则聚合通过率跌幅被稀释为 $`\delta = \alpha \Delta_{\text{pool}}`$、$`q_1 = q_0 - \delta`$。设定单侧误报率 $`\alpha_{\text{sig}} = 0.01`$、检验功效 $`1-\beta = 0.90`$、连续评测预算 $`R = 500`$ 次/小时（示意）。固定双样本 z 检验每臂样本量与 Wald 序贯概率比检验（SPRT）在 $`H_1`$ 下的期望样本量（ASN）分别为：

$$n_{\text{two}} = \left\lceil \frac{\left(z_{1-\alpha_{\text{sig}}}\sqrt{2\bar{p}(1-\bar{p})} + z_{1-\beta}\sqrt{q_0(1-q_0) + q_1(1-q_1)}\right)^2}{(q_0 - q_1)^2} \right\rceil, \qquad \mathbb{E}_{H_1}[N_{\text{SPRT}}] \approx \frac{(1 - \beta)\ln\frac{1-\beta}{\alpha_{\text{sig}}} + \beta \ln\frac{\beta}{1-\alpha_{\text{sig}}}}{D_{\text{KL}}(q_1 \| q_0)}$$

代入三种粒度复算得到如下对照：

| 观测粒度（示意：$`q_0=0.85, \Delta_{\text{pool}}=0.25, R=500/\text{h}`$） | 坏池占比 $`\alpha`$ | 聚合跌幅 $`\delta`$ | 双样本 z（每臂样本 / 耗时） | 单样本 z（样本 / 耗时） | Wald SPRT（ASN / 耗时 / 省样本） |
|---|---|---|---|---|---|
| 全局混合 · 08-05 初期 | 0.8% | 0.002 | 834,377 / 1,668.75 h（`69.5 天`） | 416,526 / 833.05 h | 244,451 / 488.90 h（省 41.3%） |
| 全局混合 · 08-31 峰值 | 16.0% | 0.040 | 2,294 / 4.59 h | 1,112 / 2.22 h | 651 / 1.30 h（78.12 min，省 41.5%） |
| 池级隔离直测 · 金丝雀切片 | 100.0% | 0.250 | 81 / 0.16 h（9.7 min） | 35 / 0.07 h | 21 / 0.042 h（2.52 min，省 40.0%） |

数据清晰证明两点：其一，由于样本量按 $`1/\alpha^2`$ 爆炸，0.8% 稀释下连最优 SPRT 也需 20.4 天，精准吻合现实三周盲区 [[12]](https://sre.google/workbook/canarying-releases/)；而将探针直接切向隔离候选池（$`\alpha=100\%`$）把双样本量压缩整整 10,301 倍，远胜纯统计算法优化（SPRT 节省约 `40%–41.5%`），叠加后仅 2.52 分钟报警。其二，对缺陷二（TPU 跨语种乱码）这类极低基线噪声的病理信号，设干净误报率 $`p_0 = 10^{-4}`$、受损率 $`p_1 = 5\times 10^{-3}`$（示意，50 倍跃升），单次异常对数似然比达 3.912；即使严控 $`\alpha=10^{-4}, \beta=0.01`$，SPRT 仅需 618 次响应即可触发（固定单样本需 1,688 次），按 500 req/s 吞吐仅耗时 1.24 秒。边界条件上，自然流量存在昼夜难度漂移，在线 SPRT 需依托固定分布的合成或脱敏影子题库以维持平稳基线 [[8]](https://sre.google/sre-book/testing-reliability/)。

### 3.3 机理三：三异构硬件 × 三并发缺陷的归因混淆矩阵与隔离成本

在 4 主力模型 × 3 异构硬件 × 2 上下文池组成的 24 个逻辑单元中，8 月 25 日至 9 月 2 日期间 3 个独立缺陷在第一方 API 同时活跃（非空故障子集 $`2^3 - 1 = 7`$ 种），且在 Sonnet 4 上三线重叠 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。

通过 `calc/22.py` 模型 3 构建贝叶斯后验混淆矩阵（先验占比与发射概率为工程示意）：设投诉来源先验为 B1 误路由 45%、B2 TPU 乱码 20%、B3 XLA 误编译 20%、N0 主观噪声 15%（先验熵 1.8577 bits），用户黑盒症状落入 `S1` 隐性变笨、`S2` 跨语种乱码、`S3` 代码/工具语法错三类：

| 黑盒症状（边际占比） | $`P(\text{B1 误路由}\mid S)`$ | $`P(\text{B2 TPU 乱码}\mid S)`$ | $`P(\text{B3 XLA 误编译}\mid S)`$ | $`P(\text{N0 噪声}\mid S)`$ | 归因困惑度 |
|---|---|---|---|---|---|
| `S1` 隐性变笨（52.75%） | 55.45% | 5.69% | 18.96% | 19.91% | 逾 44% 非 B1，极易误判为噪声 |
| `S2` 跨语种乱码（15.55%） | 14.47% | 70.74% | 12.86% | 1.93% | 强病理信号，但仅占约六分之一 |
| `S3` 代码/工具语法错（31.70%） | 42.59% | 18.93% | 25.24% | 13.25% | 三缺陷高度混叠，最大后验不足一半 |

汇总可知，未分层黑盒工单下最优最大后验（MAP）归因准确率仅 53.75%，误归因率高达 46.25%，条件熵仍达 1.643 bits（仅消除 11.6% 不确定性）。因此 9 月 2 日回滚缺陷二或 9 月 4 日初修缺陷一后，其余未收口缺陷仍在持续产出差评，制造出「越修越坏」的信任危机。反之，打通匿名切片标签（`channel × model × hw_platform × context_pool × runtime_rev × xla_rev`）先以 `pool_id` 剥离 B1，再在剩余最易混淆的 TPU 切片（B2/B3/N0 三分类）叠加异常字符与 exact vs approx top-k 差分探针后，该 TPU 子集的 MAP 归因准确率即跃升至 92.40%、误归因率压低至 7.60%、条件熵骤降至 0.4352 bits（若并入已高置信分离的 B1，全盘归因准确率更高）。

核算这 24 个逻辑单元的独立金丝雀隔离成本（示意）：每单元预留 2.0% 静态金丝雀切片（同时将爆炸半径硬封顶在 2.0%）+ 0.8% 连续真实分布评测算力 + 0.5% 跨硬件精确等价比对算力，合计总算力开销仅 3.3%，配合 4 波次自动化发布（1% → 5% → 25% → 100%，每波 30 分钟，总耗时 2.0 小时） [[13]](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments) [[14]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。

---

## 第 4 章 · 反事实推演

任何截断旧故障的工程方案都伴随着真实代价与新风险。本章挑选四个关键时间锚点，逐一推演改写决策后的截断层级、量化收益、工程成本与潜在次生失效模式。

![四处反事实截断点对比：池级硬隔离与在线探针可把六周长尾压进小时级](assets/22-anthropic-2025-silent-degrade/fig-05.svg)

### 4.1 锚点 A（T-14d · 上线前架构评审）：1M 与 200K 上下文池路由约定硬隔离

- **干预动作**：禁止 1M 池与 200K 池共享动态负载均衡权重，在网关层以显式 `1m-context` 能力头或实测输入长度 >200K 作为唯一准入约定，并在 1M 池服务端加装反向断言守卫，凡误入的短请求立刻告警或在灰度期硬拒绝（Fail Loud） [[7]](https://docs.anthropic.com/en/docs/build-with-claude/context-windows) [[14]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。
- **截断效果**：在路由控制面直接消灭缺陷一及 8 月 29 日放大，30% Claude Code 踩坑与 12.3 倍粘性放大归零，免去后续两周跨云收口 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)。
- **工程代价与新风险**：打破全局算力池统计复用，带来约 `2%–5%` 容量碎片冗余；突发长上下文批量任务无法借用 200K 池空闲卡，易触发显性 HTTP 429 限流。用可见的 429 换掉隐身数周的静默退化，仍属高性价比交易。

### 4.2 锚点 B（T+0 · 8 月 25 日发布校验）：跨硬件精确 Top-K 等价校验机制 + 异常字符流检

- **干预动作**：发布前用覆盖多语种、长代码与极端张量边界的脱敏集，对 TPU 候选池与 GPU `exact top-k` 基线执行 logits KL 散度与 top-k 重合率校验机制；1% 金丝雀出口旁路挂接异常字符 SPRT 熔断器 [[8]](https://sre.google/sre-book/testing-reliability/) [[10]](https://sre.google/sre-book/release-engineering/) [[13]](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)。
- **截断效果**：在编译发布层拦截缺陷三（XLA 误编译），在 1% 灰度层仅用 618 次响应（1.24 秒）熔断缺陷二（TPU 乱码），阻断全量外溢 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[6]](https://openxla.org/xla)。
- **工程代价与新风险**：24 单元总开销约 3.3% 算力，4 波次发布拉长至 2.0 小时，启用 `exact top-k` 牺牲部分解码吞吐 [[5]](https://cloud.google.com/tpu/docs/system-architecture-tpu-vm)。若校验机制僵化到要求跨硬件逐字字符串全等，BF16 浮点累加微差将诱发频繁误回滚；必须以单步 teacher-forcing 分布散度与统计通过率为裁判。

### 4.3 锚点 C（T+10d · 8 月中旬零星反馈期）：隐私合规匿名拓扑打标 + 切片连续 SPRT

- **干预动作**：响应在内部可观测日志绑定匿名拓扑切片指纹（渠道、模型、硬件、上下文池、运行时与 XLA 版本），在线评测按活跃切片独立跑连续 Wald SPRT [[12]](https://sre.google/workbook/canarying-releases/)。
- **截断效果**：直指 1M 池的 SPRT 仅需 21 次评测（2.52 分钟）暴露 8 月 5 日缺陷，压缩 26 天盲区；先按 `pool_id` 剥离 B1 后，TPU 三分类切片归因准确率从黑盒四分类的 53.75% 跃升至 92.40%，条件熵降至 0.4352 bits [[9]](https://sre.google/sre-book/managing-incidents/)。
- **工程代价与新风险**：高基数指标存储与隐私合规评审开销；若将精细内部硬件标签明文暴露给外部响应头，可能泄漏算力配比或招致针对性探测，对外仅应透出不可逆匿名 Trace ID。

### 4.4 锚点 D（T+26d · 8 月 31 日峰值止血期）：质量异常触发粘性亲和软降级

- **干预动作**：在根因代码滚动落地前，对疑似退化模型临时关闭或调低粘性路由亲和（$`s \to 0`$），或启用「负反馈单点驱逐」（凡客户端触发重试/中断的会话，下一轮强制跳过原粘性节点）。
- **截断效果**：按模型 1 复算，在 16% 误路由期仅靠解绑粘性即可将 10 轮半数崩坏率由 16.00% 压至 1.30%（降幅 91.9%），方差压缩 10 倍。
- **工程代价与新风险**：全局关闭粘性会击穿 Prefix KV Cache 命中率，令重复 Prefill 算力与 TTFT 飙升；若集群已处高水位，盲目一刀切会诱发次生算力雪崩，把 16% 静默劣化推成全网 503 宕机。因此必须叠加水位保护机制并优先采用仅踢出异常会话的单点驱逐。

| 干预类型 | 代表锚点 | 核心收益 | 不可回避的约束 |
|---|---|---|---|
| 事前预防 | 锚点 A（T-14d 池硬隔离） | 消灭跨池误路由与 12.3x 粘性放大 | 约 2%–5% 容量碎片，长上下文洪峰易触发显性 429 |
| 发布拦截 | 锚点 B（T+0 等价与流检校验机制） | 1.24s 杀乱码、发布前拦 XLA 误编译 | 约 3.3% 算力税与 2h 发布周期，须防浮点微差误拦 |
| 诊断加速 | 锚点 C（T+10d 匿名切片 SPRT） | 2.52min 检出慢漂移，TPU 切片归因升至 92.4% | 高基数遥测成本，严禁对外泄漏明文拓扑 |
| 应急止损 | 锚点 D（T+26d 粘性软降级） | 立减 91.9% 单会话重度崩坏 | 全局关粘性击穿 KV Cache，高水位下易发 Prefill 雪崩 |

---

## 第 5 章 · 回归 SRE 正传的工程落点

PM-22 标志着 SRE 学科的边界正式从「协议可达与低延迟」延伸至「推理语义可靠性」与「跨异构加速器数值等价治理」。下图与映射表将全栈教训精确落回 12 本 SRE 正传对应卷，便于团队按图查阅具体 Runbook 与校验机制参数。

![大模型推理 HTTP 200 静默劣化排障与发布校验决策树](assets/22-anthropic-2025-silent-degrade/fig-06.svg)

### 5.1 路由控制面与粘性治理

在推理网关层将 200K 与 1M 上下文池隔离为强能力约定并配服务端反向断言，同时把 KV Cache 粘性路由升级为带负反馈单点驱逐的弹性亲和，打破跨池误路由造成的亚稳态锁死 [[7]](https://docs.anthropic.com/en/docs/build-with-claude/context-windows) [[14]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems) [[11]](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)。具体多池隔离与网关降级方案见 [《SRE-AI Infra》第 14 篇：模型网关、路由与降级回退（AI-14）](https://zyaochen.github.io/sre-ai-infra/14-model-gateway-routing-fallback/)。

### 5.2 运行时与编译器数值等价校验机制

跨 Trainium / GPU / TPU 维护等价约定时，将基于 exact top-k 基线的 logits 分布散度校验与流式异常字符/语法旁路探针写进 CI/CD 阻断条件，用自动回滚替代人工抽检 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[6]](https://openxla.org/xla) [[8]](https://sre.google/sre-book/testing-reliability/)。详细评测校验与行业故障对照见 [《SRE-AI Infra》第 15 篇：量化漂移与评测校验（AI-15）](https://zyaochen.github.io/sre-ai-infra/15-quantization-drift-eval-gates/) 与 [《SRE-AI Infra》第 26 篇：大模型基础设施经典案例剖析（AI-26）](https://zyaochen.github.io/sre-ai-infra/26-llm-infra-classic-cases/)。

### 5.3 池级独立金丝雀与序贯检验（SPRT）

按「模型 × 硬件 × 上下文池 × 编译版本」建立独立金丝雀切片与直连真实分布评测通道，吃满万倍样本压缩红利，并用 Wald SPRT 取代僵化固定窗口以兼顾检出速度与误报控制 [[12]](https://sre.google/workbook/canarying-releases/) [[13]](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)。完整统计推导与回滚状态机见 [《SRE-Control》第 15 篇：金丝雀发布与序贯假设检验（CTL-15）](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/)。

### 5.4 语义 SLO 与隐私友好全链路追踪

在延迟、流量、错误、饱和度之外，将异常字符率、工具调用合法率、池级评测通过率与同会话重试率纳入语义 SLO 燃烧率告警，并用不触碰明文的匿名拓扑 Trace 打通质量反馈归因 [[3]](https://sre.google/sre-book/monitoring-distributed-systems/) [[15]](https://sre.google/sre-book/postmortem-culture/) [[4]](https://sre.google/workbook/alerting-on-slos/) [[1]](https://datatracker.ietf.org/doc/html/rfc9110)。具体指标与埋点规范见 [《SRE-AI Infra》第 24 篇：大模型基础设施可观测性（AI-24）](https://zyaochen.github.io/sre-ai-infra/24-llm-infra-observability/) 与 [《SRE-Observability》第 19 篇：大模型推理与智能体全链路追踪（OBS-19）](https://zyaochen.github.io/sre-observability/19-llm-inference-agent-tracing/)。

| 暴露的事故层 | PM-22 核心痛点 | SRE 正传对应章节 | 可直接查阅的落地内容 |
|---|---|---|---|
| 路由与流量调度层 | 1M 误路由 + 粘性锁死放大为 30% 踩坑与 12.3x 崩坏 | [AI-14 · 模型网关、路由与降级回退](https://zyaochen.github.io/sre-ai-infra/14-model-gateway-routing-fallback/) | 上下文池硬隔离约定、负反馈粘性驱逐、多渠道切流 |
| 硬件运行时与编译层 | TPU 概率乱码 + XLA 近似 top-k 误编译逃逸 | [AI-15 · 量化漂移与评测校验](https://zyaochen.github.io/sre-ai-infra/15-quantization-drift-eval-gates/) | 跨硬件 logits 等价校验机制、exact top-k 校验、字符流检 |
| 发布与统计验证层 | 0.8% 稀释致双样本检验需 834,377 样本/臂 | [CTL-15 · 金丝雀发布与序贯假设检验](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/) | 单元级独立金丝雀、Wald SPRT、多波次自动回滚 |
| 推理可观测与 SLO 层 | HTTP 200 绕过 5xx 告警，并发误归因 46.25% | [AI-24 · 大模型基础设施可观测性](https://zyaochen.github.io/sre-ai-infra/24-llm-infra-observability/) | 语义质量第五黄金信号、匿名拓扑切片看板、隐私完整链路 |
| 多轮 Agent 追踪层 | Claude Code 多轮工具退化与重试链路不可见 | [OBS-19 · 大模型推理与智能体全链路追踪](https://zyaochen.github.io/sre-observability/19-llm-inference-agent-tracing/) | 会话级 Span 关联、粘性命中追踪、工具语法失败埋点 |
| 行业案例对照层 | 静默语义劣化与传统宕机模式的结构演化 | [AI-26 · 大模型基础设施经典案例剖析](https://zyaochen.github.io/sre-ai-infra/26-llm-infra-classic-cases/) | 行业级推理故障横向解剖、无指责复盘与整改清单 |

回望 2025 年 8 月 5 日至 9 月 18 日的 44 天，Anthropic 最终以极高透明度公开三起独立缺陷的完整细节并重申绝不因负载降质，兑现了无指责复盘的行业标杆 [[2]](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues) [[15]](https://sre.google/sre-book/postmortem-culture/)。对所有守护大模型生产线的 SRE 而言，PM-22 留下的铁律再清晰不过：返回 HTTP 200 OK 只说明服务器还活着，绝不说明模型还在正常思考。唯有将上下文池隔离、跨硬件数值等价校验机制、池级序贯金丝雀与匿名拓扑追踪嵌入日常发布，才能在下一场不报错、不超时的静默风暴来临前提前数分钟拉下止血闸刀。

---

## 参考文献

[1] Fielding, R., Nottingham, M., & Reschke, J. IETF RFC 9110: HTTP Semantics [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[2] Anthropic Engineering. A postmortem of three recent issues (September 2025) [https://www.anthropic.com/research/a-postmortem-of-three-recent-issues](https://www.anthropic.com/research/a-postmortem-of-three-recent-issues)

[3] Beyer, B. et al. Google SRE Book: Monitoring Distributed Systems [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

[4] Beyer, B. et al. Google SRE Workbook: Alerting on SLOs [https://sre.google/workbook/alerting-on-slos/](https://sre.google/workbook/alerting-on-slos/)

[5] Google Cloud TPU Documentation. TPU VM System Architecture [https://cloud.google.com/tpu/docs/system-architecture-tpu-vm](https://cloud.google.com/tpu/docs/system-architecture-tpu-vm)

[6] OpenXLA Documentation. XLA Optimizing Compiler [https://openxla.org/xla](https://openxla.org/xla)

[7] Anthropic Documentation. Context Windows [https://docs.anthropic.com/en/docs/build-with-claude/context-windows](https://docs.anthropic.com/en/docs/build-with-claude/context-windows)

[8] Beyer, B. et al. Google SRE Book: Testing for Reliability [https://sre.google/sre-book/testing-reliability/](https://sre.google/sre-book/testing-reliability/)

[9] Beyer, B. et al. Google SRE Book: Managing Incidents [https://sre.google/sre-book/managing-incidents/](https://sre.google/sre-book/managing-incidents/)

[10] Beyer, B. et al. Google SRE Book: Release Engineering [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

[11] Huang, L. et al. Metastable Failures in the Wild (USENIX OSDI 2022) [https://www.usenix.org/conference/osdi22/presentation/huang-lexiang](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)

[12] Beyer, B. et al. Google SRE Workbook: Canarying Releases [https://sre.google/workbook/canarying-releases/](https://sre.google/workbook/canarying-releases/)

[13] Amazon Builders' Library. Automating safe, hands-off deployments [https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)

[14] Amazon Builders' Library. Minimizing correlated failures in distributed systems [https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)

[15] Beyer, B. et al. Google SRE Book: Postmortem Culture [https://sre.google/sre-book/postmortem-culture/](https://sre.google/sre-book/postmortem-culture/)

---

上一篇：[PM-21](./21-openai-2024-k8s-telemetry.md) · 下一篇：[PM-23](./23-cascade-taxonomy-index.md) · [目录](./README.md)
