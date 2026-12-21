# PM-01｜控制面与全球路由｜Meta 2021 全球断联：骨干命令、BGP 撤回与物理自锁

> 2021 年 10 月 4 日，Facebook（现 Meta）从全球互联网消失近 6 小时，涉事服务器本身并未宕机，外部也没有发生恶意入侵。把约 35 亿用户挡在门外的，是一条意在评估全球骨干容量的例行维护命令，在绕过有缺陷的审计工具后，依次引爆了边缘权威 DNS 的自保撤回、与生产骨干共域的远程带外通道，以及平时用来防入侵的高强度物理安全加固。

## 核心结论

这起事故是超大规模基础设施最典型的「跨层级联自锁」样本。跨越网络、边缘、控制面、安全、平台与机房设施六层看，五条核心判断值得固化进架构评审基线：

- **直接触发源属于内部骨干控制面变更，公网可见的 BGP 与 DNS 消失只是二阶症状**：工程师在骨干容量管理系统中下发一条评估全球骨干可用容量的例行维护命令，意外断开了连接全球数据中心的全部私有骨干链路，且前置命令审计工具因缺陷未能拦截 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。外部最早观测到的 `AS32934` 路由撤回与 `SERVFAIL`，是边缘节点失去核心数据中心连通性后的自动连锁反应 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)。
- **为局部容错设计的自动保护机制，在全域共因故障下会转化为全局销毁器**：边缘 POP 上的权威域名服务器配置了探活联动机制——无法与核心数据中心通信时，自动经 BGP 撤回自身前缀以避免孤岛黑洞 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。当全球骨干同时断开，所有边缘节点同时满足「失联」判据，约 15 分钟内合力把全部核心权威解析前缀从全球路由表抹除 [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/)。
- **恢复通道与受损生产平面共享故障域，才是将分钟级回滚拉长至近 6 小时的根因**：事故后主运维路径与带外（Out-of-Band，OOB）网络同步中断，依赖内部域名的排障与协作工具大规模失灵 [[4]](https://engineering.fb.com/2021/10/04/networking-traffic/outage/) [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。团队被迫派员赶赴机房现场，而高强度物理门禁与硬件防篡改加固在无恶意攻击的自误事故中显著拖慢了现场接管 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
- **公网 30 倍 DNS 重试风暴与单机房数十兆瓦负荷跌落，说明超大体量系统连「消失」和「回归」本身都具破坏力**：权威不可达后，客户端自动重试叠加用户刷新令 Cloudflare 1.1.1.1 相关查询暴涨至 30 倍 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)；而零外部流量数小时令单数据中心功耗骤降数十兆瓦，若复通后一步放开流量，功率尖峰与冷缓存回源足以触发配电跳闸与二级雪崩 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
- **常态 Storm 演练保住了恢复的下半场，却暴露出「从未演练全球骨干全灭」的盲区**：Meta 长期开展的 Storm 断网演练与流量排空能力使团队在 21:00 UTC 骨干复通后得以分波控载、零二级全网故障恢复 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) [[5]](https://www.usenix.org/conference/osdi18/presentation/veeraraghavan)，但演练范围此前仅止步于单服务、单机房或单区域。

| 档案维度 | 核心事实与一手口径 |
|---|---|
| 发生日期与 UTC 窗口 | 2021-10-04 约 15:39 UTC 断流，21:00 UTC 现首波 BGP 恢复，21:20–21:28 UTC 公网 DNS 与连通恢复，~21:30 UTC 路由趋稳（核心中断约 5 h 45 min 至近 6 h） [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/) [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) |
| 影响范围 | Facebook、Instagram、WhatsApp、Messenger、Oculus 及内部运维工具；Kentik 按约 35 亿合并用户测算超 1.2 万亿人分钟（1.2 tera-lapse）中断 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) |
| 跨越基础设施层 | Network（私有骨干 / BGP） → Edge（Anycast 权威 DNS） → Control（容量管理与审计） → Security（物理门禁与硬件加固） → Platform（内部工具与带外恢复） → Facility（数十兆瓦配电爬坡与冷缓存） |
| 直接触发源 | 骨干容量管理系统例行维护下发全球可用性评估命令，误断开全部骨干连接，命令审计工具存在缺陷未拦截 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) |
| 核心放大器 | 边缘权威 DNS 失联探活自动全撤 BGP（RFC 4786 型机制全域共振）+ 端侧/人工激进重试引发 30 倍递归 DNS 查询风暴 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[7]](https://datatracker.ietf.org/doc/html/rfc4786) |
| 恢复瓶颈 | 主运维与带外管理通道同步失联、内部域名消失致排障工具失明、高强度物理与硬件安全加固延长接管耗时、恢复期需规避数十兆瓦功率尖峰与冷缓存雪崩 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) |
| 一手复盘与观测 | Meta Engineering 2021-10-04 / 10-05 复盘 [[4]](https://engineering.fb.com/2021/10/04/networking-traffic/outage/) [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)；Cloudflare [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)；RIPE Labs [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/)；Kentik [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

一条例行容量评估命令能在十余分钟内让全球最大社交网络从互联网路由表中消失，根源在于事发前早已埋入拓扑底层的结构性共因。拆开来看，这套架构在局部单点故障下表现优异，却在四个看似正交的系统平面之间悄悄织出了循环依赖。

### 1.1 两级设施、双骨干网络与 AS32934 路由体系

Meta 在 2021 年 10 月 5 日的官方详细复盘中，将支撑全球业务的计算设施分为两类 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)：

- **大型计算与存储数据中心**：容纳数百万台服务器的超大规模园区，承载社交图谱存储、信息流计算、消息投递与多媒体持久化等重负载，单座园区峰值功耗达数十兆瓦量级。
- **小型边缘接入设施（Edge POP）**：部署在全球互联枢纽与交换点的小型站点，负责终止终端用户连接，并通过 BGP Anycast 就近响应全球递归解析器发来的权威 DNS 查询。

串联这两类设施的，是横跨数万英里跨洲与海底光缆的自建私有骨干网 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。依据 Meta 公开的骨干架构资料，早期的经典骨干网（Classic Backbone，CBB）混跑用户出口流量与内部机间流量；随着跨数据中心富媒体复制带宽激增，Meta 建设了独立的 Express Backbone（EBB）专载机间流量，并沿用超大规模数据中心普遍采用的 BGP 路由范式（参见 RFC 7938 [[8]](https://datatracker.ietf.org/doc/html/rfc7938)）与四平行网络平面（four planes）拓扑，结合 MPLS 段路由与集中式流量工程控制器调度跨洲路径 [[9]](https://engineering.fb.com/2017/05/01/data-center-engineering/building-express-backbone-facebook-s-new-long-haul-network/)。

公网侧，Meta 核心 IPv4 与 IPv6 前缀（超过 300 条）由自治系统 `AS32934` 统一宣告 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)。用户请求遵循标准两段式路径：终端先向本地或公共递归解析器查询域名，缓存未命中时按 RFC 1034 层级委派机制访问位于边缘 POP 的权威域名服务器（例如 `a.ns.facebook.com`，IPv4 地址 129.134.30.12，对应细粒度前缀 `129.134.30.0/24` 与 `129.134.30.0/23`） [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/) [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) [[10]](https://datatracker.ietf.org/doc/html/rfc1034)；拿到入口 IP 后，流量经就近边缘 POP 接入，再经私有骨干回源到大型数据中心。

在运维管理侧，Meta 长期运行以 Robotron 为代表的自顶向下（top-down）网络自动化平台：依托 FBNet 单一事实源存储拓扑意图与设备状态，自动生成多厂商设备配置、批量部署并持续巡检配置漂移 [[11]](https://research.facebook.com/publications/robotron-top-down-network-management-at-facebook-scale/)。骨干侧的常规光纤维修、扩容与容量评估，同样由集中的骨干容量管理系统及配套命令审计工具统一执行 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

![骨干网同时承载数据面、带外通道与内部工具，埋下全域共因失联隐患](assets/01-meta-2021-bgp-lockout/fig-01.svg)

如上图所示，平时四个平面各自高效运转，但底层早已潜伏三条互为放大器的隐性耦合。

### 1.2 潜伏脆弱点一：集中控制面读写同道与单一审计闸口

自动化消除了手工逐台登录路由器的低效与漂移，但同时把故障的爆炸半径从单台设备放大到了全球机队 [[11]](https://research.facebook.com/publications/robotron-top-down-network-management-at-facebook-scale/)。2021 年 10 月 4 日暴露出两个深层设计缺陷：

1. **容量评估意图与生产断链权限未物理隔离**：一条意在评估全球骨干可用容量的例行维护指令，竟具备在单次执行中直接断开全部跨数据中心骨干连接的写权限 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
2. **过度信赖单点前置审计工具，缺少异构硬熔断**：系统专门设计了命令审计工具用于拦阻误操作，但审计工具本身同样是软件，难免存在边界缺陷。一旦该审计工具漏拦，下游既未强制要求按四平面串行灰度推进，路由器本地也未实施「单次变更不得同时摘除超比例核心骨干接口」的独立硬熔断。

### 1.3 潜伏脆弱点二：Anycast 权威 DNS 自保撤回缺乏全局存活底线

Meta 将权威域名服务器部署在边缘 POP 并经 BGP Anycast 宣告（符合 RFC 4786 标准运维模式 [[7]](https://datatracker.ietf.org/doc/html/rfc4786)）。为防范单个边缘 POP 与核心数据中心断链后仍继续吸流形成局部黑洞，权威 DNS 节点配置了探活联动：一旦无法与核心数据中心通信，立即向公网 BGP 对等体发送 `WITHDRAWN ROUTES`（RFC 4271 [[12]](https://datatracker.ietf.org/doc/html/rfc4271)）撤回自身前缀，让附近用户自动切往健康 POP [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

这套机制在「单 POP 独立故障」假设下非常优雅，但它暗含一个未加程序校验的前提：全球边缘站点的骨干失联不会同时发生。当整张私有骨干网瞬间断开，所有完全健康运行的权威 DNS 服务器在同一窗口内集体自判失联，合力清空了 `AS32934` 的全部权威解析前缀。由于所有核心域名均托管于自有 `AS32934` 之下而无异构第三方次级权威 DNS 备用保护，外部互联网瞬间失去了翻译所有域名的能力。

### 1.4 潜伏脆弱点三：伪带外同域、内部工具自依赖与安全加固反噬

若仅有前两项脆弱点，工程师十余分钟远程回滚即可止血。将事故推向近 6 小时的决定性脆弱点在于恢复通道本身未能跳出生产平面的故障域：

1. **主网与带外（OOB）管理网络同步中断**：Meta 官方明确确认「主运维路径与带外网络访问均不可用」 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。带外网络一旦在长途路由、聚合传输或认证路径上回环依赖生产骨干，事故发生时便退化为逻辑上的伪带外。
2. **内部诊断与协作工具高度自依赖内部 DNS**：正如 APNIC 首席科学家 Geoff Huston 所评述，当企业把监控、工单、拓扑查询与即时协同工具全部架设在自家域名和网络之上时，权威 DNS 消失会直接致盲运维指挥链路 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) [[13]](https://blog.apnic.net/2021/10/07/opinion-learning-from-facebooks-mistakes/)。
3. **平时防入侵的物理与硬件深度加固在自误场景下形成高额摩擦**：远程通道封死后只能派工程师亲赴数据中心本地抢修；但超大规模机房为防范外部物理入侵与内部篡改，布设了高门槛多层物理门禁，并将路由器硬件加固为即使物理接触也难以直接改动。在无网状态下激活应急安全接入协议并完成现场接管，拉长了整个恢复周期 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

---

## 第 2 章 · 逐分钟全栈时间线

以下时间线严格区分两类证据：精确到分钟或秒的 UTC 时刻全部直接取自 Cloudflare、RIPE Labs BGPlay 与 Kentik 的一手公网遥测并标注出处；Meta 官方复盘未公开分钟级时间戳的内部排障与现场破冰过程，均明确标注为「相对窗口 / 机制推演」，不编造内部精确时刻。

![15:39 骨干断链后 15 分钟内全球路由清零，物理抢修将恢复拖至 21:20 后](assets/01-meta-2021-bgp-lockout/fig-02.svg)

### 2.1 第一阶段：触发、路由震荡与全球清零（2021-10-04 15:39–15:58 UTC）

- **~15:39 UTC（一手观测：Kentik）**：Kentik 聚合 NetFlow（OTT Service Tracker）显示流向 Facebook、Instagram、WhatsApp 与 Oculus 的全球公网流量开始断崖式跌落；同一时刻，Kentik BGP Monitor 记录到权威 DNS 前缀 `129.134.30.0/23`（涵盖 `a.ns.facebook.com` 地址 129.134.30.12）出现路由变更尖峰 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)。对照 Meta 复盘，正是此刻前后骨干容量管理系统下发了评估全球骨干容量的维护命令，审计工具漏拦，全球数据中心骨干连接被切断 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
- **~15:40 UTC（一手观测：Cloudflare & Kentik）**：Cloudflare 全球 BGP 时序库观测到 `AS32934` 路由变更冲上高峰——平时几乎静止的路由表突然涌出密集的路由撤回 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)。Kentik Synthetics 遍布全球的浏览器拨测（如 `https://www.whatsapp.com` PageLoad 测试）在 15:40 UTC 刚过全面失败，连续 traceroute 在域名彻底失联前的极短窗口里先行捕捉到了丢包，从外部佐证骨干中断先于 DNS 彻底失效发生 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)。
- **~15:42–15:53:47 UTC（一手观测：RIPE Labs BGPlay）**：RIPEstat BGPlay 回放显示，15:42 UTC 之前 `AS32934` 的 `129.134.30.0/24` 路径仍属正常；随后约 10 分钟全网出现密集 BGP `UPDATE` 震荡（各中间转接 AS 依 RFC 4271 计时器逐跳收敛与探索备用路径 [[12]](https://datatracker.ietf.org/doc/html/rfc4271)）；至 15:53:47 UTC，通往 `129.134.30.0/24` 的最后一条全球路径彻底清零 [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/)。
- **~15:50–15:51 UTC（一手观测：Cloudflare）**：随着递归解析器正向缓存 TTL 陆续过期，`facebook.com` 在 1.1.1.1 上于约 15:50 UTC 停止解析，`dig @1.1.1.1` 与 `dig @8.8.8.8` 均返回 `SERVFAIL` [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)。15:51 UTC，Cloudflare 开启题为「Facebook DNS lookup returning SERVFAIL」的内部故障单，起初一度怀疑自家 1.1.1.1 解析器异常，直到准备公告前才确认是 Meta 全系服务离线 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)。
- **15:58 UTC（一手观测：Cloudflare RouteViews）**：RouteViews 路由表快照给出关键证据：`185.89.218.0/23` 与 `129.134.30.0/23` 均显示 `% Network not in table`（细粒度权威 DNS 前缀全部撤回），但更粗粒度的聚合前缀 `129.134.0.0/17` 仍以 24 条路径（如 `3303 -> 6453 -> 32934`）留在全球路由表中 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)。这直接排除了「全网物理断纤」的猜想，锁定为绑定健康检查的细粒度前缀精准批量自撤。

### 2.2 第二阶段：全球黑障、DNS 风暴与现场自锁（15:58–21:00 UTC）

公网遥测记录下持续五小时的流量真空与旁路风暴：

- **15:45–16:45 UTC 及 16:30 UTC（一手观测：Cloudflare WARP & RIPE IPv6）**：Cloudflare WARP 进出 `AS32934` 的全球流量相较三小时前基线几乎归零 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)；RIPE Labs 约 16:30 UTC 的 BGPlay 快照确认 IPv6 侧权威地址 `2a03:2880:f0fc:c:face:b00c:0:35` 同样完全无路由可达 [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/)。
- **全故障窗口（一手观测：Cloudflare & Kentik）**：Kentik 协议分布显示，故障前占主体的业务 UDP 视频与 TCP 流量中，TCP 完全清零，残存的微弱 UDP 流量几乎全是 35 亿终端的 DNS 重试包 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)。端侧自动重试叠加用户反复刷新与重启应用，令 Cloudflare 1.1.1.1 查询量暴涨至常态 30 倍；尽管绝大多数查询仍低于 10 ms，但极少数 TTL 到期穿透并触碰 10 s DNS 超时上限的请求拉高了 p95/p99 尾延迟，同时 Twitter、Signal 等替代平台 DNS 查询量显著上升 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)。在少数借助剩余路由可达的 traceroute 中，旧金山探针在 Meta 边缘设备 `po105.psw02.lax3.tfbnw.net` 测得约 50% 丢包，与常态新加坡节点 `po101.psw01.sin6.tfbnw.net` 的 0% 丢包形成鲜明反差 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)。

Meta 内部抢修推进如下（据官方复盘叙述作相对窗口与机制推演，未公开精确分钟）：

- **远程盲排与双重受阻（相对窗口：15:40 后首个时段，机制推演）**：工程师尝试远程登录骨干设备时发现主运维路径与带外网络全部断联，同时内部诊断与协同工具因权威 DNS 失效而瘫痪，被迫转向外部通信与离线协作确认故障面 [[4]](https://engineering.fb.com/2021/10/04/networking-traffic/outage/) [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
- **现场派遣与物理/硬件加固破冰（相对窗口：16:30–20:30 UTC 区间，机制推演）**：团队派遣人员赶赴数据中心本地调试。由于设施采用多层高强度物理门禁且路由器硬件经防篡改加固，激活应急安全准入协议、完成身份核验并接入本地控制台回滚骨干配置消耗了数小时 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
- **数据中心设施静默与负荷跌落（相对窗口：全黑障期，一手事实）**：长达数小时零外部流量使单个大型数据中心功耗下降数十兆瓦，同时热缓存逐步变冷，为恢复阶段埋下配电与源站双风险 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

### 2.3 第三阶段：骨干复通、路由收敛与分波恢复（21:00–21:30+ UTC）

- **~21:00 UTC（一手观测：Cloudflare、RIPE Labs & Kentik）**：三家机构同步观测到 `AS32934` 恢复 BGP 活动，包括 `129.134.30.0/24` 与 `129.134.30.0/23` 重回全球路由表 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/) [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)。其机理与故障触发互为镜像：现场修复跨数据中心骨干连通性后，原本健康的边缘权威 DNS 节点重新探通核心 DC，随即自动恢复 BGP 宣告 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
- **~21:11 UTC 与 21:17 UTC（一手观测：RIPE Labs & Cloudflare）**：BGPlay 在 21:11 UTC 记录到一次短时路由抖动，Cloudflare 观测到 `AS32934` BGP 重宣告在 21:17 UTC 达到峰值 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/)。
- **21:20–21:30+ UTC（一手观测：Cloudflare、RIPE Labs、Kentik & Meta）**：`facebook.com` 于 21:20 UTC 在 1.1.1.1 恢复解析（公网 DNS 不可用窗口恰好 5 h 30 min），21:28 UTC Cloudflare 确认公网连通与 DNS 整体复原，RIPE BGPlay 确认路由在约 21:30 UTC 趋于稳定 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/)。应用侧，Kentik 监测到 WhatsApp 恢复初期因十亿级用户集中重连引发剧烈延迟尖峰 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)；而 Meta 凭借长期 Storm 容灾演练经验分波放量控载，稳步吸收数十兆瓦功率缺口与冷缓存回源冲击，未引发二次全网崩溃 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

| UTC 时刻（2021-10-04） | 观测层 | 事实记录 | 证据类型与来源 |
|---|---|---|---|
| ~15:39 | 流量 / BGP | 全球 OTT 流量断崖下跌，`129.134.30.0/23` 现撤回尖峰 | 一手观测（Kentik） [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) |
| ~15:40 | BGP / 合成 | `AS32934` BGP 变更达峰，WhatsApp 全球拨测失败并现前期丢包 | 一手观测（Cloudflare / Kentik） [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) |
| ~15:42–15:53:47 | BGP | `129.134.30.0/24` 经约 10 min 高频震荡，15:53:47 全球路径清零 | 一手观测（RIPE Labs） [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/) |
| ~15:50–15:58 | DNS / 路由表 | 15:50 1.1.1.1 失效、15:51 开故障单、15:58 确认两段 `/23` 消失而 `/17` 仍在表 | 一手观测（Cloudflare） [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) |
| 15:45–21:00 | 全栈黑障 | WARP 流量归零、16:30 IPv6 清零、DNS 放大 30 倍；内部带外断联、现场破除物理加固、单 DC 功耗降数十 MW | 外部一手观测 + Meta 复盘相对窗口 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/) |
| ~21:00–21:17 | BGP | 21:00 首批重宣告、21:11 短暂抖动、21:17 BGP 活动达峰 | 一手观测（Cloudflare / RIPE / Kentik） [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/) [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) |
| 21:20–21:30+ | DNS / 设施 | 21:20 DNS 恢复、21:28 公网连通、~21:30 路由趋稳，分波控载消化重连延迟尖峰 | 一手观测（Cloudflare / RIPE / Kentik / Meta） [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/) [[3]](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/) [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

本章拆解把单条配置命令演变为全球级灾难的三组跨层放大与自锁机理，并通过独立复算脚本 `calc/01.py` 给出定量边界（一手复盘未披露的微观参数一律标明「示意」）。

![局部自保健康检查遇上全域骨干断链，触发 BGP 撤回与远程运维自锁完整链路](assets/01-meta-2021-bgp-lockout/fig-03.svg)

### 3.1 机理一：局部自保 BGP 撤回全域共振与远程恢复自锁

状态机中每一条转移边单独看都符合常规工程直觉，连成完整链路后却形成难以脱身的吸收态：

- **S0 → S1（集中控制面单闸失守）**：自顶向下的集中容量管理平台在审计工具漏拦后，以机器速度向全球骨干下发断链指令，一次性切开所有核心数据中心与边缘的私有互联 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) [[11]](https://research.facebook.com/publications/robotron-top-down-network-management-at-facebook-scale/)。
- **S1 → S2（RFC 4786 Anycast 健康检查同步失稳）**：依据 RFC 4786，Anycast 服务常通过本地探活或 BFD（RFC 5880 [[14]](https://datatracker.ietf.org/doc/html/rfc5880)）触发 BGP 前缀撤回，以防止单站点孤岛黑洞 [[7]](https://datatracker.ietf.org/doc/html/rfc4786)。但每个边缘节点都是无全局视野的局部负反馈控制器，看不见全球同伴正同步失联；于是全域共因故障把局部负反馈拧成了全网齐撤的毁灭性共振。
- **S2 → S3（控制面循环依赖与静态稳定性破产）**：权威 DNS 清零叠加带外同域，使系统跌入状态 S3 的顶部自环——远程修复骨干需要运维工具、身份鉴权与带外传输，而这些依赖本身又寄生在已断开的骨干与已消失的内部域名上 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) [[13]](https://blog.apnic.net/2021/10/07/opinion-learning-from-facebooks-mistakes/)。AWS Builders' Library 提出的静态稳定性原则早已警示：处于故障态的系统绝不能依赖自身控制面去完成恢复所需的查询与状态变更 [[15]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。

![单条维护命令跨四层放大，演变为全球 30x DNS 风暴与兆瓦级负荷骤降](assets/01-meta-2021-bgp-lockout/fig-04.svg)

#### 定量复算 A：恢复通道共因自锁概率、MTTR 拆解与多道校验机制（`calc/01.py` 模型 3）

在 `calc/01.py` 模型 3 中，以耦合架构总 MTTR 对齐 15:39–21:24 UTC 约 345 min 实测窗口，用示意失效率与分段耗时对比两种恢复架构：

1. **条件远程自锁概率 $`P(\text{lockout} \mid E_{\text{bb}})`$**：给定全球骨干发生全域断链事件 $`E_{\text{bb}}`$，耦合架构下 OOB 与内部 DNS 共域，条件远程自锁概率为 100.0%。若拆入独立故障域——设单运营商独立 OOB 失效率 $`q_{\text{oob}} = 0.01`$（示意）、独立应急认证失效率 $`q_{\text{auth}} = 0.01`$（示意）、静态 IP / 外部次级 DNS 失效率 $`q_{\text{dns}} = 0.005`$（示意）：

$$P(\text{lockout} \mid E_{\text{bb}}) = 1 - (1 - q_{\text{oob}})(1 - q_{\text{auth}})(1 - q_{\text{dns}})$$

   单链路独立 OOB 将远程自锁概率降至 2.48%；若采用异构双运营商 OOB（独立光纤 + 蜂窝，假设独立失效 $`q_{\text{oob,dual}} = 0.01^2 = 0.0001`$），条件自锁概率进一步压降至 1.50%。
2. **MTTR 拆解对照（示意拆解）**：耦合架构物理抢修合计 345 min（远程盲排与工具失明 45 min + 现场派遣与突破多层物理/硬件加固 180 min + 本地串口确认并回滚 75 min + 路由收敛与分波爬坡 45 min）；独立带外 Break-Glass 架构合计 50 min（外部合成告警定界 10 min + 独立 OOB 应急登录 5 min + 远程串口回滚 15 min + 收敛与分波爬坡 20 min），总恢复时间缩短 85.5%。
3. **防御纵深变更校验**：单道命令审计工具若存在 $`q_1 = 0.05`$（5.0%，示意）的缺陷漏拦概率，则每 20 次高危异常命令就可能逃逸一次；叠加分平面灰度隔离（$`q_2 = 0.02`$，示意）与路由器本地最大撤回比例熔断（$`q_3 = 0.01`$，示意）三道独立校验机制后：

$$P_{\text{escape,3}} = q_1 \cdot q_2 \cdot q_3 = 0.05 \times 0.02 \times 0.01 = 0.001\%$$

   全域清零逃逸风险下降 5,000 倍。软件工具无法做到绝对无缺陷，只有靠异构独立防线的概率乘积才能守住全局安全底线。

---

### 3.2 机理二：权威 DNS 撤回引发 30 倍公网递归风暴与 10 秒超时队列

权威前缀清零后，故障冲击通过公网递归解析器迅速外溢。常态下，正向缓存 TTL 拦截了绝大多数重复查询（RFC 1034 [[10]](https://datatracker.ietf.org/doc/html/rfc1034)）。一旦权威服务器失联，防波堤瞬间发生三重共振：第一，未命中缓存的上游探测在无路由或边缘丢包下只能等待长达 10 s 的 DNS 超时上限，单个请求驻留时长较常态 20 ms 拉长 500 倍 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)；第二，终端 App 不甘心接受 `SERVFAIL` 而激进自动重试，叠加人类用户反复刷新与重启应用，把 1.1.1.1 查询量推至常态 30 倍 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)；第三，RFC 2308 规定 `SERVFAIL` 负缓存不得超过 5 分钟 [[16]](https://datatracker.ietf.org/doc/html/rfc2308)，缺乏短周期负缓存与在途合并的解析器会在几秒内被并发槽位拖垮。

#### 定量复算 B：30 倍查询放大、利特尔法则与 1.2 万亿人分钟（`calc/01.py` 模型 1）

以 Cloudflare 实测的 30x 放大与 10 s 超时 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)、Kentik 的 35 亿用户 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/) 为一手锚点，配合清晰示意参数复算如下：

1. **端侧重试放大分解**：设常态正向 TTL 为 $`T_{\text{pos}} = 300\text{ s}`$（示意），故障期 `SERVFAIL` 在客户端零缓存，App 后台重试平均间隔 $`t_{\text{app}} = 15\text{ s}`$（示意），用户手动刷新平均间隔 $`t_{\text{human}} = 30\text{ s}`$（示意）：

$$A_{\text{DNS}} = T_{\text{pos}} \cdot \left(\frac{1}{t_{\text{app}}} + \frac{1}{t_{\text{human}}}\right) = 300 \times \left(\frac{1}{15} + \frac{1}{30}\right) = 20.0 + 10.0 = 30.0\times$$

   自动重连贡献 20.0 倍、人工刷新叠加 10.0 倍，精确合成 30.0 倍查询风暴。
2. **单个递归 POP 上游并发对比（利特尔法则 $`L = \lambda \cdot W`$）**：设单 POP 常态承接 Meta 系域名 $`\lambda_0 = 2{,}000\text{ qps}`$（示意）、命中率 99%、上游 RTT $`W_{\text{ok}} = 0.02\text{ s}`$（示意），则常态上游未命中仅 20.0 qps，在途并发 $`L_0 = 20.0 \times 0.02 = 0.4`$。故障期入站飙至 60,000.0 qps 且上游超时 $`W_{\text{to}} = 10.0\text{ s}`$：
   - **朴素解析器（无负缓存与在途合并）**：$`L_{\text{naive}} = 60{,}000 \times 10.0 = 600{,}000.0`$ 个在途并发槽位，较常态暴增 1,500,000 倍，瞬间耗尽端口与内存。
   - **现代聚合解析器（30 s `SERVFAIL` 缓存 + 在途合并）**：设 POP 内热点 Meta 系域名数 $`K = 200`$（示意），每域名至多每 $`30 + 10 = 40\text{ s}`$ 回源探测一次，上游探测速率骤降至 5.0 qps，在途并发仅 $`L_{\text{coalesced}} = 5.0 \times 10.0 = 50.0`$（较朴素架构降低 12,000 倍），客户端遭遇 10 s 超时等待的占比仅 $`5.0 / 60{,}000 = 0.0083\%`$。这定量解释了为何 1.1.1.1 在 30 倍洪峰下仍能把绝大多数查询稳在 10 ms 内，而仅有极小部分尾部请求抬升 p95/p99 延迟 [[2]](https://blog.cloudflare.com/october-2021-facebook-outage/)。
3. **全球中断人分钟数**：按 35 亿合并用户计算，345 min 核心窗口对应 1.208 万亿人分钟（360 min 对应 1.26 万亿人分钟），与 Kentik「超过 1.2 万亿人分钟（1.2 tera-lapse）」口径一致 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)。

| 指标 | 常态基线（示意） | 故障期 · 朴素解析器 | 故障期 · 聚合+30s 负缓存 | 变化幅度 |
|---|---|---|---|---|
| 单 POP 入站查询速率 | 2,000.0 qps | 60,000.0 qps | 60,000.0 qps | 30.0x（对齐一手观测） |
| 上游穿透速率 | 20.0 qps | 60,000.0 qps | 5.0 qps | 聚合压低 12,000.0x |
| 上游驻留时长 | 0.02 s | 10.0 s | 10.0 s | 超时放大 500.0x |
| 上游在途并发槽位 | 0.4 | 600,000.0 | 50.0 | 朴素暴增 1,500,000.0x；聚合降 12,000.0x |
| 客户端命中 10 s 超时占比 | 0% | 100% | 0.0083% | 解释绝大多数查询维持 <10 ms |

---

### 3.3 机理三：恢复期数十兆瓦功率爬坡与冷缓存回源雪崩

骨干网复通的瞬间，系统其实面临第二场高危考验 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)：

1. **机房配电侧的兆瓦级阶跃冲击**：数据中心采用树状层级配电架构 [[17]](https://engineering.fb.com/2021/12/16/data-center-engineering/power-loss-siren/)。持续数小时零外部流量令单个数据中心功耗下降数十兆瓦，冷机与风机转入低负荷态 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。Meta 的 Dynamo 功耗管理研究曾披露，突发功率尖峰会在 6 个月内制造 18 起潜在供电断电险情 [[18]](https://research.facebook.com/publications/dynamo-facebooks-data-center-wide-power-management-system/)；Power Loss Siren 亦证实电压跌落引起的电流尖峰会直接触发断路器跳闸 [[17]](https://engineering.fb.com/2021/12/16/data-center-engineering/power-loss-siren/)。若瞬间全量放行全球流量，数百万颗 CPU 从怠速同时冲顶将直接冲击变压器、UPS 与制冷响应上限。
2. **软件侧的冷缓存穿透放大与重连洪峰**：近 6 小时停流令热内存缓存普遍失效。命中率从 98% 降至 92%，回源比例就从 2% 跃升至 8%（4.0 倍读放大）；叠加全球十亿级终端同步重建会话与拉取消息（Kentik 观测到 WhatsApp 恢复瞬间出现剧烈延迟尖峰 [[6]](https://www.kentik.com/blog/facebooks-historic-outage-explained/)），一步全开极易把后端数据库瞬间打崩。

#### 定量复算 C：一步硬切 vs 5 波渐进恢复（`calc/01.py` 模型 2）

以单个超大规模园区为对象（以下功耗、爬坡上限与命中率为示意参数，锚定官方「数十兆瓦」功耗跌落 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)）：设峰值 IT 负载 $`P_{\text{peak}} = 60.0\text{ MW}`$、零外部流量底噪 $`P_{\text{idle}} = 24.0\text{ MW}`$，功率跌落 $`\Delta P = 36.0\text{ MW}`$，安全爬坡上限 $`R_{\text{safe}} = 3.0\text{ MW/min}`$（峰值 5%/min）；热缓存命中率 $`h_{\text{warm}} = 98\%`$，冷缓存初始命中率 $`h_{\text{cold}} = 92\%`$，重连积压倍率 $`1.5\times`$。冷缓存单独回源放大倍数为：

$$\beta_{\text{cold}} = \frac{1 - h_{\text{cold}}}{1 - h_{\text{warm}}} = \frac{1 - 0.92}{1 - 0.98} = 4.0\times$$

- **策略 A（1 分钟全量硬切 BGP）**：功率爬坡飙至 36.00 MW/min（安全上限的 12.0 倍），源站瞬时承受 $`4.0 \times 1.5 = 6.00\times`$ 常态负载，触发配电保护与缓存二级雪崩。
- **策略 B（参照 Storm / Kraken / Maelstrom 体系的 5 波渐进恢复）**：按 `10% → 25% → 50% → 75% → 100%` 每波 4.0 min（共 20.0 min）放量。随着前序波次预热缓存，第 $`k`$ 波入场缓存命中率按 $`h_k = h_{\text{warm}} - (h_{\text{warm}} - h_{\text{cold}}) e^{-(k - 1)/1.5}`$（示意）回升，重连积压按 $`1 + 0.5 e^{-(k-1)/1.2}`$（示意）衰减：

| 恢复波次 | 目标流量比例 | 本波功率增量 | 波末园区功率 | 本波功率爬坡率 | 波初缓存命中率 | 源站相对常态负载 |
|---|---|---|---|---|---|---|
| 策略 A（1 min 硬切） | 100.0% | +36.0 MW | 60.0 MW | 36.00 MW/min（12.0x 安全限） | 92.00% | 6.00x（过载崩塌） |
| 第 1 波（0–4 min） | 10.0% | +3.6 MW | 27.6 MW | 0.90 MW/min | 92.00% | 0.60x |
| 第 2 波（4–8 min） | 25.0% | +5.4 MW | 33.0 MW | 1.35 MW/min | 94.92% | 0.77x |
| 第 3 波（8–12 min） | 50.0% | +9.0 MW | 42.0 MW | 2.25 MW/min | 96.42% | 0.98x |
| 第 4 波（12–16 min） | 75.0% | +9.0 MW | 51.0 MW | 2.25 MW/min | 97.19% | 1.10x |
| 第 5 波（16–20 min） | 100.0% | +9.0 MW | 60.0 MW | 2.25 MW/min | 97.58% | 1.23x |

只需多付出 20.0 min 的受控爬坡窗口，最大功率爬坡就被锁在 2.25 MW/min（安全上限的 75.0%），全过程源站峰值仅 1.23 倍常态。这正是 Kraken 实时流量压测 [[19]](https://www.usenix.org/conference/osdi16/technical-sessions/presentation/veeraraghavan)、Maelstrom 机房排空 [[5]](https://www.usenix.org/conference/osdi18/presentation/veeraraghavan) 与 Storm 演练体系在事故下半场交出的硬核答卷。

---

## 第 4 章 · 反事实推演

工程防线从不免费。本章所有结论均属基于前述机理与 `calc/01.py` 的假设推演，选取四个关键时间锚点，逐一检验「提前布防某道保护机制能在哪一层截断级联、要付多大代价、会引入何种新失效模式」。

![四个时间锚点提前布防独立保护机制，可将近 6 小时失联压至局部抖动或 50 分钟内恢复](assets/01-meta-2021-bgp-lockout/fig-05.svg)

### 4.1 锚点一（T-7d 架构评审）：物理异构双链路 OOB + 外部独立运维域

- **假设改造**：将「生产骨干全灭且 `AS32934` DNS 全撤」纳入架构红线，为核心数据中心与骨干节点建设零共享光纤的异构双链路带外网络（独立运营商光纤 + 4G/5G 蜂窝），应急跳板、串口服务器与回滚仓库绑定静态 IP 及第三方独立权威 DNS，并常态演练离线硬件密钥认证。
- **截断层级与推演效果**：不阻止 T+0 断流，但在状态机 S2 → S3 处彻底剪断自锁环。按 `calc/01.py` 模型 3，条件远程自锁概率由 100.0% 降至 1.50%（示意），跳过约 180 min 物理派遣与校验机制破冰，总 MTTR 从 345 min 压至约 50 min（降幅 85.5%）。
- **工程代价与新失效模式**：长期维护全球数十座机房的独立运营商合同、串口跳板与静态配置漂移治理成本高昂；同时，暴露在主安全边界之外的独立带外入口会扩大攻击面，若长期闲置缺乏断网实战检验，或因合规便利重新接回内部 SSO，就会悄然退化为事故时静默失效的伪带外。

### 4.2 锚点二（T+0 触发瞬间）：四平面串行灰度 + 路由器本地撤回熔断

- **假设改造**：依托 Express Backbone 原生四平行平面隔离设计 [[9]](https://engineering.fb.com/2017/05/01/data-center-engineering/building-express-backbone-facebook-s-new-long-haul-network/)，强制全局容量评估与维护按 Plane 1 → 4 串行执行且每平面等待外部遥测校验；同时在路由器本地植入与中心审计异构的硬熔断——单次提交关闭超过 25% 活跃骨干接口或核心 BGP 会话即拒绝执行并回滚。
- **截断层级与推演效果**：将事故直接截断在第 1 层（骨干控制面）。即便审计工具漏拦，故障半径仍被锁死在 1/4 骨干平面，其余 3 个平面维系核心连通与边缘探活，权威 DNS 零撤回。三道独立校验机制将全域清零逃逸率从 5.0% 压至 0.001%（下降 5,000 倍，示意）。
- **工程代价与新失效模式**：全球维护周期成倍拉长，且其余 3 个平面须常态预留至少 33% 跨洲带宽冗余（峰值利用率封顶 75%），显著推高海底光缆资本支出；此外，过于僵硬的本地静态熔断阈值在真正需要紧急大规模隔离（如遏制真实路由泄露或安全入侵）时可能反过来掣肘止血，必须配套双人复核的显式覆盖机制。

### 4.3 锚点三（T+15min 止血窗口）：权威 DNS 撤回全局下限 + 公网 Serve-Stale

- **假设改造**：为边缘权威 DNS 的自动撤回逻辑增设全局最低存活宣告阈值，并将内部应急运维域与面向消费者的业务域在权威解析和 ASN 层面彻底解耦（内部域由外部次级权威 DNS 托管）；同时推动公网递归解析器启用 RFC 8767 过期缓存备用保护（Serve-Stale） [[20]](https://datatracker.ietf.org/doc/html/rfc8767)，在权威超时不可达时于宽限期内返回刚过期的有效 IP 而非 `SERVFAIL`。
- **截断层级与推演效果**：把级联截断在第 2 至第 3 层（边缘 DNS → 公网递归）。外部托管的内部运维域保住了监控、工单与应急文档解析，大幅缩短诊断盲区；公网侧的 Serve-Stale 则避免客户端陷入 `SERVFAIL` 死循环，显著削减 30 倍递归解析风暴对全球公共 DNS 的外溢伤害。
- **工程代价与新失效模式**：边缘节点感知全球存活数需要极低耦合的跨站协调状态，跨厂商托管内部域也增加区域同步与 DNSSEC 密钥轮换负担；更棘手的是，当后端全线不可达时，强行维持业务域解析或返回过期 IP 会把海量 TCP/TLS 握手流量持续导向边缘机房，将 DNS 层 `SERVFAIL` 转化为边缘接入层的连接超时与 503 洪峰，因此业务域与运维域必须严格分治。

### 4.4 锚点四（T+5h 恢复爬坡）：反向对照——若放弃分波而一步全量硬切

- **假设改造（反向对照）**：本锚点反推 Meta 当天实际做对的决策——如果 21:00 UTC 骨干刚一复通，团队在巨大舆论压力下选择 1 分钟内全量恢复所有 BGP 宣告与业务流量，结局如何？
- **推演后果**：按 `calc/01.py` 模型 2，单座 36 MW 功率低谷园区将承受 36.00 MW/min（安全上限 12.0 倍）的功率突跃，直逼配电断路器与冷机跳闸红线；冷缓存（92% 命中率）叠加 1.5 倍重连积压把源站推至 6.00 倍常态负载，极易引爆二次全网雪崩，把 6 小时事故拖成 10 小时以上的反复拉锯。
- **工程代价与新失效模式**：渐进放量需要提前建设全局流量阀门并顶住额外约 20 min 爬坡期的舆论压力；若分波未按地域均衡，首批开放区域可能吸走全球跨区溢出重试而局部打满，须配合边缘精确限流与地域亲和策略。

---

## 第 5 章 · 回归 SRE 正传的工程落点

本书聚焦跨层事故全景解剖，具体排障指令、BGP 策略模板、带外应急清单与配电算术模型沉淀在 12 本 SRE 正传对应卷册中。面对「全局路由撤回、控制面自锁与冷启动功率爬坡」问题，可按下图路径直接索引对应章节。

![当控制面与权威 DNS 同步失联时，按带外独立性与功率缓存余量分流抢修路径](assets/01-meta-2021-bgp-lockout/fig-06.svg)

### 5.1 网络与边缘层：截断 BGP 共振撤回与 30 倍 DNS 重试风暴

- **公网 BGP 与 Anycast 健康联动**：参见 `NET-11` [公网 BGP 与 Anycast 接入](https://zyaochen.github.io/sre-network/11-internet-bgp-anycast/)，详解 RFC 4271 路由撤回收敛、Anycast 防黑洞与「全局最低存活宣告下限」及边界最大前缀撤回熔断设计。
- **跨数据中心骨干多平面隔离**：参见 `NET-10` [跨数据中心骨干互联与 SRv6](https://zyaochen.github.io/sre-network/10-dci-backbone-srv6/)，对应 Express Backbone 四平面物理隔离、段路由与单平面维护摘除的跨洲冗余核算。
- **全球权威 DNS 容灾与 Serve-Stale**：参见 `EDGE-02` [DNS 与全球流量调度](https://zyaochen.github.io/sre-edge/02-dns-global-traffic-routing/)，拆解自有 ASN 单点风险、跨厂商次级权威 DNS（尤其是内部应急运维域独立托管）、RFC 2308 负缓存上限与 RFC 8767 过期缓存备用保护。
- **客户端重试风暴治理**：参见 `EDGE-14` [客户端重试退避与弱网降级](https://zyaochen.github.io/sre-edge/14-client-retry-backoff-degradation/)，针对 30 倍查询放大给出端侧带随机抖动（Jitter）指数退避、客户端熔断与全局重试预算落地规范。

### 5.2 平台、安全与观测层：打破恢复通道的循环依赖

- **独立带外与 Break-Glass 逃生舱**：参见 `PLT-08` [Break-Glass 应急交付与逃生通道](https://zyaochen.github.io/sre-platform/08-break-glass-emergency-delivery/)，涵盖异构双运营商 OOB、静态 IP 应急手册、离线凭证保管及常态断网演练，防止带外退化为伪带外。
- **特权跳板与安全加固和恢复效率的权衡**：参见 `SEC-13` [堡垒机、SSH 与特权审计](https://zyaochen.github.io/sre-security/13-bastion-ssh-audit/)，回应 Meta 复盘结尾关于「日常防入侵加固 vs 自误事故恢复耗时」的权衡 [[1]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)，设计离线双人复核与本地硬件安全密钥接管流程。
- **独立于生产平面的元监控**：参见 `OBS-05` [元监控平面与监控自身故障域](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/)，说明如何在生产骨干与自有 DNS 之外布设异云合成探针、外部 BGP 路由观测与独立带外告警通路，消除故障前 15 分钟的观测盲区。

### 5.3 控制、变更与设施层：封顶变更半径与受控冷启动爬坡

- **自动化调谐与变更爆炸半径封顶**：参见 `CTL-12` [自动化调谐与变更爆炸半径控制](https://zyaochen.github.io/sre-control/12-reconcile-automation-blast-radius/) 与 `SRE-09` [变更管理与安全发布](https://zyaochen.github.io/sre-runbook/09-change-management/)，落实只读评估与生产写路径隔离、多道异构变更校验与高危操作仿真校验。
- **区域冷启动与分波放量编排**：参见 `PLT-20` [区域冷启动与自举恢复](https://zyaochen.github.io/sre-platform/20-regional-cold-start-bootstrap/)，对照 Storm / Maelstrom 分波恢复实践，提供冷缓存穿透倍率核算、分波权重推进表与边缘限流配合方案。
- **配电功率预算与动态功耗封顶**：参见 `FAC-03` [机架与园区配电功率预算](https://zyaochen.github.io/sre-facility/03-rack-power-budget/) 与 `CTL-17` [数据中心动态功耗封顶控制](https://zyaochen.github.io/sre-control/17-power-capping-control/)，结合 Dynamo 与 Power Loss Siren 工程思想，校核停流恢复期 MW/min 安全爬坡上限与冷却热响应窗口，确保恢复动作本身不再触发二次停电。

| 事故暴露的脆弱环节 | 所属基础设施层 | 精确回链 SRE 正传章节 | 核心工程手段 |
|---|---|---|---|
| 骨干评估命令绕过审计致全域断链 | Control / Network | `CTL-12` / `NET-10` / `SRE-09` | 读写路径隔离、四平面串行灰度、本地撤回熔断 |
| 边缘权威 DNS 探活失联同步全撤 BGP | Network / Edge | `NET-11` / `EDGE-02` | 撤回全局存活下限、独立次级权威 DNS、Serve-Stale |
| 端侧重试与人工刷新叠加 30 倍解析风暴 | Edge / Control | `EDGE-14` / `EDGE-02` | 指数退避加抖动、短周期 `SERVFAIL` 缓存、在途合并 |
| 主网与带外同域断联、内部工具随 DNS 失明 | Platform / Obs / Sec | `PLT-08` / `OBS-05` / `SEC-13` | 异构双运营商 OOB、静态 IP 与离线鉴权、异云元监控 |
| 单 DC 功耗降数十 MW 与冷缓存恢复险情 | Facility / Platform / Ctrl | `PLT-20` / `FAC-03` / `CTL-17` | 5 波渐进放量预热、MW/min 爬坡限速与动态功耗封顶 |

---

## 参考文献

[1] Santosh Janardhan, "More details about the October 4 outage", Engineering at Meta, 2021-10-05 [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[2] Celso Martinho and Tom Strickx, "Understanding how Facebook disappeared from the Internet", Cloudflare Blog, 2021-10-04 [https://blog.cloudflare.com/october-2021-facebook-outage/](https://blog.cloudflare.com/october-2021-facebook-outage/)

[3] Alun Davies, Rene Wilhelm, Emile Aben, and Daniel Karrenberg, "Facebook Down and Out in BGPlay", RIPE Labs, 2021-10-05 [https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/](https://labs.ripe.net/author/alun_davies/facebook-down-and-out-in-bgplay/)

[4] Santosh Janardhan, "Update about the October 4th outage", Engineering at Meta, 2021-10-04 [https://engineering.fb.com/2021/10/04/networking-traffic/outage/](https://engineering.fb.com/2021/10/04/networking-traffic/outage/)

[5] Kaushik Veeraraghavan et al., "Maelstrom: Mitigating Datacenter-level Disasters by Draining Interdependent Traffic Safely and Efficiently", USENIX OSDI 2018 [https://www.usenix.org/conference/osdi18/presentation/veeraraghavan](https://www.usenix.org/conference/osdi18/presentation/veeraraghavan)

[6] Doug Madory, "Facebook's historic outage, explained", Kentik Blog, 2021-10-05 [https://www.kentik.com/blog/facebooks-historic-outage-explained/](https://www.kentik.com/blog/facebooks-historic-outage-explained/)

[7] J. Abley and K. Lindqvist, "RFC 4786: Operation of Anycast Services", IETF, 2006 [https://datatracker.ietf.org/doc/html/rfc4786](https://datatracker.ietf.org/doc/html/rfc4786)

[8] P. Lapukhov, A. Premji, and J. Mitchell, "RFC 7938: Use of BGP for Routing in Large-Scale Data Centers", IETF, 2016 [https://datatracker.ietf.org/doc/html/rfc7938](https://datatracker.ietf.org/doc/html/rfc7938)

[9] Mikel Jimenez Fernandez and Henry Kwok, "Building Express Backbone: Facebook's new long-haul network", Engineering at Meta, 2017-05-01 [https://engineering.fb.com/2017/05/01/data-center-engineering/building-express-backbone-facebook-s-new-long-haul-network/](https://engineering.fb.com/2017/05/01/data-center-engineering/building-express-backbone-facebook-s-new-long-haul-network/)

[10] P. Mockapetris, "RFC 1034: Domain Names - Concepts and Facilities", IETF, 1987 [https://datatracker.ietf.org/doc/html/rfc1034](https://datatracker.ietf.org/doc/html/rfc1034)

[11] Yu-Wei Eric Sung, Xiaozheng Tie, Starsky H.Y. Wong, and Hongyi Zeng, "Robotron: Top-down Network Management at Facebook Scale", ACM SIGCOMM 2016 / Meta Research [https://research.facebook.com/publications/robotron-top-down-network-management-at-facebook-scale/](https://research.facebook.com/publications/robotron-top-down-network-management-at-facebook-scale/)

[12] Y. Rekhter, T. Li, and S. Hares, "RFC 4271: A Border Gateway Protocol 4 (BGP-4)", IETF, 2006 [https://datatracker.ietf.org/doc/html/rfc4271](https://datatracker.ietf.org/doc/html/rfc4271)

[13] Geoff Huston, "Opinion: Learning from Facebook's mistakes", APNIC Blog, 2021-10-07 [https://blog.apnic.net/2021/10/07/opinion-learning-from-facebooks-mistakes/](https://blog.apnic.net/2021/10/07/opinion-learning-from-facebooks-mistakes/)

[14] D. Katz and D. Ward, "RFC 5880: Bidirectional Forwarding Detection (BFD)", IETF, 2010 [https://datatracker.ietf.org/doc/html/rfc5880](https://datatracker.ietf.org/doc/html/rfc5880)

[15] Becky Weiss and Mike Furr, "Static stability using Availability Zones", AWS Builders' Library [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[16] M. Andrews, "RFC 2308: Negative Caching of DNS Queries (DNS NCACHE)", IETF, 1998 [https://datatracker.ietf.org/doc/html/rfc2308](https://datatracker.ietf.org/doc/html/rfc2308)

[17] Raghunathan Modoor Jagannathan, Sulav Malla, and Parimala Kondety, "Power Loss Siren: Making Meta resilient to power loss events", Engineering at Meta, 2021-12-16 [https://engineering.fb.com/2021/12/16/data-center-engineering/power-loss-siren/](https://engineering.fb.com/2021/12/16/data-center-engineering/power-loss-siren/)

[18] Qiang Wu et al., "Dynamo: Facebook's Data Center-Wide Power Management System", ACM/IEEE ISCA 2016 / Meta Research [https://research.facebook.com/publications/dynamo-facebooks-data-center-wide-power-management-system/](https://research.facebook.com/publications/dynamo-facebooks-data-center-wide-power-management-system/)

[19] Kaushik Veeraraghavan et al., "Kraken: Leveraging Live Traffic Tests to Identify and Resolve Resource Utilization Bottlenecks in Large Scale Web Services", USENIX OSDI 2016 [https://www.usenix.org/conference/osdi16/technical-sessions/presentation/veeraraghavan](https://www.usenix.org/conference/osdi16/technical-sessions/presentation/veeraraghavan)

[20] D. Lawrence, W. Kumari, and P. Sood, "RFC 8767: Serving Stale Data to Improve DNS Resiliency", IETF, 2020 [https://datatracker.ietf.org/doc/html/rfc8767](https://datatracker.ietf.org/doc/html/rfc8767)

---

下一篇：[PM-02](./02-cloudflare-2019-waf-regex.md) · [目录](./README.md)
