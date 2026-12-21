# PM-13｜数据面与亚稳态｜Slack 2021 复工瘫痪：TGW 丢包、反向缩容与资源供给亚稳态

> 2021 年 1 月 4 日新年复工首日，Slack 全球停摆 3 小时 43 分钟，表面起因是一台 AWS Transit Gateway 面对节后冷缓存洪峰未能及时自动扩容，真正把局部丢包锁死成全站瘫痪的，却是随后 15 分钟内三条本意救场的自动化回路互相撕咬。当 I/O 阻塞把 Apache 工作线程全部钉死、CPU 利用率反而跌破阈值时，自动缩容先把正在排障的工程师连机带人踢下线，紧接着的 1,200 台暴冲扩容又击穿供给服务文件描述符上限与云 API 配额，用数百台未验收的僵尸 EC2 把 ASG 彻底塞满。

## 核心结论

- **隔离假象与隐藏共因单点**：Slack 为精细隔离安全域与变更面，将业务服务、指标存储、监控看板与供给编排拆分在多个 AWS 账号与 VPC 中，却经由同一个托管 AWS Transit Gateway（TGW）做跨 VPC 互联[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[2]](https://docs.aws.amazon.com/vpc/latest/tgw/what-is-transit-gateway.html)。多 VPC 边界确实清晰了，但在底层转发面上，数据面、可观测面与资源供给面被悄然绑在同一条单一命运走廊上[[3]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。
- **低 CPU 不代表空闲，I/O 阻塞型服务存在反向缩容陷阱**：Web 层采用「CPU 利用率 + Apache 工作线程利用率」双信号自动扩缩容。TGW 丢包触发 TCP 重传与指数退避后，工作线程按 Little 定律迅速 100% 锁死在网络等待上，有效吞吐塌陷反而把纯 CPU 消耗拖到常态的四分之一以下，触发低 CPU 自动缩容，甚至直接销毁了工程师正在 SSH 排障的主机[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[4]](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)。
- **无上限的暴冲扩容就是针对供给面的控制面 DDoS**：15:01–15:15 UTC 14 分钟内，Web 扩缩容试图新增 1,200 台 EC2 实例（每分钟 85.71 台）。负责配置验收的 `provision-service` 同样穿过丢包 TGW，单机任务滞留时间拉长数倍，几分钟内超出 Linux `RLIMIT_NOFILE` 文件描述符上限与 AWS API 速率配额，产出大量无法接流却永久占满 ASG 上限的僵尸实例[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[5]](https://man7.org/linux/man-pages/man2/getrlimit.2.html)。
- **监控失明与资源供给亚稳态把数分钟网络抖动放大成近四小时停摆**：监控看板与指标后端跨 VPC 分置导致初期缺少监控信号，僵尸机占满 ASG 又锁死了拉起健康 Web 实例与新看板的通道，使整点脉冲消退后集群仍被焊死在典型的资源供给亚稳态（Metastable Failure）中[[6]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)[[7]](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)。
- **LB Panic Mode 只能备用保护全灭，且受限于僵尸占比与重试倍率**：17:15 UTC 负载均衡器在探活大面积失败时切入 Panic Mode，忽略健康标签向全量后端均分流量，配合客户端重试让服务恢复为降级可用。定量模型证明，该备用保护只有在清理僵尸并控制重试后才成立，彻底解套仍依赖 18:40 UTC AWS 全可用区手动调大 TGW 容量[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)。

| 维度 | 事故档案核验口径 |
|---|---|
| 发生日期与 UTC 窗口 | 2021-01-04 14:57 UTC（官方 06:57 PST 排查中段 99% 成功率快照，此前已触发告警并介入）至 18:40 UTC（10:40 PST）彻底恢复，自 14:57 UTC 起计约 3 小时 43 分钟 / 223 分钟 |
| 影响范围 | 新年后全球首个工作日，Slack 消息发送、频道加载、工作区接入大面积中断（15:00 UTC 起完全不可用，17:15 UTC 恢复降级可用） |
| 跨越基础设施层 | 云托管跨 VPC 网络（AWS TGW）→ 传输层（TCP 丢包与 RTO）→ 运行时（Apache 线程池）→ 扩缩容与供给面（ASG / `provision-service` / `RLIMIT_NOFILE` / AWS API）→ 可观测面（看板） |
| 直接触发源 | 假期全年最低谷后全球客户端冷缓存并发拉取数据，叠加 15:00 UTC 整点提醒与 cron 高峰；单个 AWS TGW 未能及时自动扩容应对突增 PPS |
| 核心放大器 | 看板跨 TGW 失明缺少监控信号；低 CPU 反向缩容踢断排障 SSH；14 分钟 1,200 台暴冲扩容超出 `provision-service` `RLIMIT_NOFILE` 与 AWS API 配额，僵尸 EC2 填满 ASG 上限 |
| 恢复瓶颈 | `provision-service` 修复与僵尸清理耗时超 1 小时（16:15 UTC），Web 容量补齐再耗 1 小时（17:15 UTC），根因清除等待 AWS 全 AZ 手动扩容 TGW（18:40 UTC） |
| 一手复盘来源 | Slack Engineering 官方复盘 *Slack's Outage on January 4th 2021*[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

### 1.1 多账号多 VPC 隔离与 TGW 隐藏边界

在 2021 年 1 月 4 日之前，Slack 在 AWS 上已经将不同职能的服务群组拆分到多个独立的 AWS 账号与 VPC 中[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。多账号与多 VPC 隔离的初衷清晰而合理：生产 Web、核心消息存储、监控告警与资源供给各自拥有独立的 IAM 权限边界、安全组规则和地址规划，既缩小单点安全与误变更的爆炸半径，也便于多支工程团队独立演进。

然而，当 VPC 数量从几个扩张到数十上百个时，传统点对点 VPC Peering 的路由与连接维护成本按 $`O(N^2)`$ 膨胀。为解决网状互联难题，Slack 采用 AWS 托管的中心辐射型（Hub-and-Spoke）路由枢纽 Transit Gateway（TGW）：每个 VPC 只需挂接一条 Attachment，所有跨账号、跨 VPC 流量统一经由 TGW 转发，路由复杂度降为 $`O(N)`$[[2]](https://docs.aws.amazon.com/vpc/latest/tgw/what-is-transit-gateway.html)。

在日常稳态下，这套架构表现极为顺滑，Slack 消息发送成功率常年高于 99.999%[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。但长期平稳掩盖了一条底层物理约束：云厂商托管的转发枢纽并非无限带宽的透明导线，其底层同样由具备容量上限的转发数据面承载，后台弹性扩容依赖遥测周期、阈值判定与节点调度，存在有限的伸缩斜率。当业务 Web VPC、后端存储 VPC、监控看板 VPC、指标库 VPC 和 `provision-service` VPC 全部汇聚到同一台 TGW 时，逻辑层面的精细隔离在网络转发层反而合成了一处覆盖全栈的共因故障单点[[3]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。

![跨 VPC 共享单 TGW 枢纽把业务、供给与监控绑成共因单点](assets/13-slack-2021-tgw-metastable/fig-01.svg)

图 1 勾勒了这种隐藏耦合：业务视角里彼此独立的五个 VPC，在三层路由视角下全部穿过圆心那一台 AWS TGW。平时各类流量总和远低于 TGW 容量，相安无事；一旦中心枢纽面对突发数据包速率（PPS）开始丢包，业务数据面、排障可观测面与应急供给面会在同一瞬间同步受损。

### 1.2 节后冷缓存洪峰与整点 cron 的阶跃冲击

寻常工作日的早高峰呈现平缓爬坡，跨洲时区自然错峰，且绝大多数常驻客户端本地保留着前一日的频道列表、用户元数据与未读游标，唤醒只需轻量级增量同步。

2021 年 1 月 4 日是圣诞与新年长假后的全球首个标准工作日（周一）。此前长达一两周的假期里，全球企业工作区几乎静默，全站流量处于全年最低谷，底层按需伸缩的网络转发水位也随之回落[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。周一清晨欧美工作时区集中上线，休眠多日的海量客户端因本地状态陈旧或过期，并发发起「冷缓存全量拉取」，令单位用户触发的跨 VPC 查询与网络 PPS 成倍飙升。一夜之间，流量从全年最低谷垂直跃迁至复工峰值。

紧接着，15:00 UTC（美西 07:00 PST、美东 `10:00 EST`）整点到来，大量由用户与集成机器人设定的定时提醒、例会通知与外部 cron 同步齐射[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。冷缓存阶跃把 TGW 推到丢包临界线，整点同步脉冲补上最后一脚，直接击穿了托管 TGW 的自动伸缩响应斜率。

### 1.3 早已埋下的四颗跨层脆弱雷管

除了 TGW 单枢纽外，Slack 自身的运行时、扩缩容、供给面与观测面早已潜伏着四颗相互咬合的雷管：

- **可观测面与业务面共命**：监控看板渲染实例与底层指标数据库（metrics backend）被拆在不同 VPC 中，看板查询必须穿越同一台 TGW[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。平时单机或单业务故障时看板完好，但在跨 VPC 网络本身成为根因的瞬间，预置看板与部分告警会随业务同步失明[[9]](https://sre.google/sre-book/managing-incidents/)。
- **双信号扩缩容缺少冲突否决校验机制**：Web 层运行同步阻塞模型的 Apache 工作线程池（worker threads），同时按「CPU 利用率」和「Apache 工作线程利用率」两个信号执行自动扩缩容[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。常态下两者同涨同落，但当跨 VPC 丢包把工作线程 100% 锁死在网络等待上时，每秒完成计算的请求暴跌，CPU 利用率反而跌破缩容线。缺少互斥否决时，CPU 回路会把全员堵死误判为集群空闲并开始反向砍节点。
- **暴冲扩容直连未经压测的脆弱供给面**：Web 层扩缩容允许在 14 分钟内连续发射 1,200 台新 EC2 的扩容脉冲，但新机接流前必须经过 `provision-service` 完成配置与验收。`provision-service` 既同走丢包 TGW，又受限于 Linux `RLIMIT_NOFILE` 打开文件描述符上限和 AWS API 速率配额，且从未经历过高丢包叠加百台每分钟的破坏性压测[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[5]](https://man7.org/linux/man-pages/man2/getrlimit.2.html)。把灾时恢复寄托在动态大规模造机上，直接违背了静态稳定性（Static Stability）原则[[10]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。
- **EC2 存活计数与业务验收状态脱钩**：AWS Auto Scaling Group（ASG）只按虚拟机是否 `running` 来计算容量，不关心应用配置是否验收通过。Slack 虽已把 ASG `MaxSize` 设在远超日常峰值的安全水位，但 `provision-service` 崩溃后，海量半成品僵尸 EC2 迅速占满上限，反过来封死了拉起健康 Web 节点与替代监控看板的通道[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

---

## 第 2 章 · 逐分钟全栈时间线

本章所有精确时刻均由 Slack Engineering 官方复盘披露的太平洋标准时间（`PST = UTC-8`）精确换算为 `UTC = PST + 8 h`[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。凡官方交代了因果顺序但未披露单分钟时间戳的细节，一律按窗口或「机制推演」标注，绝不杜撰未公布的精确时刻。

![14:57–18:40 UTC 全栈时间线：TGW 丢包引发三重自锁，3 小时 43 分后靠手动扩容解套](assets/13-slack-2021-tgw-metastable/fig-02.svg)

### 2.1 14:57 UTC 前后：告警接入、看板失联与 99% 发送成功率快照

- **14:57 UTC（官方 06:57 PST）前及快照时刻 · 外部监控告警接入与 99% 成功率节点**：复工冷缓存洪峰冲击 TGW 承载线后，外部合成监控率先触发告警，值班团队启动事故响应、回滚近期变更并升级至 AWS；截至 14:57 UTC（06:57 PST）排查中段快照，Slack 仍未宕机，消息发送成功率维持在 99%（常态 >99.999%，失败率已放大超三个数量级）[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。
- **同步排查窗口 · 监控看板与告警面不可用**：值班 SRE 接入响应的第一时间发现预置监控看板与部分告警服务打不开。底层指标后端仍在工作，但看板实例与指标库分处不同 VPC，中间正是丢包中的 TGW[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。失去预置聚合看板后，团队被迫改用原始查询与逐台主机排查，拖慢了将根因定位到网络层的速度。

### 2.2 15:00 UTC：整点 cron 齐射压垮 Apache 线程池

- **15:00 UTC（官方 07:00 PST）· 整点小高峰引发全站不可用**：全球定时提醒与 cron 作业在整点准时触发例行小高峰，叠加 TGW 持续丢包，瞬间击垮 Web 层[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。
- **机制推演（15:00 UTC 瞬间）· 线程池耗尽与重试共振**：每笔 Web 请求经由 TGW 访问后端微服务时频繁遭遇丢包与 TCP 重传退避，单请求等待耗时从数十毫秒飙升至数百毫秒乃至数秒。按 Little 定律，固定大小的 Apache 工作线程池迅速 100% 占满，后续请求大面积超时并激发客户端重试，Slack 从 1% 报错跌入彻底不可用[[4]](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)。

### 2.3 15:00–15:15 UTC：十五分钟三重自动化正反馈互殴

在工程师穿透监控缺失之前，三套自动化机制在 15 分钟内依次引爆并互相喂养[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)：

- **第一重反噬 · 低 CPU 反向缩容踢断排障 SSH**：Apache 工作线程全员卡在 I/O 等待上，单机 CPU 利用率反而一路走低。Web 层基于 CPU 的缩容规则误判集群空闲，开始批量销毁 Web 实例，甚至把正在 SSH 登录主机排查的工程师连机带人踢下线。团队被迫优先手工关闭自动缩容，才止住自残。
- **第二重反噬（15:01–15:15 UTC，官方 07:01–07:15 PST）· 14 分钟暴冲扩容 1,200 台超出供给面**：紧接着工作线程满载信号触发剧烈扩容，14 分钟内试图为 Web 层新增 1,200 台实例（每分钟 85.7 台）。负责配置与验收新机的 `provision-service` 同走丢包 TGW，连接变慢导致任务堆积，迅速超出 Linux 打开文件数上限（`RLIMIT_NOFILE`）与 AWS API 配额上限，供给服务瘫痪[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[5]](https://man7.org/linux/man-pages/man2/getrlimit.2.html)。
- **第三重反噬（延续至 16:15 UTC）· 僵尸 EC2 塞满 ASG 最大上限**：大量新 EC2 实例已创建进入 `running` 状态，却因 `provision-service` 崩溃而永远无法验收接流。这批僵尸机挤占了远超日常峰值的 ASG 最大容量上限，导致健康 Web 新机与替代监控看板新实例全被挡在门外。

### 2.4 16:15–17:15 UTC：供给复苏与 LB Panic Mode 临时破局

- **16:15 UTC（官方 08:15 PST）· `provision-service` 修复恢复**：经历约一小时的抢修与僵尸清理后，`provision-service` 恢复可用，健康的 Web 实例开始缓慢补入集群，但由于底层 TGW 仍在丢包，上线节奏依然偏慢[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。
- **17:15 UTC（官方 09:15 PST）· 凑够基础容量，Panic Mode 撑起降级可用**：又过一小时，Web 层凑齐基本节点规模。尽管负载均衡器对 Web 层的健康检查失败率依然极高，但靠 LB 的 Panic Mode（当海量后端探活失败时忽略健康标签向全量后端分流）叠加客户端重试，服务避免了严格摘除引发的幸存机过载全灭，从长达 2 小时 15 分钟的完全宕机恢复为「降级可用」[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)[[11]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)。

### 2.5 18:40 UTC：AWS 全 AZ 手动扩容 TGW，彻底恢复

- **18:40 UTC（官方 10:40 PST）· 根因清除**：AWS 工程师经内部监控确认单个 TGW 面对突增 PPS 未能及时自动扩容，随即手工调大该 TGW 容量并确认在所有可用区（AZ）生效[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。网络丢包归零，错误率与延迟彻底恢复正常。自 14:57 UTC 告警升级算起，全站总计历时约 3 小时 43 分钟（223 分钟）。

| UTC 时刻（官方 PST 换算） | 关键事件与全栈状态 | 核心阻滞或破局机制 |
|---|---|---|
| 14:57 UTC（06:57 PST） | 外部监控此前已触发告警并启动响应，此时快照显示消息成功率跌至 99%（常态 >99.999%） | 看板与指标库跨 TGW 分置导致预置视图与告警同步不可用，只能靠原始查询与逐台排查 |
| 15:00 UTC（07:00 PST） | 整点提醒与全球 cron 触发小高峰，Slack 彻底宕机 | TGW 丢包拉长后端响应，Apache 工作线程池 100% 耗尽 |
| 15:00–15:15 UTC（07:00–07:15 PST） | 先低 CPU 反向缩容，再 14 分钟暴冲扩容 1,200 台新机 | I/O 阻塞拉低 CPU 踢断排障 SSH；暴扩超出 `provision-service` `RLIMIT_NOFILE` 与 AWS API 配额，僵尸 EC2 锁死 ASG 上限 |
| 16:15 UTC（08:15 PST） | `provision-service` 修复恢复，健康 Web 开始缓慢补入 | 解除供给面句柄与配额阻塞并逐步释放僵尸槽位，但 TGW 仍在丢包 |
| 17:15 UTC（09:15 PST） | Web 凑够基础容量，服务从完全宕机恢复为降级可用 | LB Panic Mode 忽略高失败探活全量分流 + 客户端重试备用保护 |
| 18:40 UTC（10:40 PST） | AWS 手工调大单个 TGW 容量并在全 AZ 生效，彻底恢复 | 消除云托管网络 PPS 瓶颈，总耗时约 3 小时 43 分钟（223 分钟） |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

为了把官方复盘中的定性因果推进到可校准防线阈值的工程深度，我们通过纯标准库复算脚本 `calc/13.py` 建立三个定量机理模型。脚本严格锚定 Slack 公布的一手硬数字（223 分钟窗口、14 分钟 1,200 台 = `85.71 inst/min`、`RLIMIT_NOFILE` 与 AWS API 配额、ASG 上限、Panic Mode），所有官方未披露的内部主机规格与配额参数均明确标注为「示意」。

![反向缩容、供给枯竭与僵尸占槽把集群锁死在资源供给亚稳态](assets/13-slack-2021-tgw-metastable/fig-03.svg)

### 3.1 机理一：I/O 阻塞致 CPU 反向跌落与双信号扩缩脑裂

#### Little 定律与 TCP RTO 退避方程

考虑一台同步阻塞式 Apache Web 实例（示意参数：$`C = 8`$ vCPU、工作线程上限 $`W = 256`$、常态单机吞吐 $`\lambda_0 = 2400\text{ req/s}`$）。无丢包稳态下，单请求耗时 $`T_{\text{base}} = 50\text{ ms}`$，其中纯本地 CPU 计算 $`T_{\text{cpu}} = 2.0\text{ ms}`$，跨 TGW 等待后端 I/O 为 $`T_{\text{io}} = 48.0\text{ ms}`$。按 Little 定律与算力守恒，常态双信号十分健康：

$$L_0 = \lambda_0 \cdot T_{\text{base}} = 120.0\text{ threads} \;(u_w = 46.88\%), \qquad u_{\text{cpu},0} = \frac{\lambda_0 \cdot T_{\text{cpu}}}{C} = 60.00\%$$

设扩缩容阈值为线程 $`u_w \ge 75\%`$ 扩容、CPU $`u_{\text{cpu}} < 30\%`$ 缩容（示意）。当 TGW 出现丢包率 $`p`$，设每笔请求串行经过 $`K = 4`$ 跳跨 VPC RPC、每跳含 $`m = 3`$ 个关键数据包，则单跳丢包概率 $`q(p) = 1 - (1 - p)^m`$。在 Linux 默认初始重传超时 $`\text{RTO}_0 = 200\text{ ms}`$ 与指数退避（最多 3 次退避 `200 / 400 / 800 ms`、单请求超时封顶 $`T_{\text{cap}} = 5000\text{ ms}`$）下：

$$E[\Delta T_{\text{rpc}}(p)] = q \cdot 200 + q^2 \cdot 400 + q^3 \cdot 800\text{ ms}, \qquad T(p) = \min\bigl(T_{\text{base}} + K \cdot E[\Delta T_{\text{rpc}}(p)],\; T_{\text{cap}}\bigr)$$

一旦 $`\lambda_0 \cdot T(p) > W`$，线程池被硬上限钉死在 100%，有效吞吐率被 Little 定律压死在 $`\lambda_{\text{eff}}(p) = \min(\lambda_0, W / T(p))`$。由于阻塞等待 I/O 的线程几乎不耗 CPU，单机 CPU 利用率随有效吞吐同步塌陷：

$$u_{\text{cpu}}(p) = \frac{\lambda_{\text{eff}}(p) \cdot T_{\text{cpu}}}{C}$$

#### 模型 1 与 1b 实跑结果

`calc/13.py` 模型 1 扫频结果清晰展示了信号分裂的临界点：

| TGW 丢包率 $`p`$ | 单跳丢包概率 $`q`$ | 单请求耗时（ms） | 工作线程利用率 | 有效吞吐（req/s） | CPU 利用率 | 拒绝/积压占比 | 双信号控制器输出 |
|---:|---:|---:|---:|---:|---:|---:|---|
| 0.0% | 0.0000 | 50.0 | 46.88% | 2400.0 | 60.00% | 0.00% | 稳态（STEADY） |
| 1.0% | 0.0297 | 75.3 | 70.55% | 2400.0 | 60.00% | 0.00% | 稳态（STEADY） |
| 2.0% | 0.0588 | 103.2 | 96.78% | 2400.0 | 60.00% | 0.00% | 线程触发扩容 |
| 5.0% | 0.1426 | 205.9 | 100.00% | 1243.1 | 31.08% | 48.20% | 线程满载，CPU 逼近缩容线 |
| 10.0% | 0.2710 | 448.0 | 100.00% | 571.4 | 14.29% | 76.19% | 脑裂：CPU<30% 缩容 vs 线程扩容 |
| 15.0% | 0.3859 | 780.8 | 100.00% | 327.9 | 8.20% | 86.34% | 脑裂：CPU<30% 缩容 vs 线程扩容 |
| 20.0% | 0.4880 | 1193.3 | 100.00% | 214.5 | 5.36% | 91.06% | 脑裂：CPU<30% 缩容 vs 线程扩容 |

只需 2.0% 丢包，4 跳放大便使平均耗时翻倍至 103.2 ms、线程冲上 96.78%；丢包达 5.0% 时有效吞吐几乎腰斩（1243.1 req/s），CPU 跌至 31.08%；跨过 10.0% 后有效吞吐暴跌 76.19%，CPU 掉到 14.29%——在纯 CPU 缩容规则眼里，一台早已窒息的生产机竟比深夜低谷还要清闲。

模型 1b 进一步模拟了一个 1,000 台规模的 Web 集群（示意）：初始 TGW 丢包 8.00%（单机 CPU 18.82%），人工关停缩容前控制器每分钟裁减 8% 节点，同时失败重试反向推高丢包率：

| 演进分钟 | 存活 Web 实例数 | TGW 丢包率（示意放大） | 单机 CPU 利用率 | 单机工作线程利用率 | 集群有效吞吐占比 |
|---:|---:|---:|---:|---:|---:|
| 0 min | 1000 | 8.00% | 18.82% | 100.00% | 31.36% |
| 1 min | 920 | 10.34% | 13.67% | 100.00% | 20.97% |
| 2 min | 846 | 11.10% | 12.46% | 100.00% | 17.58% |
| 3 min | 779 | 11.68% | 11.63% | 100.00% | 15.10% |
| 4 min | 716 | 12.26% | 10.89% | 100.00% | 13.00% |
| 5 min | 659 | 12.85% | 10.20% | 100.00% | 11.21% |
| 6 min | 606 | 13.47% | 9.56% | 100.00% | 9.66% |

仅仅 6 分钟，自动缩容就砍掉近四成机器（`1000 -> 606`），全站有效吞吐从 31.36% 跌至 9.66%，而幸存机 CPU 反从 18.82% 降至 9.56%，给出继续加速砍机的虚假激励——这正是工程师 SSH 排障会话被缩容连机带人踢掉的物理根源[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。该机制同样适用于任何计算占比低、下游同步等待占比高的网关或代理层；即便是异步事件循环框架，只是把「线程池触顶」置换成「连接池或内存缓冲触顶」，低 CPU 反向缩容的方向依然成立。

### 3.2 机理二：14 分钟 1,200 台扩容脉冲超出供给面与 ASG 僵尸锁死

手工关停缩容后，100% 满载的工作线程触发了官方披露的极端脉冲：15:01–15:15 UTC 14 分钟内试图新增 1,200 台 Web 实例，平均发射速率 $`r_{\text{launch}} = 1200 / 14 = 85.71\text{ inst/min}`$[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

#### `RLIMIT_NOFILE` 的 Little 定律击穿（模型 2）

在 Linux 中，进程每条活跃 TCP 连接、管道与日志文件都占一个文件描述符；总数触碰 `getrlimit(2)` 的 `RLIMIT_NOFILE` 上限后，新连接立即返回 `EMFILE`[[5]](https://man7.org/linux/man-pages/man2/getrlimit.2.html)。模型 2 为 `provision-service` 设定示意口径：基础常驻占用 $`F_{\text{base}} = 128`$，每台待验收新机并发占用 $`f_{\text{inst}} = 12`$ 个描述符（SSH/SSM 通道、制品拉取、配置中心、密钥分发、服务注册、云 API 与日志管道），常态验收耗时 $`\tau_0 = 1.5\text{ min}`$（日常爬坡 `20 inst/min`），穿越丢包 TGW 后单任务滞留拉长至 $`\tau_{\text{loss}} = 8.0\text{ min}`$。按 $`F_{\text{req}} = F_{\text{base}} + r_{\text{launch}} \cdot \tau \cdot f_{\text{inst}}`$ 实跑得：

| `RLIMIT_NOFILE` 上限 | 常态占用 FD | 无丢包暴扩峰值 FD | TGW 丢包暴扩需求 FD | 超出 `EMFILE` 耗时 | 供给面结果 |
|---:|---:|---:|---:|---:|---|
| 1024（Linux 默认） | 488.0 | 1670.9 | 8356.6 | 0.87 min（约 52 秒） | 迅速击穿 |
| 4096（常见调优） | 488.0 | 1670.9 | 8356.6 | 3.86 min | 不足 4 分钟击穿 |
| 8192（高配上限） | 488.0 | 1670.9 | 8356.6 | 7.84 min | 14 分钟中途击穿 |

无丢包时即便按 `85.71 inst/min` 暴扩，峰值也仅需 1670.9 FDs，在 4096 上限下完全能通过常态压测；一旦叠加 TGW 丢包把持句柄时间拉长 5 倍，需求跃升至 8356.6 FDs，净增速高达 `1028.6 FD/min`，连 4096 上限也在 3.86 分钟内宣告击穿。与此同时，若每台新机触发 18 次 AWS API 调用（示意），暴扩需求达 `1542.9 calls/min`，相对示意的 `900 calls/min` 账号配额超载 1.71 倍，API 限流退避进一步延长持句柄时间，令 `provision-service` 彻底瘫痪[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

#### 僵尸实例塞满 ASG `MaxSize`（模型 2b）

设 Web ASG 常态基线 1,000 台、最大上限 `MaxSize = 2,000` 台（留有 100% 冗余，示意）。假设 3.86 分钟超出 `EMFILE` 前丢包环境下仅有 15% 新机验收成功，之后验收成功率归零，全部新开 EC2 变为占槽不干活的僵尸机：

| 15:01 UTC 后经过时间 | ASG 名义 EC2 总数 | ASG 上限占用率 | 累计新增健康机 | 累计滞留僵尸机 | 剩余可扩槽位 |
|---:|---:|---:|---:|---:|---:|
| 0 min | 1000 | 50.0% | 0 | 0 | 1000 |
| 2 min | 1171 | 58.6% | 26 | 146 | 829 |
| 4 min（超出 `EMFILE`） | 1343 | 67.1% | 51 | 291 | 657 |
| 6 min | 1514 | 75.7% | 51 | 463 | 486 |
| 8 min | 1686 | 84.3% | 51 | 634 | 314 |
| 10 min | 1857 | 92.9% | 51 | 806 | 143 |
| 12 min（触顶锁死） | 2000 | 100.0% | 51 | 949 | 0 |
| 14 min | 2000 | 100.0% | 51 | 949 | 0 |

第 12 分钟时，整整 1,000 台充裕冗余全部耗尽，有效新增却只有 51 台，其余 949 台全是僵尸机，将健康 Web 扩容与监控看板新建全部堵死在 `MaxSize` 之外，直接造就了 15:15–16:15 UTC 长达一小时的清理僵局[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

![四阶跨层放大链：从单点网络丢包到控制面自锁，再到 Panic Mode 破局](assets/13-slack-2021-tgw-metastable/fig-04.svg)

### 3.3 机理三：LB Panic Mode 临时救活的数学边界

#### 严格摘除雪崩 vs Panic Threshold（模型 3）

设负载均衡后端有 $`N = 1000`$ 台 Web 实例（示意），用户总流量 $`Q_{\text{user}} = 600{,}000\text{ req/s}`$（均摊 `600 req/s/台`），降级条件下单台活节点安全上限 $`C_{\text{deg}} = 800\text{ req/s}`$。在无 Panic Mode 的严格摘除策略下，当 TGW 丢包使探活健康占比跌至 $`h`$ 时，全部流量压向 $`h \cdot N`$ 台幸存机，单机负载 $`\lambda_{\text{surv}}(h) = Q_{\text{user}} / (h \cdot N)`$。一旦 $`h < 600 / 800 = 75.0\%`$，幸存机悉数过载并随即探活失败，在秒级内触发 $`h \to 0\%`$ 的全灭级联[[12]](https://sre.google/sre-book/addressing-cascading-failures/)[[11]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)。

而按照 Envoy 等负载均衡器的 Panic Threshold 机制（默认阈值 50%）[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)，当 $`h < 50\%`$ 时 LB 忽略健康标签向全量 $`N`$ 台后端均分流量。模型 3 实跑对照如下：

| 探活健康占比 $`h`$ | 严格摘除单机负载（rps） | 严格摘除结果 | Panic Mode 激活 | Panic 模式单机负载（rps） | Panic 模式状态 |
|---:|---:|---|---:|---:|---|
| 100% | 600.0 | 正常服务 | 否 | 600.0 | 正常服务 |
| 80% | 750.0 | 正常服务 | 否 | 750.0 | 正常服务 |
| 75% | 800.0 | 临界满载 | 否 | 800.0 | 临界满载 |
| 60% | 1000.0 | 级联全灭 | 否 | 1000.0 | 死亡峡谷（未达 50%） |
| 50% | 1200.0 | 级联全灭 | 否 | 1200.0 | 死亡峡谷（未达 50%） |
| 40% | 1500.0 | 级联全灭 | 是 | 600.0 | Panic 限压稳态 |
| 20% | 3000.0 | 级联全灭 | 是 | 600.0 | Panic 限压稳态 |
| 10% | 6000.0 | 级联全灭 | 是 | 600.0 | Panic 限压稳态 |

在健康占比跌至 20%、10% 时，严格摘除会把幸存机压到 `3000–6000 rps` 瞬间归零，而 Panic Mode 把单机压回 `600.0 rps` 稳住了活节点群体；同时表格也暴露了 `50%–75%` 之间的「死亡峡谷」，提示默认 50% 阈值应按集群冗余度上调校准。

#### 真僵尸占比与客户端重试的双变量边界（模型 3b）

Panic Mode 既然忽略健康状态，就会把流量同样分给池内占比为 $`z`$ 的真僵尸机。设活节点在丢包下的单次成功率为 $`s_{\text{req}} = 0.75`$（示意），则单次尝试成功概率 $`P_1 = (1 - z) \cdot s_{\text{req}}`$。若客户端最多尝试 $`R`$ 次（含 $`R - 1`$ 次重试），端到端成功率与单机实际承受总请求率为：

$$P_R = 1 - (1 - P_1)^R, \qquad \lambda_{\text{panic}}(R) = \frac{Q_{\text{user}}}{N} \sum_{i=0}^{R-1} (1 - P_1)^i$$

模型 3b 实跑结果揭示了 `15:15 -> 16:15 -> 17:15 UTC` 两个小时的恢复物理规律：

| 池内真僵尸占比 $`z`$ | 单次成功率 $`P_1`$ | 2 次尝试成功率 | 2 次尝试单机 rps | 2 次安全（$`\le 800`$） | 3 次尝试成功率 | 3 次尝试单机 rps | 3 次安全（$`\le 800`$） |
|---:|---:|---:|---:|---|---:|---:|---|
| 0% | 75.00% | 93.75% | 750.0 | 安全 | 98.44% | 787.5 | 安全 |
| 10% | 67.50% | 89.44% | 795.0 | 安全 | 96.57% | 858.4 | 过载 |
| 20% | 60.00% | 84.00% | 840.0 | 过载 | 93.60% | 936.0 | 过载 |
| 35% | 48.75% | 73.73% | 907.5 | 过载 | 86.54% | 1065.1 | 过载 |
| 50% | 37.50% | 60.94% | 975.0 | 过载 | 75.59% | 1209.4 | 过载 |

当 15:15 UTC 僵尸占比高达 50% 时，哪怕只重试 1 次（$`R = 2`$），单机负载也会飙到 `975.0 rps` 击穿 `800 rps` 上限，Panic Mode 无力救场；直到 16:15 修复供给并清退僵尸，在 17:15 UTC 将僵尸占比压到 10% 以内，配合有限重试（$`R = 2`$，单机 `795.0 rps <= 800`）才将用户体验托举到 89.44% 的「降级可用」。而 `R = 3` 在 `z = 10%` 时即飙升至 `858.4 rps` 再次过载，印证了 `503 + Retry-After`、指数退避加抖动与重试预算的刚性约束[[13]](https://sre.google/sre-book/handling-overload/)[[14]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)[[15]](https://datatracker.ietf.org/doc/html/rfc9110)。

### 3.4 亚稳态故障三阶段理论映射

对照 Bronson 等人（HotOS 2021）[[6]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf) 与 Huang 等人（OSDI 2022）[[7]](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang) 的亚稳态故障框架，Slack 2021 事故完整呈现了三个形式化阶段：
- **脆弱态**：多 VPC 共享单 TGW、看板与指标库分离、无互斥校验机制的双信号扩缩、共享 TGW 且受限于 `RLIMIT_NOFILE` 的供给服务。
- **触发器**：2021-01-04 复工冷缓存并发拉取叠加 15:00 UTC 整点 cron 冲破单 TGW 未预热 PPS 水位。
- **维持反馈回路**：即便 15:00 UTC 整点脉冲几分钟后自然消退，反向缩容留下的残池、超出 `EMFILE` 后的近千台僵尸机锁死 ASG、以及高失败率驱动的客户端重试，仍把系统牢牢锁在低吞吐瘫痪势阱中，直到人工切断自锁并由 AWS 手动扩容 TGW 才得以逃逸。

---

## 第 4 章 · 反事实推演

选取三个关键决策锚点（T-7d 节前评审、T+0 触发瞬间、`T+15m` 止血窗口），在保持其余条件不变的前提下，逐一评估截断层级、真实代价与可能引入的新失效模式。

![三个反事实时间锚点：越早截断越便宜，但每条防线都伴随新失效边界](assets/13-slack-2021-tgw-metastable/fig-05.svg)

### 4.1 锚点 A（T-7d 节前架构与容量评审）：预扩 TGW + 看板迁入指标库同 VPC

- **反事实动作**：在新年假期结束前一周向 AWS 提前申请预扩容核心 TGW，拉高转发面 PPS 裕度；同时提前将监控看板实例迁入指标数据库同一 VPC（对应 Slack 事后落地的两项核心整改）[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。
- **截断层级与剩余影响**：直接从第 0 层消除 TGW 丢包触发源，复工冷缓存与整点 cron 被平滑吸收，整条后续级联链条不会被点燃；即便出现其他跨 VPC 抖动，同 VPC 看板也能保证第一秒全景可见，杜绝缺少监控信号。
- **工程代价与新失效模式**：需建立节假日跨组织预热日历并承担数天闲置带宽费用，且打破前端展示与存储分账号隔离的统一样板。新引入的风险在于：人工提单预扩容存在「日历盲区」，对非节假日的突发新闻或集成风暴依然漏防；看板与指标库同 VPC 合署后，失控的慢查询更容易直接冲击核心时序库，必须配套查询超时与只读副本隔离。

### 4.2 锚点 B（T+0 触发瞬间 14:57–15:00 UTC）：扩缩容互斥校验机制 + 供给速率封顶

- **反事实动作**：TGW 依然丢包，但 Web 层双信号扩缩容装有非对称安全不变量——扩容取「CPU 高 OR 线程高」，缩容必须满足「CPU 低 AND 线程低 AND 5xx 错误率低于 1%」；同时单轮扩容步长封顶为当前规模的 10%，`provision-service` 按 `RLIMIT_NOFILE` 的 50% 和 AWS API 令牌桶对并发验收硬限速。
- **截断层级与剩余影响**：精准截断第 2 阶与第 3 阶。15:00 UTC 丢包发生后，低 CPU 反向缩容被硬否决，原有健康 Web 池一台未丢、排障 SSH 完好；暴冲脉冲被削平，`provision-service` 不超出 `EMFILE`，ASG 不会被近千台僵尸机锁死。由于存量活池完好且僵尸率近乎为零，配合 LB Panic Mode 与前端准入降载，系统有望直接停留在「降级可用」而非 2 小时 15 分钟全黑屏。
- **工程代价与新失效模式**：保守的缩容校验机制会放慢低谷期回收速度，增加约 10%–20% 常态计算冗余成本。新风险在于：若遭遇底层网络正常、但真实业务流量病毒式暴涨的场景，较严的扩容速率上限会拉长追赶窗口，在最初十余分钟内抬高入口拒载率，因此必须与核心链路优先的入口准入控制（Load Shedding）成对落地[[13]](https://sre.google/sre-book/handling-overload/)。

### 4.3 锚点 C（`T+15m` 止血窗口 15:15 UTC）：僵尸自动清道夫 + 带外静态备用保护看板

- **反事实动作**：假设前两道防线均缺失，暴冲扩容已把 ASG 塞满，但系统配备了 ASG 生命周期超时回收器（超过 5 分钟未完成验收且供给上报失败/无心跳的 EC2 自动终止释放槽位），且值班团队握有不经业务 TGW 的只读带外应急看板（直连云原生指标或独立管理 VPC 视图）[[9]](https://sre.google/sre-book/managing-incidents/)[[10]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。
- **截断层级与剩余影响**：压缩第 3 阶到第 4 阶的恢复长尾。15:00–15:15 UTC 初期黑屏仍会出现，但带外视野大幅提前定位 TGW 丢包并升级 AWS 的时刻，僵尸自动回收把 15:15–17:15 UTC 两小时的清理补血压缩至数十分钟。
- **工程代价与新失效模式**：需长期维护一套低频触发的带外应急观测页与实例回收控制器并定期演练防漂移。新风险在于：若在非灾难日遇到镜像体积增大或外部软件源偶发变慢，激进的 5 分钟超时回收会误杀正在正常启动的慢机，触发 ASG 反复补开、反复误杀的「实例抖动循环（Instance Thrashing）」，白白消耗云 API 配额；因此必须采用「超时 + 明确失败/无心跳」双条件判定，并对单位时间最大淘汰速率加装断路器。

### 4.4 三锚点启示：纵深防线优先于单点押注

横向对照三个锚点：锚点 A 源头成本最低但依赖可预测性；锚点 B 守住控制面负反馈与静态稳定性底线，哪怕遭遇完全未知的底层黑天鹅也能挡住自我锁死；锚点 C 则是跌入亚稳态后的加速逃生梯。高可用工程应当把 A、B、C 叠成三层纵深同心圆，而非指望任意单一机制包打天下。

---

## 第 5 章 · 回归 SRE 正传的工程落点

Slack 事后提出的四项核心整改——监控看板迁入指标库同 VPC 剥离 TGW 依赖、节假日结束前提前协调 AWS 预扩 TGW、对 `provision-service` 做超大规模扩容压测、重审健康检查与反向 CPU 扩缩规则[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)——在 12 本 SRE 正传中均有精确对应的工程卷册、量化公式与值班 Runbook。

![跨 VPC 过载与扩缩失控排障树：按信号背离定位根因并直达 SRE 正传防线](assets/13-slack-2021-tgw-metastable/fig-06.svg)

| 事故暴露的失效层与机理 | 对应 SRE 正传卷号与在线链接 | 该卷提供的系统化防线与 Runbook 口径 |
|---|---|---|
| 跨层亚稳态自锁与维持反馈回路 | `CTL-03` [亚稳态故障与恢复死锁](https://zyaochen.github.io/sre-control/03-metastable-failures/) | 亚稳态三阶段诊断、重试预算与入口降载、切断维持回路的解套优先级手册 |
| 双信号脑裂与低 CPU 反向缩容 | `CTL-09` [自动扩缩容反馈环与震荡治理](https://zyaochen.github.io/sre-control/09-autoscaling-loops/) | I/O 阻塞型服务扩缩指标选型、非对称互斥校验机制（扩容 OR / 缩容 AND）、冷却与步长封顶 |
| 探活雪崩与 LB Panic Mode 边界 | `CTL-08` [熔断、离群点摘除与恐慌阈值](https://zyaochen.github.io/sre-control/08-circuit-breaker-outlier/) | `panic_threshold` 按冗余度校准（避开 50%–75% 死亡峡谷）、`max_ejection_percent` 与浅探活设计 |
| Apache 线程池饱和与排队放大 | `RT-05` [线程池、连接池与舱壁隔离](https://zyaochen.github.io/sre-runtime/05-thread-pools-bulkheads/) | Little 定律线程池核算、截止时间传播与快速失败、冷缓存同步与实时消息的舱壁隔离 |
| TGW 丢包与 TCP RTO 指数膨胀 | `NET-03` [TCP 拥塞控制、重传超时与丢包放大](https://zyaochen.github.io/sre-network/03-tcp-congestion/) | `TCP_RTO_MIN` 尾延迟定量评估、跨 VPC 共享枢纽 PPS 容量基线与多枢纽/直连分片策略 |
| `provision-service` 枯竭、API 配额与僵尸占槽 | `PLT-15` [云配额、资源供给极限与静态稳定性](https://zyaochen.github.io/sre-platform/15-cloud-quotas-capacity-exhaustion/) | `RLIMIT_NOFILE` 与云 API 令牌桶极限核算、丢包混沌压测、ASG 僵尸自动回收与静态稳定性审计 |
| 监控看板跨 TGW 失明与排障缺少监控信号 | `OBS-05` [元监控平面与独立故障域](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/) | 元监控与业务网解耦、看板与指标库同 VPC 部署准则、只读带外应急排障通道 |

### 5.1 控制面防线：给自动化装上跨层负反馈保护机制（`CTL-03` / `CTL-09` / `CTL-08`）

- **在 `CTL-09`（[自动扩缩容反馈环与震荡治理](https://zyaochen.github.io/sre-control/09-autoscaling-loops/)）落地非对称缩容锁**：强制规定多信号扩缩容必须扩容取 OR、缩容取 AND；只要工作线程、连接队列或 5xx 错误率越线，低 CPU 缩容一律否决，并为每分钟最大销毁比例设硬上限，保护排障跳板机不被误杀。
- **在 `CTL-08`（[熔断、离群点摘除与恐慌阈值](https://zyaochen.github.io/sre-control/08-circuit-breaker-outlier/)）校准恐慌阈值与浅探活**：按常态峰值负载与降级单机上限联动校准 `panic_threshold`，消除 `50%–75%` 死亡峡谷；健康检查优先采用本机浅探活，防止把跨 VPC 下游丢包直接映射为本机摘除[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)[[11]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)。
- **在 `CTL-03`（[亚稳态故障与恢复死锁](https://zyaochen.github.io/sre-control/03-metastable-failures/)）落实重试预算与解套纪律**：配合 RFC 9110 `503 + Retry-After` 与指数退避抖动，将客户端重试总量锁在全站流量的 10%–20% 预算内，避免重试把 Panic Mode 重新压垮[[6]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)[[14]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)[[15]](https://datatracker.ietf.org/doc/html/rfc9110)。

### 5.2 运行时与网络防线：管住排队驻留与托管枢纽水位（`RT-05` / `NET-03`）

- **在 `RT-05`（[线程池、连接池与舱壁隔离](https://zyaochen.github.io/sre-runtime/05-thread-pools-bulkheads/)）阻断慢依赖抽干整池**：为跨 VPC 调用设定紧致的建连/读超时与截止时间传播，用快速失败释放工作线程；将节后冷缓存全量拉取与核心实时发消息拆入独立线程池舱壁，防止低优大请求拖死核心交互[[4]](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)。
- **在 `NET-03`（[TCP 拥塞控制、重传超时与丢包放大](https://zyaochen.github.io/sre-network/03-tcp-congestion/)）把托管网络纳入容量清单**：持续追踪跨 VPC 聚合 PPS、新建连接率与丢包基线，在长假复工等高斜率节点提前与云厂商预扩 TGW，并针对极高 PPS 核心业务 VPC 对评估多 TGW 分片或专用 Peering[[2]](https://docs.aws.amazon.com/vpc/latest/tgw/what-is-transit-gateway.html)[[3]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。

### 5.3 平台供给与元观测防线：压测供给极限并守住排障视野（`PLT-15` / `OBS-05`）

- **在 `PLT-15`（[云配额、资源供给极限与静态稳定性](https://zyaochen.github.io/sre-platform/15-cloud-quotas-capacity-exhaustion/)）压测供给面并严守静态稳定性**：以存量冗余和主动降载顶住冲击，而非指望灾时暴扩 1,200 台新机；在模拟丢包与 5 倍延迟的混沌环境下实测 `provision-service` 的 `RLIMIT_NOFILE` 峰值与 AWS API 令牌桶边界，并上线带断路器的未验收僵尸 EC2 自动回收机制[[5]](https://man7.org/linux/man-pages/man2/getrlimit.2.html)[[10]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。
- **在 `OBS-05`（[元监控平面与独立故障域](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/)）消除监控共因依赖**：定期审计看板、告警与指标库的完整网络路径，将看板实例与核心指标库同 VPC 部署，并常备一条绕开业务转发枢纽的只读带外应急通道，确保任何全站级网络异常下第一视角不失明[[1]](https://slack.engineering/slacks-outage-on-january-4th-2021/)[[9]](https://sre.google/sre-book/managing-incidents/)。

Slack 2021 年 1 月 4 日的 3 小时 43 分钟停摆告诉每一位云架构师：把服务拆进独立 VPC 并不自动带来故障隔离，装满自动扩缩容也不自动带来韧性。只有把隐藏的共因枢纽画到拓扑图上、给每一条自动化控制环补齐反直觉 I/O 阻塞校验机制、在丢包混沌下实测资源供给极限并守住独立观测平面，系统才能在下一次节后阶跃洪峰袭来时稳在可控降级线之上，而不是在十五分钟内亲手把自己锁死在亚稳态铁笼中。

---

## 参考文献

[1] Slack Engineering, Slack's Outage on January 4th 2021 (2021). [https://slack.engineering/slacks-outage-on-january-4th-2021/](https://slack.engineering/slacks-outage-on-january-4th-2021/)

[2] AWS Documentation, What is AWS Transit Gateway. [https://docs.aws.amazon.com/vpc/latest/tgw/what-is-transit-gateway.html](https://docs.aws.amazon.com/vpc/latest/tgw/what-is-transit-gateway.html)

[3] Joe Magerramov, Amazon Builders' Library, Minimizing correlated failures in distributed systems. [https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)

[4] David Yanacek, Amazon Builders' Library, Avoiding insurmountable queue backlogs. [https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)

[5] Linux man-pages, getrlimit(2) — RLIMIT_NOFILE and EMFILE Resource Limits. [https://man7.org/linux/man-pages/man2/getrlimit.2.html](https://man7.org/linux/man-pages/man2/getrlimit.2.html)

[6] Nathan Bronson, Abutalib Aghayev, Aleksey Charapko, and Timothy Zhu, Metastable Failures in Distributed Systems, HotOS 2021. [https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)

[7] Lexiang Huang, Matthew Magnusson, Abishek Bangalore Muralikrishna, Salman Estyak, Rebecca Isaacs, Abutalib Aghayev, Timothy Zhu, and Aleksey Charapko, Metastable Failures in the Wild, OSDI 2022. [https://www.usenix.org/conference/osdi22/presentation/huang-lexiang](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)

[8] Envoy Proxy Documentation, Panic Threshold — Upstream Load Balancing Architecture Overview. [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)

[9] Google SRE Book, Managing Incidents. [https://sre.google/sre-book/managing-incidents/](https://sre.google/sre-book/managing-incidents/)

[10] Becky Weiss and Mike Furr, Amazon Builders' Library, Static stability using Availability Zones. [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[11] David Yanacek, Amazon Builders' Library, Implementing health checks. [https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)

[12] Google SRE Book, Addressing Cascading Failures. [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[13] Google SRE Book, Handling Overload. [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[14] Marc Brooker, Amazon Builders' Library, Timeouts, retries, and backoff with jitter. [https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)

[15] R. Fielding, M. Nottingham, and J. Reschke, IETF RFC 9110: HTTP Semantics (2022). [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

---

上一篇：[PM-12](./12-gitlab-2017-db-backup-fail.md) · 下一篇：[PM-14](./14-roblox-2021-consul-73h.md) · [目录](./README.md)
