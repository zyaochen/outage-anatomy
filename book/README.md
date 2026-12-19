# PM-00｜索引｜世界级生产事故解剖录：地图、篇目与阅读路径

> 局部抖动演化为全球停摆，决定性因素在于跨越网络、控制面、存储、设施与观测平面的隐性耦合。本书以 22 起 2012–2025 年间影响最深远的公开生产事故为切片，配 138 张纯标准库手绘矢量图、22 份可运行 Python 定量复算脚本与 184 条直达 12 本 SRE 正传的双向回链，按「事发前脆弱点、逐分钟全栈时间线、级联放大机理、反事实推演与回归 SRE 正传」五步还原现代基础设施的失效规律。

## 全书定位与分工边界

本书属于 SRE 工程电子书的编外实战案例体系，与十二卷 SRE 正传及姊妹编外卷各司其职、互为表里：

- **与 12 本 SRE 正传的分工**：正传十二卷按技术域（网络、系统、数据、控制、设施、平台、边缘、安全、运行时、可观测、AI Infra 与通用运维）纵向讲透底层原理、容量算术、告警规则与值班 Runbook；本书则横向切开全部 12 层基础设施，复原真实事故如何从一层穿透到另一层，并在每篇第 5 章与 [PM-23](./23-cascade-taxonomy-index.md) 提供 184 条精确到章节的双向回链。因此，本书刻意不重复堆砌操作命令与告警模板。
- **与《分布式算法演进录》的分工**：[《分布式算法演进录》](https://zyaochen.github.io/distributed-algorithms/) 聚焦共识、时钟、事务与亚稳态的协议起源、数学不变量与开源源码分叉；本书关注这些机制在真实机房、公有云、内核与组织值班流程里如何撞墙并触发跨层雪崩。
- **事实口径约定**：22 篇事故的所有关键时间点、影响面与根因均取材于官方事故复盘、状态页、SEC 执法文件与权威第三方网络遥测公开资料；一手披露未给出的微观参数在正文与复算脚本中一律明标「示意」。

## 全书五阶段 23 篇目录总表

全书正文 22 篇合计 690,712 字（加索引卷 PM-23 共约 72.2 万字），分为五个演进阶段与一份全景分类学总索引。

### 一、控制面与全球路由（PM-01 至 PM-05）

| 篇号 | 标题 | 日期与核心时长 | 核心级联与放大机理 | 复算脚本 |
|---|---|---|---|---|
| PM-01 | [Meta 2021 全球断联：骨干命令、BGP 撤回与物理自锁](./01-meta-2021-bgp-lockout.md) | 2021-10-04 · 近 6 h | 骨干审计未拦截 → 权威 DNS 集体撤回 BGP → 30 倍查询风暴与带外同域自锁 | `calc/01.py` |
| PM-02 | [Cloudflare 2019 WAF 事故：一条正则如何耗尽全球边缘 CPU](./02-cloudflare-2019-waf-regex.md) | 2019-07-02 · 27 min | 误删 CPU 保护 + PCRE 立方回溯 + Quicksilver 秒推 + Access 同域宕机 | `calc/02.py` |
| PM-03 | [Fastly 2021 全球 503：单客户有效配置如何引爆潜伏缺陷](./03-fastly-2021-edge-503.md) | 2021-06-08 · 49 min（全缓解 168 min） | 潜伏 27 天代码缺陷被合规客户配置引爆 → 秒级全网扩散与多租户连带受波及 | `calc/03.py` |
| PM-04 | [Cloudflare 2022 19 机房断流：Spine BGP 策略顺序与灰度盲区](./04-cloudflare-2022-spine-bgp.md) | 2022-06-21 · 1 h 15 min | Junos 策略项序重排 + 50% 流量核心机房末波齐发 + 并发回滚互覆 | `calc/04.py` |
| PM-05 | [Cloudflare 2025 特征文件翻倍：权限变更、代理恐慌与误判 DDoS](./05-cloudflare-2025-bot-feature.md) | 2025-11-18 · 3 h 10 min（全量 5 h 46 min） | ClickHouse 权限变更致特征翻倍破 200 槽 → `.unwrap()` 恐慌与锯齿误判 | `calc/05.py` |

### 二、云基础设施与区域雪崩（PM-06 至 PM-10）

| 篇号 | 标题 | 日期与核心时长 | 核心级联与放大机理 | 复算脚本 |
|---|---|---|---|---|
| PM-06 | [AWS S3 2017 区域中断：运维笔误、超长冷重启与状态页自依赖](./06-aws-s3-2017-typo-restart.md) | 2017-02-28 · 4 h 17 min | 排障笔误过量摘除节点 → 多年未冷重启元数据校验 221 min + 状态页误显正常 2 h | `calc/06.py` |
| PM-07 | [AWS Kinesis 2020 扩容崩塌：全连接线程撞墙与跨服务连带受波及](./07-aws-kinesis-2020-threads.md) | 2020-11-25 · 17 h 8 min | 例行小幅扩容 → 全互联 $`O(N^2)`$ 线程超出 OS 上限 → 连带受波及 CloudWatch 与 Lambda | `calc/07.py` |
| PM-08 | [AWS us-east-1 2021 内部网络拥塞：自动扩缩风暴与监控失明](./08-aws-useast1-2021-network-auto.md) | 2021-12-07 · 6 h 52 min（长尾 11 h 10 min） | 自动扩容触发无退避重连风暴 → 压垮桥接池锁入亚稳态与监控失明 118 min | `calc/08.py` |
| PM-09 | [AWS us-east-1 2025 DNS 竞态：DynamoDB 空解析与 EC2 控制面雪崩](./09-aws-useast1-2025-dynamodb-dns.md) | 2025-10-20 · 14 h 32 min（长尾 28 h 17 min） | 3-AZ DNS Enactor TOCTOU 清空记录 → DWFM 租约惊群 + 308 min 积压 + NLB 误切区 | `calc/09.py` |
| PM-10 | [Google Cloud 2025 全球崩溃：空字段策略复制与跨云边缘连带受波及](./10-gcp-2025-service-control.md) | 2025-06-12 · 2–3 h（长尾 7.5 h） | 空字段策略经 Spanner 秒级全球复制 → 无退避重启二次惊群与 Cloudflare 跨云连带受波及 | `calc/10.py` |

### 三、数据面与亚稳态（PM-11 至 PM-15）

| 篇号 | 标题 | 日期与核心时长 | 核心级联与放大机理 | 复算脚本 |
|---|---|---|---|---|
| PM-11 | [GitHub 2018 43 秒闪断：美东光链路抖动如何演变为 24 小时 MySQL 脑裂](./11-github-2018-split-brain.md) | 2018-10-21 · 24 h 11 min | 43 秒光设备闪断触发 Orchestrator 跨海岸无 Fencing 自动切主，异步滞后引发双主脑裂 | `calc/11.py` |
| PM-12 | [GitLab.com 2017 误删主库：五道备份防线为何在关键时刻集体失灵](./12-gitlab-2017-db-backup-fail.md) | 2017-01-31 · 约 18 h（永丢 6 h） | 误删生产主库 300 GB → 五道备份全部静默失效 + 60 Mbps 限速回拷 18 h | `calc/12.py` |
| PM-13 | [Slack 2021 复工瘫痪：TGW 丢包、反向缩容与资源供给亚稳态](./13-slack-2021-tgw-metastable.md) | 2021-01-04 · 3 h 43 min | 节后冷缓存遇 TGW 丢包 → 低 CPU 反向缩容踢断 SSH → 暴冲扩容超出配额 | `calc/13.py` |
| PM-14 | [Roblox 2021 73 小时大停机：Consul 流式竞争、BoltDB 膨胀与遥测死锁](./14-roblox-2021-consul-73h.md) | 2021-10-28 · 72 h 10 min（官称 73 h） | Consul Streaming 锁竞争 + 128 核跨 NUMA 负扩展 + BoltDB 写放大 + 遥测自锁 | `calc/14.py` |
| PM-15 | [Google Cloud 与 UniSuper 2024 删云：空白参数隐式 TTL 与双区共毁](./15-gcp-unisuper-2024-deletion.md) | 2024-05 初 · 约 1–2 周分阶段恢复 | 1 年前留空参数触发隐式 1 年自动删除 → 双可用区共绑单一控制对象同步毁灭 | `calc/15.py` |

### 四、设施内核与变更（PM-16 至 PM-19）

| 篇号 | 标题 | 日期与核心时长 | 核心级联与放大机理 | 复算脚本 |
|---|---|---|---|---|
| PM-16 | [Cloudflare 2023 PDX-04 断电：十台柴发齐跳下的控制面与数据面解耦考验](./16-cloudflare-2023-pdx04-power.md) | 2023-11-02 · 控制面 6 h 13 min（全量 40 h 41 min） | 12,470 V 接地故障同时跳停 10 台柴发 → UPS 实际仅撑 4 min → 三机房控制面隐性硬依赖单机房 | `calc/16.py` |
| PM-17 | [Google Cloud 2023 巴黎机房火灾：水冷漏水、电池起火与 Spanner 跨区共因](./17-gcp-paris-2023-water-fire.md) | 2023-04-25 · 26 h 14 min（全球控制面 4 h 23 min） | 水冷漏水引燃电池室整楼断电 → Spanner 2/3 副本错放同楼失多数派 + 全球扇出连带受波及 | `calc/17.py` |
| PM-18 | [CrowdStrike 2024 全球蓝屏：内核态通道文件越界与 850 万终端自锁](./18-crowdstrike-2024-kernel-bsod.md) | 2024-07-19 · 推送窗 78 min（现场数天至一周） | Ring 0 驱动数组越界 + 无分环全球直推 → 早于网络栈启动致 850 万 Windows 蓝屏自锁 | `calc/18.py` |
| PM-19 | [Knight Capital 2012 45 分钟崩盘：单机漏发、休眠标志复活与回滚放大](./19-knight-capital-2012-deploy.md) | 2012-08-01 · 45 min（亏超 4.6 亿美元） | 手工漏发第 8 台唤醒 7 年前断闸死代码 → 盘中误卸其余 7 台健康节点反向放大 8 倍 | `calc/19.py` |

### 五、云原生与 AI 时代（PM-20 至 PM-22）

| 篇号 | 标题 | 日期与核心时长 | 核心级联与放大机理 | 复算脚本 |
|---|---|---|---|---|
| PM-20 | [Datadog 2023 监控失明：systemd 自动更新抹除 Cilium 路由与云 API 耗尽](./20-datadog-2023-systemd-blind.md) | 2023-03-08 · 26 h 58 min（回补 48 h 25 min） | 残留自动更新重启 `systemd-networkd` 抹除 CNI 路由 → 跨三云同步瘫痪与 AWS API 耗尽 | `calc/20.py` |
| PM-21 | [OpenAI 2024 集群瘫痪：遥测配置压垮 K8s 控制面与集群 DNS 失联](./21-openai-2024-k8s-telemetry.md) | 2024-12-11 · 4 h 22 min | 遥测变更触发尺度相关 $`O(N^2)`$ K8s API 过载 + 20 min DNS 缓存遮蔽 → 回滚自锁 | `calc/21.py` |
| PM-22 | [Anthropic 2025 静默劣化：上下文误路由、硬件异常与编译错误绕过 5xx 告警](./22-anthropic-2025-silent-degrade.md) | 2025-08-05 至 09-18 · 44 天 | 1M 池误路由、TPU 采样乱码与 XLA 误编译三缺陷并发 → 全程 200 OK 绕过传统监控 | `calc/22.py` |

### 索引与分类学（PM-23）

| 篇号 | 标题 | 用途 |
|---|---|---|
| PM-23 | [跨事故级联图谱、12 类系统性放大器与 SRE 正传反查总表](./23-cascade-taxonomy-index.md) | 22 起事故全景档案表、12 类放大器分类学、12 本 SRE 正传 184 条双向回链反查表与 60 分钟桌面演练规程 |

## 配图引擎与定量复算说明

- **纯标准库手绘风配图**：全书 138 张矢量图由仓库内置零依赖引擎 `tools/sketch_svg.py` 读取 `figures/<chapter>/01..06.json` 确定性生成，输出原生 SVG 并自带防越界、防文本碰撞的几何检查。执行 `python3 tools/sketch_svg.py --check` 即可验证全部 138 张配图与源码 spec 字节一致。
- **定量复算脚本与通用算术库**：每篇事故单独配备一份纯 Python 标准库复算脚本 `calc/01.py` 至 `calc/22.py`（共 22 份，全部支持 `--json`），同时在 `tools/arith.py` 汇总了 12 个跨事故高频放大器通用公式（执行 `python3 tools/arith.py --all` 一键复算）。读者在修改其中的示意参数后，可立即重新核算重试放大倍数、冷启爬坡速率、排队积压排空窗口或金丝雀样本量门槛。
- **结构与引用校验机制**：执行 `python3 tools/check_book.py --all` 可对全书 23 篇正文与本总览执行自动化核验，覆盖标题格式、正文 `[[n]](url)` 与文末参考文献 1:1 对账、图题一致、内联链接解析及数学公式语法。

## 按角色推荐四条阅读路径

- **一线值班与事故指挥（防恢复通道中断与监控失效）**：`PM-01` → `PM-04` → `PM-06` → `PM-14` → `PM-18` → `PM-20` → `PM-21` → `PM-23`。
- **变更治理与流量稳定性（防全局秒推异常配置与亚稳态）**：`PM-02` → `PM-05` → `PM-08` → `PM-09` → `PM-13` → `PM-19` → `PM-23`。
- **系统架构与容灾评审（防物理共因与假备份）**：`PM-07` → `PM-11` → `PM-12` → `PM-15` → `PM-16` → `PM-17` → `PM-23`。
- **云原生平台与 AI 推理（防尺度撞墙与静默劣化）**：`PM-03` → `PM-10` → `PM-20` → `PM-21` → `PM-22` → `PM-23`。

## SRE 正传十二书与编外体系导航

| 体系与书名 | 核心主题与分工边界 | 在线阅读 |
|---|---|---|
| SRE-RunBook | 可靠性目标、度量、事故、变更、多活单元化、依赖治理与大规模组织演进 | [进入阅读](https://zyaochen.github.io/sre-runbook/) |
| SRE-Network | 协议栈、TCP 拥塞、Clos 机房、DCI 骨干、互联网 BGP Anycast 与容器 CNI | [进入阅读](https://zyaochen.github.io/sre-network/) |
| SRE-System | Linux 调度、VFS/NVMe、多路 NUMA、启动链与内核韧性、cgroups v2 | [进入阅读](https://zyaochen.github.io/sre-system/) |
| SRE-Data | 存储引擎、多数派共识、Fencing 租约、主从高可用、备份 PITR 与分布式流存储 | [进入阅读](https://zyaochen.github.io/sre-data/) |
| SRE-Security | 生产运维审计、eBPF 运行时检测、WAF/Bot 规则保护机制与洁净室韧性 | [进入阅读](https://zyaochen.github.io/sre-security/) |
| SRE-Observability | 采集背压、独立观测故障域、分布式时序、持续剖析与大模型推理追踪 | [进入阅读](https://zyaochen.github.io/sre-observability/) |
| SRE-Control | 排队论、亚稳态故障、弃载与重试预算、自动扩缩、异常配置与渐进发布控制 | [进入阅读](https://zyaochen.github.io/sre-control/) |
| SRE-Facility | 供电链、UPS 与柴油发电机、机柜功率预算、消防与物理故障域 | [进入阅读](https://zyaochen.github.io/sre-facility/) |
| SRE-AI Infra | GPU 算力与训练容错、模型网关与降级、量化评测校验与大模型统一观测 | [进入阅读](https://zyaochen.github.io/sre-ai-infra/) |
| SRE-Runtime | 线程池与舱壁、锁争用、进程内背压、正则回溯 CPU 耗尽与热配置加载 | [进入阅读](https://zyaochen.github.io/sre-runtime/) |
| SRE-Platform | IaC 爆炸半径、漂移与不可变镜像、Break-Glass 应急通道、多集群与区域冷启动 | [进入阅读](https://zyaochen.github.io/sre-platform/) |
| SRE-Edge | Anycast 接入、全球 DNS 调度、多 CDN 编排、多层缓存护源与全球边缘逃逸 | [进入阅读](https://zyaochen.github.io/sre-edge/) |
| 分布式算法演进录（编外姊妹卷） | 1978–2026 共识、时钟、事务、亚稳态与形式化验证的理论推演与企业源码分叉 | [进入阅读](https://zyaochen.github.io/distributed-algorithms/) |
| 世界级生产事故解剖录（本卷 · 编外实战卷） | 2012–2025 共 22 起公开生产事故的全栈跨层解剖、级联分类学与正传双向回链 | 本书总览 |
