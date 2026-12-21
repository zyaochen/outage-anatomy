# PM-09｜云基础设施与区域雪崩｜AWS us-east-1 2025 DNS 竞态：DynamoDB 空解析与 EC2 控制面雪崩

> 2025 年 10 月 19 日深夜至 10 月 20 日午后（换算为 2025-10-20 06:48–21:20 UTC），AWS 弗吉尼亚北部区域（us-east-1）发生持续 14 小时 32 分钟的区域级中断。引爆事故的 DynamoDB 公共端点 DNS 空记录本身仅持续 2 小时 52 分钟，存量运行中的 EC2 实例全程健康未宕机；真正把一次不到三小时的解析故障放大 5 倍以上、拖成全区算力冻结与跨区连带受波及的，是下游五段异步控制回路在「上游恢复瞬间」接连触发的租约惊群、零吞吐拥塞崩塌与负载均衡探活误杀。

## 核心结论

这起事故是公有云「控制面反向耦合 × 恢复期亚稳态」最具代表性的公开解剖样本。横跨数据面、DNS 边缘、计算与网络控制面、负载均衡探活及全球身份平台六层，五条核心判断值得固化进架构评审基线：

- **直接触发源是 3-AZ DNS 自动化中的 TOCTOU 分布式竞态，而非硬件故障或外部攻击**：DynamoDB 依托 DNS Planner 周期生成计划，并由 3 个可用区（AZ）独立运行的 DNS Enactor 并发写入 Route 53 [[1]](https://aws.amazon.com/message/101925/)。由于 Enactor 仅在开工前校验一次计划新旧、提交时缺少单调 Fencing Token，一个陷入长尾重试停顿的 Enactor 用落后多代的旧计划覆写了新计划，随即被另一 Enactor 的旧计划清理协程删空，瞬间清空 `dynamodb.us-east-1.amazonaws.com` 的全部 IP 并锁死自动化修复 [[1]](https://aws.amazon.com/message/101925/) [[2]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。
- **权威 DNS 返回合法空记录（`NODATA`）会击穿 `serve-stale` 防线，拖出 15 分钟负缓存尾巴**：与 [PM-01](./01-meta-2021-bgp-lockout.md) 中 Meta 权威域名服务器失联返回 `SERVFAIL` 不同，此次 Route 53 权威节点完全健康，只是忠实签发了零 IP 的合法空响应；递归解析器按 RFC 2308 缓存该空结果，令 09:25 UTC 人工恢复后客户仍须等待 15 分钟（至 09:40 UTC）缓存自然过期 [[1]](https://aws.amazon.com/message/101925/) [[3]](https://datatracker.ietf.org/doc/html/rfc2308) [[4]](https://datatracker.ietf.org/doc/html/rfc8767)。
- **静态稳定性护住了存量 EC2 实例，却护不住反向依赖 DynamoDB 的计算与网络控制面**：事故全程所有事发前已启动的 EC2 实例保持健康运行 [[1]](https://aws.amazon.com/message/101925/) [[5]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。但管理物理宿主机（Droplet）租约的 EC2 DropletWorkflow Manager（DWFM）依赖 DynamoDB，全区租约在 06:48–09:24 UTC 陆续超时；上游刚于 09:25 UTC 恢复，全区宿主机同时重连把 DWFM 压入长达 109 分钟的零吞吐拥塞崩塌，继而触发 Network Manager 长达 5 h 08 min 的配置积压，使 EC2 新实例启动中断累计达 8 h 11 min [[1]](https://aws.amazon.com/message/101925/) [[6]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)。
- **半就绪实例入池触发 NLB 探活抖动与自动 AZ 切流误杀，引爆第二波跨服务雪崩**：Network Manager 滞后导致网络未收敛的新 EC2 实例被提前纳入 NLB 探活池，诱发「失败 ↔ 健康」剧烈振荡，压垮探活系统并自动将健康 AZ 移出 DNS，在 14:04–16:36 UTC 把已部分复苏的 Lambda、Amazon Connect 与 STS 再度拉入数小时故障，直到人工禁用 NLB 自动切区才止血 [[1]](https://aws.amazon.com/message/101925/) [[7]](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/target-group-health-checks.html) [[8]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)。
- **历史跨区依赖击穿区域隔离墙，主事件结案后仍留存 13 小时托管替换长尾**：尽管 DynamoDB Global Tables 他区副本照常可读可写，但全球经 `signin.aws.amazon.com` 的根账号/联邦控制台登录、他区 Redshift 调用美东 IAM 解析用户组的缺陷以及 AWS Support 跨区切换后的元数据无效响应，均将单区故障外溢至全球；而 Redshift 凭据过期触发的宿主机替换流直至次日 2025-10-21 11:05 UTC（28 h 17 min）才全部收口 [[1]](https://aws.amazon.com/message/101925/) [[9]](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)。

| 档案维度 | 核心事实与一手口径（PDT + 7 h 换算为 UTC） |
|---|---|
| 发生日期与 UTC 窗口 | 2025-10-20 06:48 UTC（10-19 11:48 PM PDT）主触发，至 21:20 UTC（10-20 2:20 PM PDT）结案，主事件 14 h 32 min（872 min）；ECS/EKS 记 06:45 UTC 起，Redshift 长尾至 10-21 11:05 UTC（28 h 17 min） [[1]](https://aws.amazon.com/message/101925/) |
| 三段核心影响期 | （1）DynamoDB：06:48–09:40 UTC（2 h 52 min）；（2）EC2 新启动失败：09:25–17:36 UTC（8 h 11 min），连通至 20:50 UTC（14 h 02 min）；（3）NLB 连接错误：12:30–21:09 UTC（16:36 UTC 关切区止血） |
| 影响范围 | us-east-1 内 DynamoDB、EC2、NLB、Lambda、ECS/EKS/Fargate、SQS/Kinesis、STS、IAM Identity Center、Redshift、Connect、MWAA、Outposts 与 Support；全球根账号/联邦控制台登录及全区 Redshift IAM 查询同步受损 |
| 跨越基础设施层 | Edge/DNS（Route 53 权威空记录） → Data（DynamoDB / Global Tables） → Control（3-AZ Enactor / DWFM / Network Mgr） → Network（VPC 传播 / NLB） → Platform/Security（Lambda/EKS / IAM/STS / Redshift / Support） |
| 直接触发源 | 3-AZ DNS Enactor TOCTOU 竞态：滞后重试的 Enactor 1 用旧计划覆写 `dynamodb.us-east-1.amazonaws.com`，旋即被 Enactor 2 清理协程删空并锁死自动修复 |
| 核心放大器 | 15 min DNS 负缓存 → DWFM 全区租约重连惊群与 109 min 拥塞崩塌 → Network Manager 308 min 积压 → 半就绪实例引发 NLB 探活振荡与误摘健康 AZ → 二波雪崩与 Redshift 替换流积压 [[6]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf) |
| 恢复瓶颈 | DNS 不一致态无自愈须人工复原；DWFM 拥塞崩塌无预案须限流加选择性重启；Network Manager 受净余量约束；NLB 振荡须人工关自动切区 [[10]](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs) |
| 一手复盘与参考 | AWS 官方复盘 [[1]](https://aws.amazon.com/message/101925/)；DynamoDB ATC 22 [[11]](https://www.usenix.org/conference/atc22/presentation/elhemali)；Route 53 / NLB / ARC 文档 [[12]](https://docs.aws.amazon.com/Route53/latest/APIReference/API_ChangeResourceRecordSets.html) [[7]](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/target-group-health-checks.html) [[13]](https://docs.aws.amazon.com/r53recovery/latest/dg/arc-zonal-shift.html)；Kleppmann、HotOS 21 / OSDI 22 与 Builders' Library [[2]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html) [[14]](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang) [[5]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

在高度成熟的公有云区域里，最致命的缺陷很少潜伏在高频演练的数据面热路径，而往往藏在为追求「高可用、弹性与极简依赖」而设计的控制面自动化里。2025 年 10 月 19 日深夜之前，us-east-1 的 DynamoDB 存储节点与数百万台存量 EC2 虚拟机都运转正常；但三处早已埋入架构底层的隐性耦合，已经把整个美东区域的核心计算、网络与全球登录入口收敛到了同一条 DNS 解析记录之下。

### 1.1 DynamoDB 前端机队与双组件 DNS 自动化

作为支撑亚马逊零售体系（如 2021 年 Prime Day 66 小时峰值达 8,920 万 RPS）与全球租户的托管键值数据库，Amazon DynamoDB 将无状态请求路由层与底层存储节点解耦，在每个区域运营着极其庞大的异构负载均衡机队 [[11]](https://www.usenix.org/conference/atc22/presentation/elhemali)。为了让海量客户端透明感知扩容、硬件故障摘除与跨 AZ 流量均衡，DynamoDB 在单区域内通过自动化持续维护数十万条 DNS 记录，除公共区域端点 `dynamodb.us-east-1.amazonaws.com` 外，还一并管理 FIPS 合规端点、较新上线的 IPv6 端点以及账号专属动态端点 [[1]](https://aws.amazon.com/message/101925/) [[15]](https://docs.aws.amazon.com/general/latest/gr/ddb.html)。

出于可用性隔离与极低依赖考量，这套 DNS 自动化被拆分为两个独立组件 [[1]](https://aws.amazon.com/message/101925/)：

1. **DNS Planner（计划生成器）**：持续监测负载均衡机队的健康度与容量，周期性生成新的「DNS 计划（DNS plan）」，指定各端点的目标 IP 集合与流量权重。由于新上线的 IPv6 端点与传统公共区域端点共享底层负载均衡容量，AWS 选择产出「单一区域级 DNS 计划（a single regional DNS plan）」，以简化跨端点共享容量调度与故障缓解 [[1]](https://aws.amazon.com/message/101925/)。
2. **DNS Enactor（计划执行器）**：刻意保持极少外部依赖以支撑极端场景自举，并在 us-east-1 的三个不同可用区（3-AZ）内各自独立、完全冗余地运行三套实例 [[1]](https://aws.amazon.com/message/101925/)。每套 Enactor 独立轮询最新计划，通过 Amazon Route 53 的原子批次事务（对应 `ChangeResourceRecordSets` 接口语义，权威同步通常在 60 s 内由 `PENDING` 转为 `INSYNC` [[12]](https://docs.aws.amazon.com/Route53/latest/APIReference/API_ChangeResourceRecordSets.html)）按清单逐一替换各端点记录；全部端点刷新完毕后，再运行旧计划清理（plan clean-up）删除远早于刚生效版本的历史计划 [[1]](https://aws.amazon.com/message/101925/)。

局部来看，这套双组件加 3-AZ 冗余设计逻辑工整；但放进整个 us-east-1 依赖全景中，它正处于全区控制面漏斗的最顶端。

![us-east-1 内 EC2、NLB、Lambda 与全球 IAM 均耦合至单一 DynamoDB 区域端点](assets/09-aws-useast1-2025-dynamodb-dns/fig-01.svg)

如上图所示，表面分层解耦的云服务在控制面底层全部反向指向单一解析漏斗，三条结构性脆弱点早已静默潜伏其中。

### 1.2 潜伏脆弱点一：一次性新鲜度校验、无提交期 CAS 与清理盲删

只要存在多个互不协调的异步写入者（3 个跨 AZ 独立运行的 Enactor）并发操作共享状态（Route 53 端点记录与计划表），任何进程都可能在任意时刻经历长尾停顿，令开工前读到的前提在落盘时过期 [[2]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。AWS 复盘揭示的 Enactor 协议在三处同时缺失并发安全不变量 [[1]](https://aws.amazon.com/message/101925/)：

- **新鲜度校验只做在开工瞬间，不随逐端点提交重验**：Enactor 在遍历端点列表之前仅做一次检查，确认手头计划比先前已应用计划更新；随后逐个端点调用 Route 53 事务，遇另一 Enactor 并发锁冲突则原地重试直到成功 [[1]](https://aws.amazon.com/message/101925/)。漫长重试后，开工前那次校验早已过期，代码却既未在写公共端点前重验代际，也未在存储层强制携带单调递增 Fencing Token（Compare-And-Swap 条件写）阻挡旧版本覆写新版本 [[2]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。
- **单端点事务原子性掩盖了跨端点的串行化缺失**：Route 53 单次事务只保证单个端点不出现半截记录 [[12]](https://docs.aws.amazon.com/Route53/latest/APIReference/API_ChangeResourceRecordSets.html)，不阻止「Enactor 2 先落盘新计划、迟到的 Enactor 1 后覆写旧计划」的跨进程逆序覆盖；而把公共端点、IPv6、FIPS 与账号端点打包进单一区域计划，进一步拉长了顺序遍历链与重试暴露面 [[1]](https://aws.amazon.com/message/101925/)。
- **清理协程无活跃引用锁，出口亦无空记录硬拦截**：Enactor 2 完成全量端点更新后直接按代数差清理陈旧计划，未先核对各端点当前真实活跃引用；删除动作直接抹光 `dynamodb.us-east-1.amazonaws.com` 的全部 IP，出口无「核心端点有效 IP 数禁止归零」的硬不变量拦截，且活跃指针悬空瞬间锁死了所有后续 Enactor 的自动修复 [[1]](https://aws.amazon.com/message/101925/)。

### 1.3 潜伏脆弱点二：EC2 控制面反依赖 DynamoDB 与 NLB 探活缺校验机制

许多架构师默认计算层（EC2）是云平台最底层、托管数据库（DynamoDB）建于其上；但在真实云基础设施演进中，为了复用高吞吐元数据存储，EC2 内部两条最关键的控制面流水线均反向强依赖本区域的 DynamoDB 公共端点 [[1]](https://aws.amazon.com/message/101925/)：

1. **EC2 DropletWorkflow Manager（DWFM）宿主机租约链**：EC2 将承载虚拟机的底层物理服务器称为「Droplet」，由各 AZ 的 DWFM 主机分组托管。DWFM 为每台宿主机维护租约，每隔数分钟完成一次依赖 DynamoDB 的状态核验，以同步 EC2 API 或客户机 OS 内部的关机、重启状态变更 [[1]](https://aws.amazon.com/message/101925/)。一旦失去有效租约，宿主机虽不影响上面存量运行中的 EC2 实例（静态稳定性 [[5]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)），却会被移出新实例调度候选池并返回 `insufficient capacity`。更严峻的是，AWS 坦言对于「全区海量宿主机同时租约过期后一齐重连导致 DWFM 拥塞崩塌」的工况，此前「没有既定的运维恢复流程」 [[1]](https://aws.amazon.com/message/101925/)。
2. **Network Manager 缺乏队列水位反压**：每当有 EC2 实例创建或销毁，Network Manager 负责将 ENI、安全组与 VPC 路由规则异步传播至全区转发平面 [[1]](https://aws.amazon.com/message/101925/)。由于缺少按等待队列长度动态限制入队速率的保护，上游积压一旦涌入就会把传播延迟拖长数小时，产出大量「API 显示已启动但网络尚未通畅」的半就绪实例 [[10]](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)。
3. **NLB 健康检查缺少网络就绪校验机制与切区速度上限**：NLB 依托独立分布式共识探活系统周期性检查节点与后端 EC2 目标（默认 30 s 间隔、连续 2 次失败判不健康、5 次成功恢复；不健康时对现存连接回 `TCP RST`，若整 AZ 无健康目标则从 DNS 摘除该 AZ IP，仅在全部启用 AZ 的全部目标齐挂时 fail-open） [[7]](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/target-group-health-checks.html)。事发前，探活既未拦截网络未就绪的新 EC2 实例入池，也未给单台 NLB 自动 AZ 切流加装速度控制（velocity control）上限 [[1]](https://aws.amazon.com/message/101925/) [[8]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)。

### 1.4 潜伏脆弱点三：全球身份锚定美东与跨区降级对「无效脏响应」失明

与 2021 年 12 月 us-east-1 事故（[PM-08](./08-aws-useast1-2021-network-auto.md) [[16]](https://aws.amazon.com/message/12721/)）一脉相承，三条历史遗留耦合在事发前已悄悄刺穿了区域故障边界 [[1]](https://aws.amazon.com/message/101925/)：

- **全球控制台登录回源美东**：使用根账号凭证或通过 `signin.aws.amazon.com` 配置身份联邦的客户，即便业务完全部署在其他大洲区域，在美东 IAM 受损时仍无法登录控制台。
- **跨区域 Redshift 的隐蔽缺陷**：全球所有 AWS 区域的 Redshift 集群在校验 IAM 用户凭证解析用户组时，均存在跨区调用 us-east-1 IAM API 的历史缺陷，仅集群「本地用户」不受影响。
- **AWS Support 跨区切换后的语义脏响应盲区**：Support Center 早已实现跨区自动故障转移并按预期切往他区，但账户元数据子系统返回了「传输成功但内容无效」的脏响应；旁路代码只针对「请求未成功（unsuccessful）」才跳过，反而把合法客户挡在支持工单之外近 3 小时。

---

## 第 2 章 · 逐分钟全栈时间线

本章严格依据 AWS 官方 Post-Event Summary [[1]](https://aws.amazon.com/message/101925/) 还原全栈时间线。2025 年 10 月 19–20 日处于北美太平洋夏令时（PDT，UTC-7），全部时刻按 `UTC = PDT + 7 h` 精确换算，并保留关键节点的官方 PDT 原始口径供核对；官方未细分分钟的内部排障阶段均明标「相对窗口 / 机制推演」，不编造假时间戳。

![06:48 区域 DNS 清空仅持续 2h52m，DWFM 崩塌与 NLB 抖动把全区恢复拉长至 14h32m](assets/09-aws-useast1-2025-dynamodb-dns/fig-02.svg)

### 2.1 第一阶段：空记录引爆、全区建连断崖与初步定位（2025-10-20 06:45–08:25 UTC）

- **06:45–06:47 UTC（10-19 11:45–11:47 PM PDT，一手官方记录）**：ECS、EKS 与 Fargate 的容器启动失败及扩缩延迟记为 06:45 UTC 起，Amazon Redshift 集群创建、修改与查询 API 报错记为 06:47 UTC 起 [[1]](https://aws.amazon.com/message/101925/)。
- **06:48 UTC（10-19 11:48 PM PDT，T+0，一手官方记录）**：主事件正式爆发。陷入长尾重试停顿的 Enactor 1 将一份远落后于当前版本的旧计划覆写到 `dynamodb.us-east-1.amazonaws.com`，随即被完成最新计划推送的 Enactor 2 清理协程删除，区域端点 IP 瞬间清零且自动化进入无法自愈的不一致态 [[1]](https://aws.amazon.com/message/101925/)。同一分钟起，外部客户与所有依赖公共端点的内部服务均无法解析 DynamoDB 建立新连接；EC2 DWFM 宿主机状态核验立即失败；AWS Support Center 跨区切换后因账户元数据返回无效响应开始阻断合法用户。DynamoDB Global Tables 他区副本保持正常读写，但进出 us-east-1 的双向异步复制滞后开始拉长 [[1]](https://aws.amazon.com/message/101925/) [[9]](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)。
- **06:51–06:56 UTC（10-19 11:51–11:56 PM PDT，一手官方记录）**：06:51 UTC 起，Lambda 函数创建/更新失败、SQS/Kinesis 事件源滞后且调用报错；us-east-1 STS API 报错与延迟攀升；IAM 用户控制台登录、美东 IAM Identity Center 及经 `signin.aws.amazon.com` 的全球根账号/联邦登录同步失败。06:56 UTC 起，Amazon Connect 呼叫、聊天与工单处理报错率飙升 [[1]](https://aws.amazon.com/message/101925/)。
- **07:38 UTC（10-20 12:38 AM PDT，T+50 min，一手官方记录）**：受影响服务工程团队协同排障 50 分钟后，精准锁定根因为 DynamoDB 的异常 DNS 状态 [[1]](https://aws.amazon.com/message/101925/)。
- **08:15–08:25 UTC（10-20 1:15–1:25 AM PDT，一手官方记录）**：08:15 UTC 上线临时缓解措施，率先为部分内部服务恢复 DynamoDB 连通并修通关键内部排障工具，解开早期自依赖死锁。身份链路率先止血：08:19 UTC STS 首波恢复；08:20 UTC 跨所有 AWS 区域的 Redshift IAM 用户组查询中断结束（历时 1 h 33 min）；08:25 UTC IAM 登录、Identity Center 与全球控制台登录恢复正常 [[1]](https://aws.amazon.com/message/101925/)。

### 2.2 第二阶段：DNS 人工复原、15 分钟负缓存排空与 DWFM 拥塞崩塌（08:25–12:28 UTC）

- **09:21–09:24 UTC（10-20 2:21–2:24 AM PDT，一手官方记录）**：09:21 UTC Redshift 健康集群恢复查询与变更（但凭据过期触发宿主机替换的集群已卡死在 `modifying` 态）；09:24 UTC Lambda 除崩溃未自愈的 SQS 轮询子系统外恢复主流程。整个 06:48–09:24 UTC（156 min）期间，EC2 DWFM 与全区物理宿主机的租约已大面积超时，不过存量运行中的 EC2 实例始终健康 [[1]](https://aws.amazon.com/message/101925/)。
- **09:25 UTC（10-20 2:25 AM PDT，T+157 min，一手官方记录）**：工程师手工完成全部 DynamoDB DNS 记录恢复 [[1]](https://aws.amazon.com/message/101925/)。就在上游根因解除的同一分钟，EC2 控制面发生致命相变：因租约过期宿主机拒绝调度，新 EC2 启动持续报错 `insufficient capacity`；而 DynamoDB 复通令 DWFM 同时向全区海量租约过期宿主机发起租约重建，任务在排队中耗尽超时后不断重试入队，DWFM 瞬间堕入零正向推进的拥塞崩塌（congestive collapse）。AWS 将 09:25–17:36 UTC（8 h 11 min）界定为 EC2 新启动中断期 [[1]](https://aws.amazon.com/message/101925/)。
- **09:32–09:40 UTC（10-20 2:32–2:40 AM PDT，一手官方记录）**：09:32 UTC 所有 DynamoDB Global Tables 副本追平复制延迟；09:25–09:40 UTC 恰好经过 15 min，各级 DNS 负缓存全部过期，客户全面恢复建连，DynamoDB 一级故障历时 2 h 52 min 彻底收官。同在 09:40 UTC，AWS Support 元数据误拦获缓解（09:58 UTC 补充加固） [[1]](https://aws.amazon.com/message/101925/)。
- **09:25–11:14 UTC（相对窗口：109 min DWFM 亚稳态摸索期，一手窗口 + 机制推演）**：因缺乏针对 DWFM 全局拥塞崩塌的既定预案，且必须确保操作不伤及数百万健康存量虚拟机，团队谨慎试错多轮后确认唯有「外部限流 + 清空老化死队列」方能破环 [[1]](https://aws.amazon.com/message/101925/)。
- **11:14–12:28 UTC（10-20 4:14–5:28 AM PDT，一手官方记录）**：11:14 UTC 工程师对进入 DWFM 的请求实施限流并分批选择性重启 DWFM 主机，瞬间清空腐烂队列、压低处理延迟；期间 11:40 UTC 修复 Lambda 的 SQS 轮询子系统（13:00 UTC 排干消息积压），12:00 UTC Connect 一期聊天报错结束。历经 74 min 爬坡，至 12:28 UTC DWFM 为全区全部宿主机重建有效租约，新 EC2 启动开始恢复（因节流仍有较多 `request limit exceeded`），长达 5 小时 40 分钟的积压旋即涌入 Network Manager [[1]](https://aws.amazon.com/message/101925/)。

### 2.3 第三阶段：Network Manager 积压、NLB 振荡与跨服务二波雪崩（12:28–21:20 UTC）

- **12:30–13:52 UTC（10-20 5:30–6:52 AM PDT，一手官方记录）**：12:30 UTC NLB 连接错误影响窗口开启；13:21 UTC Network Manager 面对海量积压出现显著传播延迟飙升，新启动的 EC2 实例虽已开机却缺乏完整网络连通；13:45 UTC Redshift 团队干预遏制了集群替换工作流积压继续增长；13:52 UTC 监控检出 NLB 健康检查因半就绪新实例入池出现剧烈「失败 ↔ 健康」振荡，拖垮探活系统并触发多 AZ 自动 DNS 切流移出健康容量 [[1]](https://aws.amazon.com/message/101925/)。
- **14:04–15:31 UTC（10-20 7:04–8:31 AM PDT，一手官方记录）**：NLB 探活振荡引爆当天第二波跨服务雪崩。14:04 UTC NLB 探活失效触发 Lambda 内部系统实例终止，受 EC2 启动受阻拖累导致内部池欠配，团队被迫节流 ESM 与异步调用以保同步调用；同一分钟 Amazon Connect 遭遇二波全面受损（呼入忙音断线、呼出失败、提示音失效与无声死音、坐席无法登录且看板滞后）。15:31 UTC STS 同样被 NLB 探活失效拖入第二波高报错与高延迟 [[1]](https://aws.amazon.com/message/101925/)。
- **16:36–16:59 UTC（10-20 9:36–9:59 AM PDT，一手官方记录）**：16:36 UTC 工程师手动禁用 NLB 自动健康检查故障转移，一次性将所有健康节点与后端目标拉回服务，立刻止住 NLB 连接错误；23 分钟后的 16:59 UTC，STS 随之恢复正常 [[1]](https://aws.amazon.com/message/101925/)。
- **17:36–21:20 UTC（10-20 10:36 AM–2:20 PM PDT，一手官方记录）**：历经 5 h 08 min（308 min）排空，Network Manager 传播延迟于 17:36 UTC 归常，新 EC2 启动自 17:37 UTC 起恢复正常（8 h 11 min 启动中断结束）；18:23 UTC EC2 开始逐步松绑请求节流（19:01 UTC 进全面恢复期）；18:27 UTC Lambda 容量补齐、错误消退。最后 1 小时密集收口：20:20 UTC Connect 复原、20:50 UTC EC2 全 API 与连通性完全恢复（14 h 02 min）、21:09 UTC 重开 NLB 自动切流、21:15 UTC Lambda 积压排空、21:20 UTC ECS/EKS/Fargate 全面复原且主事件正式结案（14 h 32 min） [[1]](https://aws.amazon.com/message/101925/)。

### 2.4 第四阶段：主事件结案后的 13 小时长尾（10-20 21:20 UTC – 10-21 11:05 UTC）

区域面板转绿并不等于所有有状态托管工作流债务清零。因节点凭据过期触发宿主机替换而被锁死在 `modifying` 态的 Redshift 集群，直到主事件结束 26 分钟后的 21:46 UTC 才开始启动替换实例排空队列，直至次日 2025-10-21 11:05 UTC（距触发 28 h 17 min / 1,697 min）才全部恢复可用；Amazon Connect 中断期间滞后的实时/历史看板与 Data Lake 数据则排期至 2025-10-28 完成全量回填 [[1]](https://aws.amazon.com/message/101925/)。

| 受影响服务 / 子系统 | 第一波起点（UTC） | 第一波缓解 / 恢复（UTC） | 第二波起点（UTC） | 最终恢复（UTC） | 级联根因链条（一手官方口径 [[1]](https://aws.amazon.com/message/101925/)） |
|---|---|---|---|---|---|
| DynamoDB（含 Global Tables） | 10-20 06:48 | 09:25 DNS / 09:32 GT / 09:40 缓存 | 无 | 10-20 09:40（2 h 52 min） | 3-AZ Enactor TOCTOU 清空端点 + 15 min 负缓存排空 |
| AWS Support Center | 10-20 06:48 | 09:40 缓解（09:58 加固） | 无 | 10-20 09:40（2 h 52 min） | 跨区切流成功，但元数据返回无效脏响应旁路失灵 |
| IAM 登录 / Identity Center | 10-20 06:51 | 08:25（含全球 `signin.aws.amazon.com`） | 无 | 10-20 08:25（1 h 34 min） | 依赖美东 DynamoDB；根账号与联邦登录外溢全球 |
| AWS STS | 10-20 06:51 | 08:19（内部端点修通） | 15:31 | 10-20 16:59（双波跨 10 h 08 min） | 一波受 DynamoDB 影响，二波受 NLB 探活失效连带受波及 |
| EC2（DWFM / Network Mgr） | 10-20 06:48 | 12:28 DWFM / 17:36 新启动恢复 | 连续接力 | 10-20 20:50（14 h 02 min） | 存量实例健康；租约过期 → 109 m 崩塌 → 308 m NM 积压 |
| Network Load Balancer | 10-20 12:30 | 16:36 禁用自动切区止血 | 无 | 10-20 21:09 重开切区（8 h 39 min） | 半就绪 EC2 入池引发探活振荡、过载与误摘健康 AZ |
| AWS Lambda（含 SQS 轮询） | 10-20 06:51 | 09:24 主服务 / 13:00 SQS 排干 | 14:04 | 10-20 21:15（14 h 24 min） | 一波受 DynamoDB/SQS 轮询崩溃，二波受 NLB 误杀缩容 |
| Amazon Connect | 10-20 06:56 | 12:00（聊天等一期恢复） | 14:04 | 10-20 20:20（数据湖回填至 10-28） | 二波叠加 NLB 连接错误与 Lambda 调用报错/延迟 |
| ECS / EKS / Fargate | 10-20 06:45 | 随 EC2 与控制面逐步改善 | 连续接力 | 10-20 21:20（14 h 35 min） | 串联依赖 DynamoDB、EC2 实例启动与 VPC 网络收敛 |
| Amazon Redshift | 10-20 06:47 | 08:20 全球 IAM / 09:21 健康集群 | 替换流积压 | 10-21 11:05（28 h 18 min，距主触发 28 h 17 min） | 跨区 IAM 组解析缺陷 + 凭据过期触发替换卡死 `modifying` |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

DynamoDB 公共端点 DNS 空记录明明在 09:40 UTC 就已彻底清除，为何整个 us-east-1 区域直到 21:20 UTC 才真正脱险，总历时被放大了 5.07 倍？本章逐一拆解驱动这场长尾雪崩的四套跨层动力学机理，并调用纯 Python 标准库复算脚本 `calc/09.py` 给出定量边界。凡引自 AWS 复盘的时间段均标明一手锚点；未披露的微观服务速率、队列深度与停顿频率均明标为「示意参数」。

### 3.1 机理一：3-AZ DNS Enactor TOCTOU 竞态与潜伏概率模型

单机多线程里的检查—执行时间差（TOCTOU），一旦进入 3-AZ 独立并发写入的云端 DNS 自动化系统，就会与长尾网络重试及后台旧版本清理拼装出破坏性极强的状态覆盖。

![一次性新鲜度校验遇上长尾重试延迟，旧计划覆盖新计划后被清理进程当场删除](assets/09-aws-useast1-2025-dynamodb-dns/fig-03.svg)

如上图双帧切片所示，06:48 UTC 的致命交错严格分为四步 [[1]](https://aws.amazon.com/message/101925/)：Enactor 1 拉取旧计划 $`g_1`$ 并在开工前做完一次性新鲜度校验，随后在遍历多类端点时遭遇事务冲突陷入长尾重试停顿；期间 DNS Planner 连续演进多代直至 $`g_2`$（满足 $`g_2 - g_1 \ge G_{\text{clean}}`$），另一可用区的 Enactor 2 迅速将 $`g_2`$ 刷完全部端点并转入清理协程；恰在此时，久滞的 Enactor 1 跳过提交期代际校验（无 Fencing Token [[2]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)）把 $`g_1`$ 逆序覆写回 `dynamodb.us-east-1.amazonaws.com`；紧接着 Enactor 2 的清理协程判定 $`g_1`$ 远旧于 $`g_2`$ 将其直接删除，瞬间抹光区域端点全部 IP 并因活跃指针悬空锁死所有后续自动修复。

为什么这套代码能潜伏多年无事、却终究会引爆？用 `calc/09.py` 的模型 1（锚定 $`N = 3`$ 个 AZ 独立 Enactor，配以示意参数）即可算清：设 Planner 每 $`T_p = 60\,\text{s}`$ 产出一代计划，清理门槛为落后 $`G_{\text{clean}} = 10`$ 代，则 Enactor 1 落入清理射程的最低停顿门槛为：

$$
D_{\text{stall}} \ge G_{\text{clean}} \cdot T_p = 10 \times 60\,\text{s} = 600\,\text{s}\;(10.0\,\text{min})
$$

若 Enactor 2 在单个 $`T_p = 60\,\text{s}`$ 周期内「写完区域端点之后、清理扫描删除旧计划之前」的脆弱缝隙宽为 $`\Delta_{\text{vuln}} = 12\,\text{s}`$（示意），则迟到写入落入致命窗口的条件概率为 $`p_{\text{hit}} = 12 / 60 = 20.0\%`$（`calc/09.py` 以固定种子 20251020 执行 20,000 次蒙特卡洛模拟得 20.07%，与解析值一致）。即便每台 Enactor 平均每 4 年才遭遇一次 10 分钟级极端停顿（$`\lambda_{\text{stall}} = 0.25\,\text{次/年}`$，示意），3-AZ 车队的泊松失效率与平均无故障时间（MTBF）即达：

$$
\lambda_{\text{race}} = N \cdot \lambda_{\text{stall}} \cdot p_{\text{hit}} = 3 \times 0.25 \times 0.20 = 0.15\,\text{次/年}, \qquad \text{MTBF} = \frac{1}{\lambda_{\text{race}}} = 6.67\,\text{年}
$$

按指数分布 $`P(T) = 1 - e^{-\lambda_{\text{race}} T}`$ 计算累积触发概率，并与加入「逐端点提交期 CAS Fencing Token + 非空 RRset 守卫」对照：

| 持续运行年限 $`T`$（示意） | 3-AZ 无提交期 CAS 累积触发概率 | 加入逐端点 Fencing Token + 非空守卫后 | 工程含义 |
|---|---|---|---|
| 1 年 | 13.93% | 0.0% | 常规压测与首年运行大概率平安，极易制造安全错觉 |
| 3 年 | 36.24% | 0.0% | 随 IPv6 等新动态端点并入单一区域计划，长尾停顿风险抬升 |
| 5 年 | 52.76% | 0.0% | 越过 50% 门槛，潜伏竞态从低概率巧合变为必然事件 |

这印证了分布式锁设计的底层铁律：在异步网络中，靠「平时几秒就能跑完」的时序假设永远无法替代存储层原子验证的单调 Fencing Token [[2]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。

### 3.2 机理二：合法 `NODATA` 击穿 Serve-Stale 与 15 分钟负缓存权衡

同样是大面积域名无法解析，此次事故与 Meta 2021（[PM-01](./01-meta-2021-bgp-lockout.md)）在 DNS 协议语义上截然不同：Meta 2021 是边缘权威失联返回 `SERVFAIL`，支持 RFC 8767 `serve-stale` 的递归解析器可继续吐出过期旧 IP 备用保护 [[4]](https://datatracker.ietf.org/doc/html/rfc8767)；而 AWS 2025 中 Route 53 权威服务器全程健康，只是按 RFC 1034 忠实签发了状态码 `NOERROR`、回答段为空的合法空响应（`NODATA`） [[1]](https://aws.amazon.com/message/101925/) [[17]](https://datatracker.ietf.org/doc/html/rfc1034)。递归解析器把这份合法空响应视作最新真相，不仅不会触发 `serve-stale`，还会严格按 RFC 2308 负缓存至 SOA `MINIMUM` 与 SOA `TTL` 二者较小值 [[3]](https://datatracker.ietf.org/doc/html/rfc2308)。

AWS 官方记录证实，09:25 UTC 人工恢复 DNS 后，客户端解析与建连一直恢复到 09:40 UTC——恰好 15 min（900 s） [[1]](https://aws.amazon.com/message/101925/)。用 `calc/09.py` 的模型 2 计算恢复排空曲线 $`R(t) = \sum_i w_i \cdot \min(1, t / T_{\text{neg},i})`$，对比全量遵守 900 s 的均匀最差基线与异构解析器人群（示意权重：30% 截断为 60 s、30% 截断为 300 s、40% 遵循 900 s）：

| 距 09:25 UTC 耗时 | UTC 时刻 | 均匀 900 s 负缓存已恢复比例 | 异构人群（60/300/900 s，示意）已恢复比例 |
|---|---|---|---|
| +0 min | 09:25 | 0.0% | 0.0% |
| +1 min | 09:26 | 6.7% | 38.7% |
| +2 min | 09:27 | 13.3% | 47.3% |
| +5 min | 09:30 | 33.3% | 73.3% |
| +10 min | 09:35 | 66.7% | 86.7% |
| +15 min | 09:40 | 100.0% | 100.0% |

这里潜藏着一对反直觉权衡：以区域内 900,000 个待重连客户端（示意）测算，均匀 900 s 排空将新建连接速率平滑稀释至 `1,000 连接/s`；若盲目把全部 TTL 压至 60 s 换取极速恢复，瞬时重连洪峰将暴涨 15.0x 至 `15,000 连接/s`（异构人群首分钟峰值亦达 `5,800 连接/s`，为均匀基线的 5.8x）。缺少前端连接限流与客户端随机抖动退避 [[18]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter) 时，过短的 TTL 只会把解析等待转化为后端 TLS 握手雪崩。

### 3.3 机理三：DWFM 零吞吐亚稳态、Network Manager 积压与 NLB 振荡正反馈

真正把 2 h 52 min 的上游中断放大 5.07x 至 14 h 32 min 的，是下游三套异步控制回路在恢复期接连触发的亚稳态故障（Metastable Failure） [[6]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf) [[14]](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang) [[19]](https://brooker.co.za/blog/2021/05/24/metastable.html)：即便外部触发源已被彻底摘除，内部超时重试、队列老化与误摘切流仍会把有效吞吐锁死在接近零的深渊。

![DynamoDB 恢复触发全区租约重连惊群，FIFO 队列超时老化把 DWFM 锁死在零吞吐亚稳态](assets/09-aws-useast1-2025-dynamodb-dns/fig-04.svg)

结合上图状态机与 `calc/09.py` 模型 3，三段接力崩塌的定量边界清晰可见：

1. **DWFM 的 FIFO 队列老化临界点与 109 分钟零吞吐死环**：设单套 DWFM 调度单元管理 $`M = 12{,}000`$ 台物理宿主机（示意），稳态租约重建能力为 $`\mu = 180\,\text{租约/min}`$（$`3.0\,\text{s}^{-1}`$），工作流超时红线为 $`W_{\max} = 30\,\text{s}`$（示意）。在先进先出（FIFO）队列下，跌入拥塞崩塌的临界队列深度仅为：

$$
Q_{\text{crit}} = \mu \cdot W_{\max} = 3.0\,\text{s}^{-1} \times 30\,\text{s} = 90\,\text{个请求}
$$

当 09:25 UTC 全区租约过期宿主机同时蜂拥重建租约，哪怕仅有 1,000 个请求瞬间涌入 FIFO 队列，队尾纯排队等待就高达 $`W_q = 1{,}000 / 3.0 = 333.3\,\text{s}`$（超时红线的 11.11 倍）。从队头出队的每一笔任务在调用方眼里早已超时并重新排回队尾，导致 DWFM 在 09:25–11:14 UTC 整整 109 min 里满载空转、有效吞吐（goodput）严格为 0 租约/min [[1]](https://aws.amazon.com/message/101925/) [[10]](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)。直至 11:14 UTC 选择性重启清空死队列并将准入速率限流至服务能力以下（示意 $`\lambda_{\text{adm}} = 165\,\text{租约/min}`$，$`\rho = 0.917`$），M/M/1 期望逗留时间骤降至 $`E[W] = 60 / (180 - 165) = 4.0\,\text{s} \ll 30\,\text{s}`$，全量 12,000 台宿主机在此示意量级下需 72.7 min 线性排空，可用于直观解释官方记录的 74 min 恢复耗时结构（11:14–12:28 UTC） [[1]](https://aws.amazon.com/message/101925/)。

2. **Network Manager 的净排空余量定律**：12:28 UTC 后积压涌向 Network Manager，其排空耗时取决于峰值能力减去新增常态流量的净余量 $`T_{\text{drain}} = B_{\text{backlog}} / (\mu_{\text{nm}} - \lambda_{\text{normal}})`$。按示意参数（常态到达 800 ops/min、峰值能力 1,200 ops/min、净余量 400 ops/min），只要上游冻结攒下相当于 2.5 小时常态流量的积压（120,000 ops），纯线性排干便需 300.0 min（5.00 h），直观说明官方记录的 308 min 恢复窗口（12:28–17:36 UTC，5 h 08 min）如何由有限净余量决定 [[1]](https://aws.amazon.com/message/101925/)。

3. **半就绪实例诱发 NLB 探活振荡与自动 AZ 切流挤兑**：如下图所示，网络未落盘的新 EC2 实例提前入池，引发探活在「失败 ↔ 健康」间高频抖动，既压垮探活子系统本身（产生更多假阴性），又触发多 AZ 自动 DNS 切流移出健康可用区 [[1]](https://aws.amazon.com/message/101925/) [[7]](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/target-group-health-checks.html) [[8]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)。在典型 3-AZ 服务中（示意基线每 AZ 利用率 65.0%），误摘 1 个 AZ 令其余 2 个 AZ 利用率跃升至 97.5%，误摘 2 个 AZ 则冲上 195.0% 瞬间击穿——直接引爆了 14:04 UTC Lambda 内部池误杀缩容、Amazon Connect 与 STS 二波瘫痪；而若配装 25% 速度控制上限封顶自动摘除，残存负载将被硬压在 86.7% 安全区内。

![五段异步控制回路依次接棒放大，把一次 DNS 竞态拖成 14h32m 全区中断与 28h17m 长尾](assets/09-aws-useast1-2025-dynamodb-dns/fig-05.svg)

### 3.4 机理四：「无效脏响应」击穿跨区降级、Redshift 自愈反噬与 PM-08 对照

两条支线失效同样极具普适警示价值：第一，AWS Support Center 虽已按设计成功故障转移至健康区域，但账户元数据子系统吐出了「未报网络/HTTP 错、语义却无效」的脏响应；旁路逻辑只针对调用失败（unsuccessful）跳过，面对包装合法的脏数据反而拒绝了合法用户近 3 小时，说明容错旁路必须校验语义完整性而非仅看状态码 [[1]](https://aws.amazon.com/message/101925/)。第二，Redshift 在节点凭据过期后自动触发「替换底层 EC2 宿主机」工作流，但在 EC2 启动冻结 8 小时以上的非常态窗口里，这套缺乏上游健康感知的自愈动作反而把集群推进阻断查询的 `modifying` 僵死态并拖出 28 h 17 min 长尾，说明底层控制面受损时盲目推进破坏重建型自愈往往比原地静态稳定更具破坏力 [[1]](https://aws.amazon.com/message/101925/) [[5]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。

将 2025 年 PM-09 与四年前 2021-12-07 的 [PM-08](./08-aws-useast1-2021-network-auto.md)（`aws.amazon.com/message/12721/` [[16]](https://aws.amazon.com/message/12721/)）并排对照，可见超大规模云事故的清晰代际迁移：两起事故均由常规弹性/高可用自动化引爆，且均伴随内部工具自依赖与 us-east-1 跨区外溢；但 2021 年的瓶颈是主网互联带宽被无退避连接风暴打满（历时约 7 h），而 2025 年在网络硬件丝毫未损的情况下，纯靠「逻辑竞态 + 五段异步控制回路亚稳态接力」就把中断拉长了整整一倍（14 h 32 min）。当物理冗余日趋完备，云基础设施的下一代风险主战场已全面转向控制回路的动力学稳定性。

---

## 第 4 章 · 反事实推演

基于上述机理与 `calc/09.py`，选取四个关键时间锚点逐一检验「提前布防某道保护机制能截断哪一层级联、需付出什么常态成本、又会引入何种新失效模式」，并与 AWS 官方事后公布的整改承诺逐项对照 [[1]](https://aws.amazon.com/message/101925/)。

![单点加入 Fencing Token 可直接消灭事故，恢复期加准入限流与速度控制可截断 11 小时二级雪崩](assets/09-aws-useast1-2025-dynamodb-dns/fig-06.svg)

### 4.1 锚点一（T-30 d 架构评审）：逐端点 Fencing Token 与清理引用锁

- **改造与预期结果**：将 Enactor 的计划新旧校验从「开工查一次」改造为逐端点写入时的存储层原子 CAS（仅当 `new_plan_gen > endpoint_applied_gen` 才提交 [[2]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)），并把旧计划清理改为两阶段引用计数（禁止删除仍被任一端点引用的代际）。迟到的 Enactor 1 写请求会被提交期 CAS 当场拒收，5 年累积触发概率从示意的 52.76% 归零至 0.0%，整起事故根本不会发生。
- **工程代价与新失效模式**：需在追求极简依赖的 Enactor 与 Route 53 间引入强一致版本协调，略增单次发布延迟；且一旦持久化版本号因异常迁移被写偏至极大值，后续所有合法 DNS 更新都会被持久拒写，必须配离线双人复核的代际重置开关。

### 4.2 锚点二（T+0 触发瞬间）：空 RRset 硬守卫与多端点计划隔离

- **改造与预期结果**：在 DNS 发布出口增设硬不变量——禁止单次自动化变更把核心区域端点有效 IP 清零或缩减超 50%，同时将公共区域端点与 IPv6/FIPS/账号端点拆分为独立发布计划。06:48 UTC 的删除事务会被硬守卫当场拦截，保留上一版健康 IP 集合继续服务，避免全区 `NODATA` 负缓存与全局控制面雪崩。AWS 事后已全球停用 Planner/Enactor 自动化直至修复竞态并加装错误计划防护，正落地在锚点一与锚点二 [[1]](https://aws.amazon.com/message/101925/)。
- **工程代价与新失效模式**：拆分多端点计划会增加跨端点共享负载均衡容量的编排复杂度；而静态最小 IP 下限若过严，在某次极端灾难确实需要大规模紧急摘除受损机房 IP 时可能拖慢止血，须保留强审计的人工 Break-Glass 旁路。

### 4.3 锚点三（T+157 min 恢复瞬间）：DWFM/NM 队列水位限流与 LIFO 弃旧

- **改造与预期结果**：在 09:25 UTC DynamoDB 复通瞬间，DWFM 与 Network Manager 依据等待队列长度自动反压准入速率（钳制 $`\rho \le 0.85`$–$`0.90`$ [[20]](https://brooker.co.za/blog/2022/02/28/retries.html) [[10]](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)），对已超客户端 deadline 的陈旧排队任务直接丢弃或切换 LIFO 搭配抖动退避 [[18]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)。DWFM 将跳过 109 min 拥塞崩塌直接按 ~74 min 线性排空，EC2 启动恢复可提前 6–8 小时并大幅压缩 Redshift 次日长尾。AWS 事后新增 DWFM 恢复规模测试套件并按等待队列大小改进 EC2 数据传播限流，正直接回应此锚点 [[1]](https://aws.amazon.com/message/101925/)。
- **工程代价与新失效模式**：常年维持全区同步租约过期冷重建压测成本高昂；且过载启用 LIFO 或弃旧容易导致尾部宿主机长期饥饿，必须辅以分桶公平排队或老化晋升确保全量宿主机收敛。

### 4.4 锚点四（T+342 min 二级雪崩）：网络就绪校验机制与 NLB 切区速度控制

- **改造与预期结果**：新 EC2 实例须收到 Network Manager 转发规则落盘回执后方可注册进入 NLB 探活池；同时给 NLB 自动 AZ 切流加装速度控制（如示意 25% 容量摘除封顶），把剩余 AZ 负载锁死在 86.7% 以内，彻底截断 12:30–16:36 UTC NLB 连接错误及 14:04 UTC Lambda、Connect、STS 二波雪崩。AWS 已明确承诺为 NLB 补齐自动切区速度控制 [[1]](https://aws.amazon.com/message/101925/)。
- **工程代价与新失效模式**：显式网络就绪校验机制会小幅拉长新实例冷启动耗时；且速度控制天然面临「防误杀 vs 真断区止血慢」张力——若单一占比较高（如 33%–50%）的 AZ 发生真实物理断电，硬封顶可能令部分流量滞留黑洞，须靠独立的 Amazon ARC Zonal Shift 通道快速手动切离 [[13]](https://docs.aws.amazon.com/r53recovery/latest/dg/arc-zonal-shift.html)。

### 4.5 官方整改清单外的两处深层留白

AWS 公布的四大整改项（修复并加固 DynamoDB DNS 自动化、NLB 速度控制、DWFM 规模恢复测试与队列感知传播限流、持续跨服务降 MTTR [[1]](https://aws.amazon.com/message/101925/)）精准击中了本次主要放大器，但仍有两项结构性张力需要云上租户自行防备：其一，只要全球根账号/联邦登录及部分服务的跨区 IAM 查询仍锚定 us-east-1，美东控制面大故障就仍具全球穿透力；其二，Redshift 凭据过期触发替换流暴露出「破坏重建型自愈自动化」在底座冻结时的反噬风险，租户应逐一审计自身自动扩缩与节点轮换控制器在「8 小时无法新建实例」下的退化行为。

---

## 第 5 章 · 回归 SRE 正传的工程落点

本书专注跨层事故全景与机理推演，不堆砌值班命令清单；将 PM-09 暴露的六类结构问题落地为配置阈值、校验脚本与容灾演练 Runbook，请精确回链至《12 本 SRE 正传》对应章节：

### 5.1 数据、租约与 DNS 边缘层：消除无 Fencing Token 并发与空解析风险

- **跨区多活与复制滞后治理**：参见 `DATA-23` [无主仲裁与多活一致性](https://zyaochen.github.io/sre-data/23-leaderless-quorum-consistency/)，结合本次 DynamoDB Global Tables 他区副本照常读写、美东滞后至 09:32 UTC 追平的实况，查核多活读写切换与延迟观测规范。
- **分布式租约与单调 Fencing Token**：参见 `DATA-07` [时钟、租约与 Fencing Token](https://zyaochen.github.io/sre-data/07-clock-lease-fencing/)，将存储端原子 CAS 校验与引用计数清理落地至分布式控制器，并整定大规模宿主机租约超时与续租抖动。
- **权威 DNS 变更闸口与负缓存权衡**：参见 `EDGE-02` [DNS 与全球流量路由](https://zyaochen.github.io/sre-edge/02-dns-global-traffic-routing/)，落实空 RRset 与最大缩减比例硬守卫、SOA `MINIMUM` 负缓存与重连洪峰算术，以及 `NODATA` 击穿 `serve-stale` 的前置防线。

### 5.2 控制回路与亚稳态治理层：打破队列拥塞崩塌与探活误杀

- **亚稳态识别与破环原语**：参见 `CTL-03` [亚稳态故障与拥塞崩塌](https://zyaochen.github.io/sre-control/03-metastable-failures/)，系统查阅 FIFO 临界队列深度 $`Q_{\text{crit}} = \mu W_{\max}`$、LIFO/CoDel 弃旧以及「上游恢复但下游零吞吐」的监控指纹。
- **重试预算与截止时间传播**：参见 `CTL-07` [重试预算与超时截止](https://zyaochen.github.io/sre-control/07-retry-budget-deadline/)，针对上游复通瞬间的重连惊群落实令牌桶重试预算、剩余 deadline 透传与抖动退避。
- **自动化调谐器与爆炸半径封顶**：参见 `CTL-12` [自动化调谐与变更爆炸半径控制](https://zyaochen.github.io/sre-control/12-reconcile-automation-blast-radius/)，提炼 DNS Enactor、NLB 自动切区速度控制与 Redshift 自动替换控制器的通用熔断范式。

### 5.3 平台依赖、区域自举与云容灾层：切断隐性耦合与跨区孤岛生存

- **隐性依赖测绘与脏响应校验**：参见 `PLT-18` [依赖测绘与隐性耦合治理](https://zyaochen.github.io/sre-platform/18-dependency-mapping-hidden-couplings/)，常态审计跨区调用美东 IAM、旁路逻辑漏验语义脏响应及控制面反向依赖托管存储等隐蔽耦合。
- **区域冷启动与分层自举编排**：参见 `PLT-20` [区域冷启动与自举恢复](https://zyaochen.github.io/sre-platform/20-regional-cold-start-bootstrap/)，对照本次「先修内部工具 → 恢复存储 → 限流清队列建租约 → 消化网络积压 → 分步松绑节流」的恢复序固化自举手册与规模演练。
- **流量切离与公有云跨区容灾边界**：参见 `SRE-13` [流量切换与容灾逃逸](https://zyaochen.github.io/sre-runbook/13-traffic-failover/) 与 `SRE-22` [云也会宕机：跨区与多云容灾边界](https://zyaochen.github.io/sre-runbook/22-cloud-also-fails/)，指导云上架构依托静态稳定存量容量抗过单区冻结、配合 ARC Zonal Shift 与跨区切换逃生，并为 IAM/Redshift 类跨区耦合预备本地应急凭证。

| 事故暴露的脆弱环节 | 所属基础设施层 | 精确回链 SRE 正传章节 | 核心工程落点 |
|---|---|---|---|
| 3-AZ DNS Enactor 无提交期 CAS 致旧代覆写并被清理删空 | Data / Edge / Control | `DATA-07` / `EDGE-02` / `CTL-12` | 逐端点单调 Fencing Token、活跃计划引用锁、空 RRset 硬守卫 |
| 合法 `NODATA` 击穿 Serve-Stale 与 15 min 负缓存权衡 | Edge / DNS | `EDGE-02` / `SRE-13` | SOA `MINIMUM` 负缓存整定、重连惊群速率与 TTL 联合评估 |
| DynamoDB 恢复瞬间 DWFM 陷 109 min 零吞吐拥塞崩塌 | Control / Platform | `CTL-03` / `CTL-07` / `PLT-20` | 按队列深度反压准入、LIFO/CoDel 弃旧、全区冷重建规模测试 |
| Network Manager 5 h 08 min 积压与半就绪实例入池 | Control / Network / Platform | `CTL-03` / `CTL-12` / `PLT-20` | 净排空余量预留、网络收敛显式就绪校验机制、队列感知限流 |
| NLB 探活振荡压垮探活系统并误摘健康 AZ | Network / Control / Edge | `CTL-12` / `SRE-13` | NLB 切区速度控制上限、关联失败 fail-open、手动 ARC Zonal Shift |
| 全球登录、他区 Redshift IAM 查询与 Support 脏响应 | Platform / Security / Data | `PLT-18` / `DATA-23` / `SRE-22` | 切断跨区隐性单区锚定、语义完整性旁路校验、本地凭证与多活副本 |

---

## 参考文献

[1] Amazon Web Services, "Summary of the Amazon DynamoDB Service Disruption in the Northern Virginia (US-EAST-1) Region", AWS Post-Event Summaries, 2025-10 [https://aws.amazon.com/message/101925/](https://aws.amazon.com/message/101925/)

[2] Martin Kleppmann, "How to do distributed locking", Martin Kleppmann's Blog, 2016-02-08 [https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)

[3] M. Andrews, "RFC 2308: Negative Caching of DNS Queries (DNS NCACHE)", IETF, 1998 [https://datatracker.ietf.org/doc/html/rfc2308](https://datatracker.ietf.org/doc/html/rfc2308)

[4] D. Lawrence, W. Kumari, and P. Sood, "RFC 8767: Serving Stale Data to Improve DNS Resiliency", IETF, 2020 [https://datatracker.ietf.org/doc/html/rfc8767](https://datatracker.ietf.org/doc/html/rfc8767)

[5] Becky Weiss and Mike Furr, "Static stability using Availability Zones", Amazon Builders' Library [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[6] Nathan Bronson, Abutalib Aghayev, Aleksey Charapko, and Timothy Zhu, "Metastable Failures in Distributed Systems", ACM HotOS 2021 [https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)

[7] Amazon Web Services, "Health checks for Network Load Balancer target groups", Elastic Load Balancing Documentation [https://docs.aws.amazon.com/elasticloadbalancing/latest/network/target-group-health-checks.html](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/target-group-health-checks.html)

[8] David Yanacek, "Implementing health checks", Amazon Builders' Library [https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)

[9] Amazon Web Services, "Global tables - multi-active, multi-Region replication", Amazon DynamoDB Developer Guide [https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)

[10] David Yanacek, "Avoiding insurmountable queue backlogs", Amazon Builders' Library [https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs](https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs)

[11] Mostafa Elhemali et al., "Amazon DynamoDB: A Scalable, Predictably Performant, and Fully Managed NoSQL Database Service", USENIX ATC 2022 [https://www.usenix.org/conference/atc22/presentation/elhemali](https://www.usenix.org/conference/atc22/presentation/elhemali)

[12] Amazon Web Services, "ChangeResourceRecordSets", Amazon Route 53 API Reference [https://docs.aws.amazon.com/Route53/latest/APIReference/API_ChangeResourceRecordSets.html](https://docs.aws.amazon.com/Route53/latest/APIReference/API_ChangeResourceRecordSets.html)

[13] Amazon Web Services, "Zonal shift in ARC", Amazon Application Recovery Controller Documentation [https://docs.aws.amazon.com/r53recovery/latest/dg/arc-zonal-shift.html](https://docs.aws.amazon.com/r53recovery/latest/dg/arc-zonal-shift.html)

[14] Lexiang Huang et al., "Metastable Failures in the Wild", USENIX OSDI 2022 [https://www.usenix.org/conference/osdi22/presentation/huang-lexiang](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)

[15] Amazon Web Services, "Amazon DynamoDB endpoints and quotas", AWS General Reference [https://docs.aws.amazon.com/general/latest/gr/ddb.html](https://docs.aws.amazon.com/general/latest/gr/ddb.html)

[16] Amazon Web Services, "Summary of the AWS Service Event in the Northern Virginia (US-EAST-1) Region", AWS Post-Event Summaries, 2021-12 [https://aws.amazon.com/message/12721/](https://aws.amazon.com/message/12721/)

[17] P. Mockapetris, "RFC 1034: Domain Names - Concepts and Facilities", IETF, 1987 [https://datatracker.ietf.org/doc/html/rfc1034](https://datatracker.ietf.org/doc/html/rfc1034)

[18] Marc Brooker, "Timeouts, retries, and backoff with jitter", Amazon Builders' Library [https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)

[19] Marc Brooker, "Metastability and Distributed Systems", Marc's Blog, 2021-05-24 [https://brooker.co.za/blog/2021/05/24/metastable.html](https://brooker.co.za/blog/2021/05/24/metastable.html)

[20] Marc Brooker, "Fixing retries with token buckets and circuit breakers", Marc's Blog, 2022-02-28 [https://brooker.co.za/blog/2022/02/28/retries.html](https://brooker.co.za/blog/2022/02/28/retries.html)

---

上一篇：[PM-08](./08-aws-useast1-2021-network-auto.md) · 下一篇：[PM-10](./10-gcp-2025-service-control.md) · [目录](./README.md)
