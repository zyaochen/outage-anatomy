# PM-11｜数据面与亚稳态｜GitHub 2018 43 秒闪断：美东光链路抖动如何演变为 24 小时 MySQL 脑裂

> 2018 年 10 月 21 日，一次持续仅 43 秒的 100G 光设备例行更换闪断，将全球最大的代码托管平台拖入了长达 24 小时 11 分钟的服务降级与长尾恢复。根因不在网络中断本身，而在于运行于 Raft 共识之上的高可用控制面 Orchestrator 严格正确地履行了跨地域自动切主职责，而它所调度的 MySQL 数据面却运行在无 Fencing 隔离的异步复制之上——控制面的果断与数据面的物理复制滞后正面相撞，在 43 秒内锁死了双向无损回切的全部路径。

## 核心结论

- **43 秒闪断被放大 2,025 倍为 24 小时 11 分钟的真正倍增器，是控制面与数据面的一致性语义错位**：Orchestrator 借助横跨美东主数据中心、美西数据中心与美东公有云的 Raft 法定多数派，在美东主中心被光设备割断的 43 秒内合法当选新 Leader，并将多个核心 MySQL 集群自动切主至美西 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[2]](https://github.com/openark/orchestrator) [[3]](https://raft.github.io/raft.pdf)。然而，异步复制下的美东旧主仍留存数秒未同步写事务；43 秒后链路自愈，应用流量立刻涌向美西新主，导致东西两岸 MySQL 集群的 GTID 集合互不包含，单向逆转皆会造成永久数据丢失 [[4]](https://dev.mysql.com/doc/refman/8.4/en/replication-gtids-concepts.html)。
- **保护数据完整性的正确价值排序，将集群锁入难以自愈的亚稳态**：当事故指挥官与数据库工程团队在 23:11–23:13 UTC 到位并进入回滚评估窗口时，美西新主库已接收近 40 分钟业务写入 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。定量模型（示意参数）表明，抛弃美西新写入的损失规模约为抛弃美东孤儿事务的 461.5 倍。为守住零用户数据丢失底线，团队果断放弃直接回切，忍受美东应用跨海岸访问美西主库的 70 ms RTT 降级（单请求数据库往返放大 70.0 倍），并于 23:19 UTC 主动暂停 Webhook 投递与 GitHub Pages 构建 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[5]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)。
- **多 TB 数据重建带宽墙、高峰期副本延迟追平与百万级积压泄洪，共同锁定了 24 小时的物理恢复下界**：核心 MySQL 集群体积从数百 GB 直至近 5 TB，每集群挂载多达数十台只读副本 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。按每 4 小时公有云对象存储备份的常规下载、校验、解压与追平路径复算，单 5 TB 集群需 11.09 小时；直到 06:51 UTC 工程师改由美西在线节点直传快照绕开云出口瓶颈，单集群重建才压至 2.64 小时并在 11:12 UTC 完成全部主库回切。此后 11:12–16:24 UTC（5 小时 12 分钟）数十台已有只读副本在欧美工作日高峰写入下呈幂律追平、至 13:15 UTC 延迟反升后靠美东公有云临时副本卸压才切回原拓扑，随后 16:45–23:03 UTC（6 小时 18 分钟）继续限流消化逾 500 万条 Webhook 事件与 8 万次 Pages 构建积压（中途修复约 20 万条超内部 TTL 被丢弃问题），共同构成了 11:12 UTC 至 23:03 UTC 的 11 小时 51 分钟长尾 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **控制面探活时间常数与沟通平面循环耦合构成了两级次生放大器**：面向同城单机故障调优的 28.0 秒示意切主触发器缺乏跨岸 Hold-Down 冷静期，直接超出 43 秒物理维护闪断 [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones) [[7]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)；同时，官方状态博客依赖 GitHub Pages 构建管道，致使 23:19 UTC 暂停 Pages 止血时锁死了官方发声通道，直至 07:46 UTC 才发出深度更新 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[8]](https://sre.google/sre-book/managing-incidents/)。
- **跨地域数据库高可用的硬边界，是将自动切主域锁死在低延迟强一致域内**：跨海岸强半同步（71.5 ms，放大 35.75 倍）与三地域 Raft（36.5 ms，放大 18.25 倍）对高并发串行事务栈代价高昂。工程最优解是在同城可用区启用半同步复制与自动切主（写延迟仅由 2.0 ms 升至 3.0 ms），将跨地域切换锁死为带 Fencing 的人工确认机制，并预设多 TB 专线直传路径与带外状态平面 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[9]](https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html) [[10]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。

| 档案维度 | 事故核验记录 |
| --- | --- |
| 发生日期与 UTC 窗口 | 2018-10-21 22:52 UTC 至 2018-10-22 23:03 UTC（持续 24 小时 11 分钟） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 影响范围 | 多个核心功能分片 MySQL 集群跨岸降级；Webhook 投递与 GitHub Pages 构建在大部分时段停摆；部分页面元数据不一致；核心数据库最终零用户数据丢失（截至 2018-10-30 复盘发布时，最繁忙集群之一含 954 条未复制 binlog 仍在分析与手工对账），16:45 UTC 重放初期约 20 万条超内部 TTL 的 Webhook 负载被丢弃 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 跨越基础设施层 | 物理光传输层（100G 光设备）→ 广域网互联层（美东枢纽与主 DC 分区）→ 控制面共识层（Orchestrator Raft）→ 数据面存储层（MySQL 异步复制与 GTID）→ 业务与沟通平面（Webhook / Pages / 状态博客） |
| 直接触发源 | 例行更换故障 100G 光设备导致美东网络枢纽与美东主数据中心断联 43 秒 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 核心放大器 | 跨三地部署的 Orchestrator Raft 在缺乏跨地域切主约束与旧主 Fencing 下自动切主美西，与异步复制滞后撞出不可逆双主分叉 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[2]](https://github.com/openark/orchestrator) |
| 恢复瓶颈 | 数百 GB 至近 5 TB 的 MySQL 集群从每 4 小时公有云备份下载、校验、解压与装载带宽受限；切回美东后数十台已有只读副本在欧美高峰写入下复制追平受阻（5 h 12 min）及逾 500 万 Webhook / 8 万 Pages 构建积压泄洪（6 h 18 min）；状态博客与 GitHub Pages 循环耦合 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 一手复盘来源 | GitHub Engineering 官方复盘 *October 21 post-incident analysis*（2018-10-30 发布） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

把 2018 年 10 月的 GitHub 放回当时的工程语境中审视，它远非粗糙脆弱的临时系统，相反，它是一套经过多轮容灾演练验证的经典混合基础设施架构：既有自建裸金属机房的亚毫秒延迟，又有跨北美东西海岸的异地热备、基于 Raft 共识的开源拓扑编排器 Orchestrator 以及每 4 小时落盘至公有云对象存储的定期异地备份 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[2]](https://github.com/openark/orchestrator)。正因每个单点组件在自身职责内都符合高可用教科书标准，潜伏在层间边界的三个结构性耦合才得以长期隐身。

### 1.1 三地混合拓扑与功能分片 MySQL 的常态假设

事发前，GitHub 将核心非 Git 对象元数据（用户与权限、仓库索引、Issue、Pull Request、评论、Webhook 规则与 GitHub Pages 构建状态）按业务域水平拆分为多个功能分片 MySQL 集群 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。受影响集群的数据体积从数百 GB 跨越至接近 5 TB，为承载全球开发者高并发读写，每个主集群下均挂载了多达数十台只读副本 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

物理拓扑横跨三个独立站址域 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)：

- **美东主数据中心（Primary US East Coast DC）**：自建裸金属核心机房，承载绝大部分在线 Web/API 应用服务器与全部核心 MySQL 集群的活跃写主库和主力只读副本池。常态下应用与主库同处美东局域网，单次 SQL 往返在亚毫秒至 1 毫秒量级，这是上层连接池容量与请求超时阈值的隐性物理前提。
- **美西数据中心（US West Coast DC）**：跨北美大陆的自建灾备中心，与美东主中心之间光缆物理往返延迟（RTT）在 70 ms 量级（示意参数）。美西为各核心分片维护了完整热备副本池，通过 MySQL 原生异步复制持续拉取美东 binlog，用于美东彻底瘫痪时接管全站流量。
- **美东公有云节点（US East Coast Public Cloud）**：位于美东公有云上的弹性与第三方仲裁资源池，既接收每 4 小时一次的 MySQL 异地对象存储全量备份，也部署了部分 Orchestrator 实例以在两座自建机房之外充当第三投票域，防止双机房平票僵局 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[3]](https://raft.github.io/raft.pdf) [[11]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。

### 1.2 潜伏脆弱点一：控制面 Raft 多数派与数据面异步复制的语义断层

GitHub 采用 `openark/orchestrator` 承担全站 MySQL 复制拓扑发现与自动切主 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[2]](https://github.com/openark/orchestrator)。Orchestrator 通过 Raft 共识在多个实例间选举唯一 Active Leader 驱动拓扑变更 [[2]](https://github.com/openark/orchestrator) [[3]](https://raft.github.io/raft.pdf)。为消除控制面单点，节点被分散部署于美东主中心、美西数据中心与美东公有云三地 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。以典型 5 节点三地模型为例（示意参数）：美东主中心 2 票、美西 2 票、美东公有云 1 票，法定多数派为 $`\lfloor 5/2 \rfloor + 1 = 3`$ 票。常态下美东主中心节点担任 Raft Leader。

![美东主中心孤立后美西与公有云凑齐法定多数，合法但错误地夺取主库控制权](assets/11-github-2018-split-brain/fig-01.svg)

当美东核心网络枢纽与自建美东主数据中心之间的 100G 光链路突然断联 43 秒时，美东主中心内的 2 个 Orchestrator 节点因失去多数派心跳而严格按 Raft 协议退位；与此同时，美西的 2 个节点与美东公有云的 1 个节点彼此依然可达，瞬间凑齐 3/5 法定多数派选出新 Leader [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[3]](https://raft.github.io/raft.pdf)。从美西与公有云视角探测，美东全部主库与副本均不可达，美西副本全部在线且报告上游失联，完全满足 Orchestrator 的 `DeadMaster` 判定规则，于是新 Leader 合法地将多个核心集群自动切主至美西 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[2]](https://github.com/openark/orchestrator)。

致命断层在于：控制面的强一致共识绝不等价于数据面的强一致切换。Raft 只保证全网唯一控制器下达了切主指令，却无法约束 MySQL 原生异步复制的物理滞后，也没有配备存储层单调递增 Fencing Token 或带外电源隔离（STONITH）去强制冻结被孤立在美东机房里的旧主库 [[9]](https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html) [[10]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。美东旧主在断联前夕已本地提交却未传到美西的在途 binlog，以及美东局域网内应用在断联后最初几秒写入的本地事务，永久落进了美东 InnoDB 与 GTID 历史中 [[4]](https://dev.mysql.com/doc/refman/8.4/en/replication-gtids-concepts.html)。控制面完美遵守了协议，数据面却因此裂开不可自动愈合的双主伤口。

### 1.3 潜伏脆弱点二：秒级探活超时与物理光层维护窗口的时间尺度碰撞

物理网络层（L1/L2）与数据库高可用层在时间尺度上存在严重错配。网络运维在更换一块故障 100G 光设备时，数十秒级别的链路重协商或光保护倒换属于常见瞬态抖动，通常默认传输层重试会平滑吸收 [[7]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)。而数据库团队为压低「同机房单台 MySQL 物理机烧毁」的 RTO，将 Orchestrator 轮询（默认 `InstancePollSeconds = 5 s` [[2]](https://github.com/openark/orchestrator)）与自动切主链路调校到 20–30 秒区间。

当这套针对同城单机宕机的秒级自动切主机制，在没有任何跨地域冷静期（Hold-Down）和作用域围栏的情况下，被直接允许触发「跨美东-美西整站主库迁移」时，43 秒的轻型瞬态维护闪断就会精准超出约 28 秒的控制面红线，把可自愈的短暂抖动不可逆地升级为 24 小时灾难。这直接违背了 Amazon Builders' Library 提出的静态稳定性原则：面对外部控制或链路瞬态抖动，数据面应优先维持现有稳态而非急于执行重型控制面拓扑改写 [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。

### 1.4 潜伏脆弱点三：多 TB 备份带宽墙与状态沟通平面的循环自锁

恢复侧潜伏着两处平时极难在单机演练中暴露的瓶颈 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)：
1. 公有云对象存储每 4 小时备份面向的是灾难合规归档，一旦多个高达近 5 TB 的集群同时需要经公有云出口下载、哈希校验、解压装载并追平 4–6 小时增量 binlog，跨云出口带宽与本地磁盘顺序写立刻成为长达十余小时的物理硬墙；主库切回后，落后数小时的数十台已有只读副本在业务高峰写入下仍面临复制追平瓶颈，叠加暂停半日所攒下的海量 Webhook 与 Pages 队列泄洪，进一步拉长收口周期 [[12]](https://sre.google/sre-book/handling-overload/)。
2. GitHub 官方事故状态博客的发布构建管道直接依赖自家 GitHub Pages [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。一旦数据库分叉迫使 SRE 暂停 Pages 构建以阻断脏数据对外传播，官方发声通道也就随之被自我锁死，违背了观测与沟通平面物理独立于业务平面的基本准则 [[8]](https://sre.google/sre-book/managing-incidents/) [[13]](https://sre.google/sre-book/release-engineering/)。

---

## 第 2 章 · 逐分钟全栈时间线

以下全栈时间线严格锚定 GitHub 2018-10-30 官方事后分析报告中的全部 UTC 精确时刻 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。凡官方复盘未公布分钟级时刻的底层机制演变环节，一律以相对窗口书写并明标「机制推演」，不编造任何未经核实的时间戳。

![43 秒美东光缆闪断触发跨岸自动切主，经双主分叉演变为 24 小时 11 分钟全站降级](assets/11-github-2018-split-brain/fig-02.svg)

### 2.1 第一阶段：43 秒闪断触发无声切主与双主固化（2018-10-21 22:52 UTC – 23:02 UTC）

- **2018-10-21 22:52 UTC（T+0，光传输维护触发）**：运维人员在美东核心网络枢纽例行更换一台故障 100G 光设备，导致美东网络枢纽与美东主数据中心之间的外部连通性中断精确的 43 秒 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。美东主数据中心内部局域网仍正常运转，被切断的是该数据中心通往广域网枢纽（进而连接美西与美东公有云）的出口。
- **T+0 s 至 T+43 s（分区窗口内，机制推演）**：美东主中心内的 Orchestrator 节点因失联丧失多数派支持而按 Raft 协议退位；美西数据中心与美东公有云上的 Orchestrator 节点迅速形成多数派选出新 Leader [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[3]](https://raft.github.io/raft.pdf)。新 Leader 连续探活确认美东全部主库与副本不可达、美西热备副本健康在线，于是在 43 秒窗口尚未结束前触发自动故障转移，将多个核心 MySQL 集群切主至美西数据中心并更新路由发现 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[2]](https://github.com/openark/orchestrator)。
- **T+43 s 之后（网络自愈，双主分叉固化）**：43 秒后光设备更换完毕，美东主中心连通性恢复 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。但路由已指向美西新主，美东主中心内的应用层立即跨北美大陆向美西新主库写入；而美东原主库本地已包含一小段断联前夕及隔离瞬间未异步复制到美西的已提交写事务。东西两岸集群各自持有对方日志中没有的数据，GTID 分叉成立，无法通过简单指令安全回切 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[4]](https://dev.mysql.com/doc/refman/8.4/en/replication-gtids-concepts.html)。
- **22:54 UTC（T+2 min，告警雪崩）**：内部监控系统涌出大量告警 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。美东应用层每次跨岸写主库需承受约 70 ms RTT，引发连接池堆积、超时 5xx 飙升与部分页面元数据读写不一致 [[14]](https://sre.google/sre-book/addressing-cascading-failures/) [[15]](https://datatracker.ietf.org/doc/html/rfc9110)。
- **23:02 UTC（T+10 min，一线查明拓扑异动）**：一线工程师查询 Orchestrator API 检查数据库拓扑，震惊地发现多个受影响集群的活跃拓扑视图里只剩下美西节点，美东节点已全线脱离主链 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

### 2.2 第二阶段：变更冻结、数据完整性拍板与主动止血（23:07 UTC – 2018-10-22 00:05 UTC）

- **23:07 UTC（T+15 min，锁定发布工具）**：响应人员人工锁定内部部署工具，全面冻结代码发布与配置变更，阻断常规发布在拓扑降级期引发二次损坏 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[13]](https://sre.google/sre-book/release-engineering/)。
- **23:09 UTC（T+17 min，事件升级）**：一线确认故障面广且无法快速自愈，正式升级事故响应等级 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[8]](https://sre.google/sre-book/managing-incidents/)。
- **23:11–23:13 UTC（T+19–21 min，指挥部接管与核心抉择）**：事故指挥官介入、数据库工程团队全部到位展开深入取证 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。在随后展开的回滚风险评估窗口中，美西新主库已连续承接近 40 分钟的真实业务写入。团队面临「强切美东快速消除延迟但永久丢弃数十分钟美西用户数据」与「坚守美西数据完整性但承受跨岸降级并全量重装美东」的抉择。指挥部果断拍板优先保护数据完整性：绝不丢弃美西写入，封存美东旧主留待事后人工比对合并那极短数秒的冲突写入，准备全面重建美东集群 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **23:19 UTC（T+27 min，暂停 Webhook 与 Pages 止血）**：为保护一致性边界并给高延迟主库卸压，团队主动暂停 Webhook 投递与 GitHub Pages 构建 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[12]](https://sre.google/sre-book/handling-overload/)。此举阻断了不一致状态误触发外部 CI/CD 的外溢风险，但也意外切断了依赖 Pages 的官方状态博客发布链。
- **2018-10-22 00:05 UTC（T+1 h 13 min，敲定重建方案）**：数据库团队确定恢复总路线：从每 4 小时归档在公有云对象存储的异地备份中重建干净的美东 MySQL 节点，接回美西主库追平全部增量复制日志后再安全回切美东 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

### 2.3 第三阶段：多 TB 备份瓶颈、美西直传突围与主库归位（00:41 UTC – 11:12 UTC）

- **00:41 UTC（T+1 h 49 min，全线启动云备份恢复）**：全部受影响功能分片 MySQL 集群启动公有云备份恢复流程，涵盖多 TB 数据跨云下载、校验和验证、解压装载与 InnoDB 前滚准备，耗时以数小时计 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **06:51 UTC（T+7 h 59 min，切换美西直传绕开云瓶颈）**：经过 6 小时 10 分钟后，部分体积较小的集群完成恢复开始追平美西复制；针对进度滞后的巨型集群，工程师发现直接从美西在线节点向美东传输快照可彻底绕开公有云下载带宽瓶颈，遂迅速切换传输路径，估算剩余核心恢复需约 2 小时 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **07:46 UTC（T+8 h 54 min，迟到的官方状态博客更新）**：在克服官方博客同样依赖已暂停的 GitHub Pages 这一发布阻塞后，GitHub 终于对外发布了详尽状态进展博客 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[8]](https://sre.google/sre-book/managing-incidents/)。
- **11:12 UTC（T+12 h 20 min，全部主库切回美东）**：所有受影响 MySQL 集群的美东节点追平美西复制并完成受控切主，全部数据库主库回归美东主数据中心，全站核心交互延迟大幅回落，主数据面正式脱离跨岸高延迟亚稳态 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

### 2.4 第四阶段：只读副本延迟追平与积压队列泄洪（11:12 UTC – 23:03 UTC）

- **11:12 UTC 至 16:24 UTC（5 小时 12 分钟，只读副本延迟追赶与美东公有云扩容卸压）**：主库切回美东后，数十台已有只读副本仍落后主库数小时；随欧美工作日高峰写入上升，复制追平呈幂律衰减，至 13:15 UTC 延迟反升，团队启用早期在美东公有云额外开通的只读副本分摊读压力后，才在 16:24 UTC 追平并切回原拓扑 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **16:45 UTC 至 23:03 UTC（6 小时 18 分钟，积压队列泄洪与 TTL 丢包纠偏）**：全站保持 red 状态以消化积压的逾 500 万条 Webhook 事件与 8 万次 GitHub Pages 构建；重放初期约 20 万条 Webhook 负载因超内部 TTL 被丢弃，团队紧急暂停并推送调大 TTL 的热修复后持续泄洪至 23:03 UTC [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[12]](https://sre.google/sre-book/handling-overload/)。
- **2018-10-22 23:03 UTC（T+24 h 11 min，彻底恢复正常）**：全部积压队列彻底清零，持续 24 小时 11 分钟的事故正式关闭 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。截至 2018-10-30 官方复盘发布时，团队已捕获各受影响集群未复制到美西的 binlog（最繁忙集群之一含 954 条写入），正逐一分析哪些可自动对账、哪些需联系用户手工核对；核心数据库最终零用户数据丢失，但 16:45 UTC 积压重放期间曾有约 20 万条超内部 TTL 的 Webhook 负载被丢弃 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

| 绝对时刻（UTC） | 相对耗时 | 所在层级 | 核心事件与核验口径 |
| --- | --- | --- | --- |
| 2018-10-21 22:52 | T+0 | 物理光层 / 网络层 | 例行更换故障 100G 光设备致美东网络枢纽与美东主 DC 断联 43 秒（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 22:52:00 – 22:52:43 | 0–43 s | 控制面 / 数据面 | 美东 Orchestrator 按 Raft 失主，美西与公有云凑齐多数派自动切主美西；恢复后应用写入美西，与美东未同步事务形成双主分叉（机制推演 + 一手结论） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 22:54 | T+2 min | 监控 / 应用层 | 内部监控大量告警，跨岸高延迟与局部元数据不一致显现（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 23:02 | T+10 min | 控制面排障 | 查 Orchestrator API 发现受影响集群拓扑仅剩美西节点（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 23:07 | T+15 min | 发布控制面 | 人工锁定内部部署工具冻结全部生产变更（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 23:09 – 23:13 | `T+17–21 min` | 事故指挥 / DB 团队 | 升级响应、IC 介入、DB 团队到位；随后评估窗内美西累积近 40 分钟业务写入，拍板保数据不回滚（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 23:19 | T+27 min | 业务止血层 | 主动暂停 Webhook 投递与 GitHub Pages 构建以保一致（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 2018-10-22 00:05 | `T+1 h 13 min` | 灾备决策层 | 确定从每 4 小时公有云备份重建美东节点、接回美西追平并回切（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 00:41 | `T+1 h 49 min` | 存储恢复层 | 全部受影响 MySQL 集群启动多 TB 备份下载、校验、解压与装载（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 06:51 | `T+7 h 59 min` | 网络 / 存储层 | 部分集群开始追平；改由美西直传快照绕开云带宽瓶颈，估算 2 小时恢复（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 07:46 | `T+8 h 54 min` | 外部沟通层 | 突破状态博客依赖 GitHub Pages 的耦合自锁，发布深度状态通报（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 11:12 | `T+12 h 20 min` | 数据面归位 | 全部 MySQL 主库切回美东主 DC，延迟大幅下降（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 13:15 – 16:24 | `T+14 h 23 min` – `T+17 h 32 min` | 只读副本 / 公有云 | 欧美高峰写入致副本复制延迟反升；启用美东公有云临时只读副本卸压，16:24 追平并切回原拓扑（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |
| 16:45 – 23:03 | `T+17 h 53 min` – `T+24 h 11 min` | 异步队列 / 全局收口 | 保持 red 态泄洪逾 500 万 Webhook 与 8 万 Pages 构建；暂停调大 TTL 修复约 20 万条丢包后于 23:03 清零（一手复盘） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

为了看清 43 秒物理抖动何以精确演化为 24 小时 11 分钟跨日停摆，本章依托配套纯标准库复算脚本 `calc/11.py` 建立三个跨层定量模型，分别核算触发窗口碰撞、异步日志分叉不对称与多 TB 恢复带宽墙。凡官方复盘未直接披露的超时期、QPS 与带宽数值，均已明确标注为「示意参数」。

### 3.1 机理一：43 秒分区窗口与 Orchestrator 探活切主超时的正面碰撞

在 `calc/11.py` 模型 1 中，控制面从感知断联到美西新主库完成路由生效的串行总耗时 $`T_{\text{trigger}}`$ 为：

$$
T_{\text{trigger}} = T_{\text{raft}} + N_{\text{confirm}} \cdot T_{\text{poll}} + T_{\text{promote}} + T_{\text{route}} + T_{\text{hold}}
$$

代入基线示意参数：美西与公有云 3/5 多数派完成 Raft 新任期选主 $`T_{\text{raft}} = 3.0\text{ s}`$ [[3]](https://raft.github.io/raft.pdf)；拓扑轮询周期 $`T_{\text{poll}} = 5.0\text{ s}`$（`openark/orchestrator` 默认 `InstancePollSeconds = 5 s` [[2]](https://github.com/openark/orchestrator)），连续确认轮次 $`N_{\text{confirm}} = 3`$（探测窗 $`T_{\text{detect}} = 15.0\text{ s}`$）；副本位点比对与 `STOP SLAVE / RESET SLAVE ALL` 提主耗时 $`T_{\text{promote}} = 6.0\text{ s}`$；路由与服务发现收敛 $`T_{\text{route}} = 4.0\text{ s}`$；事发前未设跨岸冷静期 $`T_{\text{hold}} = 0.0\text{ s}`$。算得基线总触发耗时为：

$$
T_{\text{trigger, base}} = 3.0 + 3 \times 5.0 + 6.0 + 4.0 + 0.0 = 28.0\text{ s} < 43.0\text{ s}
$$

这意味着在第 28.0 秒美西新主库就已合法登基，距离 43.0 秒链路恢复尚余 $`15.0\text{ s}`$。若假设物理光设备切换引发的瞬态网络中断服从均值 $`\mu = 25.0\text{ s}`$ 的指数尾部分布（示意参数），则单次维护触发跨岸误切的概率为 $`P_{\text{false}} = \exp(-T_{\text{total}} / \mu)`$。对 $`T_{\text{hold}}`$ 进行五档扫描，实跑结果如下：

| 冷静期方案（示意参数） | 跨岸 Hold-Down $`T_{\text{hold}}`$ | 总切主耗时 $`T_{\text{total}}`$ | 是否超出 43 s 分区 | 相对 43 s 裕度 | 示意瞬断误切概率 $`P_{\text{false}}`$ |
| --- | --- | --- | --- | --- | --- |
| 基线无冷静期（2018 默认态） | 0.0 s | 28.0 s | 碰撞（触发双主） | -15.0 s | 32.6280% |
| 短冷静期（30 s） | 30.0 s | 58.0 s | 安全拦截 | +15.0 s | 9.8274% |
| 中等冷静期（60 s） | 60.0 s | 88.0 s | 安全拦截 | +45.0 s | 2.9599% |
| 保守冷静期（120 s） | 120.0 s | 148.0 s | 安全拦截 | +105.0 s | 0.2685% |
| 严格冷静期（300 s） | 300.0 s | 328.0 s | 安全拦截 | +285.0 s | 0.0002% |

定量结果显示，28.0 秒基线下每次例行光网络抖动竟有 32.6280% 的概率诱发灾难性跨岸误切；仅增加 60 秒冷静期即可将总门槛推至 88.0 秒（+45.0 秒安全裕度）并把误切概率压低一个数量级至 2.9599%，增至 300 秒则趋近于零（0.0002%） [[7]](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)。但该模型的失效边界同样明确：冷静期只能滤除短于 $`T_{\text{total}}`$ 的瞬态闪断；若遭遇持续 15 分钟的跨海岸光链路挖断，只要数据面仍是无 Fencing 异步复制，纯靠时间窗的跨地域自动切主依然会在超时后劈出双主分叉。

### 3.2 机理二：GTID 单调性断裂与 461.5 倍抛弃代价不对称

在 MySQL GTID 复制协议中，将节点 $`A`$ 无损挂接为节点 $`B`$ 的从库，必须严格满足子集不变式 $`G_A \subseteq G_B`$（即 $`G_A \setminus G_B = \emptyset`$） [[4]](https://dev.mysql.com/doc/refman/8.4/en/replication-gtids-concepts.html)。只要美东旧主持有哪怕极短数秒的游离孤儿事务（Errant Transactions），双向直接回切都会导致数据永久丢失或复制 1032/1062 主键冲突中断。

![异步复制残留的数秒孤儿事务令美东与美西 GTID 彻底分叉，双向回切均会丢数据](assets/11-github-2018-split-brain/fig-03.svg)

在 `calc/11.py` 模型 3 中，设单核心分片写速率为 $`\lambda_w = 500\text{ tx/s}`$（示意参数）：
- 美东孤儿事务集 $`G_{\text{east}} \setminus G_{\text{west}}`$：正常跨岸异步复制存在 $`T_{\text{lag}} = 0.20\text{ s}`$ 在途窗口（含 $`N_{\text{inflight}} = 100\text{ tx}`$），叠加断联后美东机房内部应用在连接池耗尽前持续 $`T_{\text{orphan}} = 5.0\text{ s}`$（示意参数）的本地残留写，合计 $`N_{\text{east, orphan}} = 500 \times (0.20 + 5.0) = 2{,}600\text{ tx}`$。
- 美西新写入集 $`G_{\text{west}} \setminus G_{\text{east}}`$：43 秒链路恢复后，至评估回滚决策的约 40 分钟窗口（$`T_{\text{eval}} = 2{,}400\text{ s}`$） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) 内，美西新主累计写入 $`N_{\text{west, new}} = 500 \times 2{,}400 = 1{,}200{,}000\text{ tx}`$。

两者抛弃代价的不对称比达到：

$$
\frac{N_{\text{west, new}}}{N_{\text{east, orphan}}} = \frac{1{,}200{,}000}{2{,}600} \approx 461.5\times
$$

抛弃 120 万条已向开发者返回成功的真实写入在工程伦理上绝不可接受，而 2,600 条美东孤儿事务又彻底破坏了 GTID 子集单调性，迫使团队只能以美西为权威历史、封存美东旧主待事后人工合并并推倒重装美东集群 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

为什么不能直接开启跨海岸强同步复制以消灭这 200 ms 窗口？模型 3 进一步对比了四种架构在本地 SSD `fsync` 耗时 $`1.5\text{ ms}`$、同城可用区 RTT $`1.5\text{ ms}`$、美东-美中仲裁区 RTT $`35.0\text{ ms}`$、美东-美西跨岸 RTT $`70.0\text{ ms}`$ 与 $`C = 64`$ 并发写连接（示意参数）下的真实性能代价：

| 复制与选主架构（示意参数） | 单事务提交延迟 | 相对基线放大倍数 | 单连接串行 TPS | 64 并发吞吐 TPS | 43 秒闪断分叉 / 丢数风险 |
| --- | --- | --- | --- | --- | --- |
| A：跨岸异步 + 跨区自动切主（2018 基线） | 2.0 ms | 1.00x | 500.0 | 32,000 | 高危（2,600 条孤儿事务诱发双主） |
| B：同城半同步 + 跨岸异步（跨区人工校验机制） | 3.0 ms | 1.50x | 333.3 | 21,333 | 广域网闪断零切主、零脑裂；同城 RPO=0 |
| C：跨岸 `AFTER_SYNC` 半同步（70 ms RTT，无限超时） | 71.5 ms | 35.75x | 14.0 | 895 | 零分叉（须禁止超时退化回异步） |
| D：3 地域 Raft 多数派（美东 + 美中 35 ms + 美西 70 ms） | 36.5 ms | 18.25x | 27.4 | 1,753 | 数学保证零分叉、孤立旧主自动 Fencing |

物理光速施加的约束清晰无比：跨岸强半同步（架构 C）将单次写提交延迟放大 35.75 倍至 71.5 ms，单连接串行吞吐暴跌至 14.0 TPS，且若沿用 MySQL 默认 10 秒 `rpl_semi_sync_master_timeout`，在 43 秒断联第 10 秒就会退化回异步照样脑裂 [[9]](https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html)；3 地域 Raft（架构 D）写延迟依然高达 36.5 ms（18.25 倍放大） [[3]](https://raft.github.io/raft.pdf)。唯有架构 B（同城可用区半同步自动切主 + 跨岸异步 + 跨岸人工校验机制）仅付出 +1.0 ms 微小延迟（2.0 ms → 3.0 ms，64 并发仍达 21,333 TPS），便把广域网闪断脑裂风险彻底归零。

### 3.3 机理三：跨岸亚稳态自锁与 5 TB 恢复的物理带宽墙

决策保数据之后，全站滑入了典型的分布式系统亚稳态 [[5]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)——原始 43 秒网络故障早已消失，系统却被锁在跨岸高延迟与漫长重建循环中无法自愈。

![保护数据完整性的理性决策将集群锁入跨岸高延迟与备份重建长尾状态](assets/11-github-2018-split-brain/fig-04.svg)

首先是跨岸 RTT 诱发的连接池过载。按 `calc/11.py` 模型 3 示意算例，单次典型业务写请求执行 $`k = 6`$ 次串行 SQL 往返，美东本地仅耗 $`6.0\text{ ms}`$，切至美西主库后数据库网络阶段暴涨 70.0 倍至 $`420.0\text{ ms}`$。根据利特尔法则 $`L = \lambda \cdot W`$，在到达率 $`\lambda`$ 不变时，在途连接槽位 $`L`$ 暴增数十倍，迅速打满连接池并触发 HTTP 5xx 超时与客户端重试雪崩 [[12]](https://sre.google/sre-book/handling-overload/) [[14]](https://sre.google/sre-book/addressing-cascading-failures/) [[15]](https://datatracker.ietf.org/doc/html/rfc9110)，这正是 23:19 UTC 主动暂停 Webhook 与 Pages 卸压的深层力学动因。

其次是逃离亚稳态必须跨越的 5 TB 物理字节搬运墙。`calc/11.py` 模型 2 以逻辑库体积 $`S_{\text{raw}} = 5{,}000\text{ GB}`$（5.0 TB）、备份压缩比 $`c = 0.35`$（压缩归档 $`S_{\text{comp}} = 1{,}750\text{ GB}`$）为示意基准，拆解四条恢复路径：

$$
T_{\text{cloud}} = \frac{S_{\text{comp}}}{B_{\text{cloud}}} + \frac{S_{\text{comp}}}{R_{\text{verify}}} + \frac{S_{\text{raw}}}{R_{\text{decomp}}} + T_{\text{prepare}} + \frac{T_{\text{lag, binlog}}}{\alpha_{\text{mts}}}
$$

- **路径 A（公有云对象存储分阶段恢复，对应 00:41 UTC 初始路径）**：受共享云出口带宽 $`B_{\text{cloud}} = 150\text{ MB/s}`$（下载 3.24 h）、校验 $`500\text{ MB/s}`$（0.97 h）、解压落盘 $`300\text{ MB/s}`$（4.63 h）、InnoDB prepare（0.75 h）及 6.0 小时增量 binlog 经 4 倍并行多线程复制追平（1.50 h）叠加，单 5 TB 集群合计 11.09 h；同等口径下 2.5 TB 中等集群合计 5.92 h，与官方观测的 `00:41 → 06:51 UTC`（6.17 h 首批完成）及 `00:41 → 11:12 UTC`（10.52 h 全部主库回切）量级严密吻合 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **路径 B（美西在线节点专线流式直传，对应 06:51 UTC 策略突围）**：经东西岸 10G/40G 专线以压缩流 $`600\text{ MB/s}`$（等效原始 $`1{,}714.3\text{ MB/s}`$）直写目标盘，受限于目标机 SSD 顺序写 $`800\text{ MB/s}`$，流式装载压至 1.74 h，叠加轻量 prepare（0.40 h）与热快照 2.0 小时增量追平（0.50 h），合计仅 2.64 h，较云备份提速 4.21 倍，精准解释了 06:51 UTC 切换直传后团队迅速给出约 2 小时恢复预期的物理依据 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **路径 C（美东本地快速克隆 / 延迟 CoW 副本参照）**：美东机房 10G/25G LAN 流式克隆（$`1{,}000\text{ MB/s}`$）需 1.99 h（提速 5.58 倍）；若美东原本驻留一台带 ZFS/LVM 写时复制（CoW）快照的隔离延迟副本，瞬间拉起并回放增量仅需 0.50 h（提速 22.19 倍）。
- **路径 D（11:12 UTC 切回后的两段真实长尾拆解，合计 11.85 h）**：一手复盘揭示的 `11:12 → 23:03 UTC`（11 小时 51 分钟）并非从头重装副本，而是由两段接力构成：（1）`11:12 → 16:24 UTC`（5.20 h）为数十台已有只读副本追平数小时复制滞后——前 2.05 h 受欧美工作日高峰写入冲击在 13:15 UTC 出现延迟反升，启用美东公有云临时只读副本卸压后用 3.15 h 追平并切回原拓扑；（2）经 0.35 h（21 min）切稳后，`16:45 → 23:03 UTC`（6.30 h）消化逾 500 万条 Webhook 事件（初期约 20 万条即 4.0% 超内部 TTL 丢弃，热修调大 TTL 后余量均速 `211.6 条/s` 排空）与 8 万次 Pages 构建（均速 `12,698.4 次/h`） [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

| 恢复路径 / 阶段（5 TB 示意算例 + 一手长尾锚点） | 核心物理瓶颈 | 传输与解压耗时 | Prepare + 追平 / 泄洪 | 总耗时 | 相对云备份提速 / 说明 |
| --- | --- | --- | --- | --- | --- |
| 路径 A：公有云对象存储分阶段恢复（5 TB） | 云出口 150 MB/s + 串行校验解压 | 8.84 h | 2.25 h | 11.09 h（2.5 TB 为 5.92 h） | 1.00x（基线） |
| 路径 B：美西在线副本专线流式直传（5 TB） | 目标端 SSD 顺序写 800 MB/s | 1.74 h | 0.90 h | 2.64 h | 4.21x |
| 路径 C1：美东机房局域网流式克隆（5 TB） | 本地盘 + LAN 1,000 MB/s | 1.39 h | 0.60 h | 1.99 h | 5.58x |
| 路径 C2：美东本地延迟 CoW 副本快照 | 纯增量 binlog 回放 | ~0 h | 0.50 h | 0.50 h | 22.19x |
| 路径 D1：已有只读副本高峰追平（`11:12→16:24`） | 欧美高峰写入与读负载争用（13:15 靠公有云卸压） | — | `2.05 h + 3.15 h` | 5.20 h | 一手实测（5 h 12 min） |
| 路径 D2：积压队列泄洪（`16:45→23:03`） | >500 万 Webhook（4% 超 TTL 热修）+ 8 万 Pages | — | `211.6 条/s` & `12,698 次/h` | 6.30 h | 一手实测（6 h 18 min，含 21m 切稳共 11.85 h） |

---

## 第 4 章 · 反事实推演

回到事故演化链上的四个关键时间锚点，逐一检验「如果当时改做另一条工程决策，级联会在哪一层被截断、常态代价几何、又会引入何种新失效模式」。

![跨海岸切主防线越靠近数据复制与选主边界，截断 43 秒闪断级联的代价越可控](assets/11-github-2018-split-brain/fig-05.svg)

### 4.1 锚点一（T-30d 架构评审）：禁止跨海岸自动切主，叠加同城半同步与 60 秒冷静期

- **截断层级与结果**：级联在 22:52 UTC 的控制面选主层彻底截断。43 秒断联期间，即便美西与公有云 Orchestrator 形成 Raft 多数派，受限于禁止跨岸自动切主（及 `43 s < 88 s` 冷静期）也不会执行提主；美东业务仅出现 43 秒写抖动，第 44 秒网络恢复即无损自愈，24 小时 11 分钟事故不会发生 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。这也是 GitHub 事后整改最优先落地的核心策略 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。
- **常态工程代价**：单纯禁止跨区自动切主的写入延迟增量为 0 ms；叠加同城半同步复制，常态写提交延迟仅由 2.0 ms 微增至 3.0 ms（64 并发吞吐维持 21,333 TPS），并附带同城机房故障 RPO = 0 的零丢数红利 [[9]](https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html)。
- **新引入的失效模式**：若未来美东主中心遭遇真正的毁灭性断电或灾害，跨岸切主 RTO 将从秒级自动切换延长为人工研判确认所需的 5–15 分钟；且若同城半同步保留默认超时退化，长尾磁盘卡顿仍可能开启极窄 RPO 裂缝。但用极低概率整站毁灭多付 10 分钟 RTO 换取根除高频广域网闪断 24 小时脑裂，工程收益压倒性占优。

### 4.2 锚点二（T-30d 存储基础设施）：升级跨地域强一致共识（3 地域 Raft / 跨岸强半同步）

- **截断层级与结果**：在最底层的共识日志层数学级截断。43 秒断联瞬间，孤立的美东旧主因无法集齐跨区落盘 ACK 自动拒写，杜绝一切孤儿事务；第 44 秒链路恢复后旧主按低 Term 自动退位并增量追平，免去一切备份重装 [[3]](https://raft.github.io/raft.pdf) [[10]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。
- **常态工程代价**：物理光速将常态写延迟推升至 36.5 ms（3 地域 Raft，18.25 倍）或 71.5 ms（美东-美西强半同步，35.75 倍），单连接串行吞吐由 500.0 TPS 暴跌至 14.0–27.4 TPS，迫使高串行往返 Web 应用大规模重写事务边界。
- **新引入的失效模式**：广域网线路抖动与运营商尾延迟尖刺不再只滞后异地冷备，而是直接穿透共识协议放大为主库提交延迟，极易诱发全站连接池耗尽雪崩 [[14]](https://sre.google/sre-book/addressing-cascading-failures/) [[11]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。因此跨区强共识仅适合全局身份、配置元数据或金融交易核心，不应盲目套用于 TB 级高并发主业务 MySQL 分片。

### 4.3 锚点三（T+0 触发瞬间）：光层维护前优雅排空与控制面带 TTL 预锁

- **截断层级与结果**：在物理变更与控制面边界提前拆除引信。更换核心枢纽 100G 光设备前先经冗余路由完成 BGP/SRv6 流量无损排空，并将 Orchestrator 跨地域自动切主置于维护静默态，即便突发 43 秒意外失联也仅告警不切主，第 44 秒平稳恢复 [[13]](https://sre.google/sre-book/release-engineering/)。
- **常态工程代价**：需建立光传输硬件与数据库高可用控制面的跨团队拓扑依赖映射，将「锁定跨区切主」嵌入骨干网变更工单硬校验机制。
- **新引入的失效模式**：存在「静默期真实硬件双故障并发」与「维护后忘记解锁导致长期无自动容灾裸奔」风险，因此维护锁必须绑定不可豁免的短 TTL 自动过期（如 15 分钟自动解冻）并仅作辅助保护机制，不可替代架构边界改造。

### 4.4 锚点四（T+15 min 至 T+2 h 止血重建期）：预设美西流式直传与带外独立状态平面

- **截断层级与结果**：虽不拦截脑裂，却能将恢复长尾腰斩并消灭 9 小时沟通盲区。若 00:41 UTC 直接启用常态演练好的美西专线流式直传（2.64 h vs 云备份 11.09 h），5 TB 巨型主库有望提前约 7 小时在 03:30–04:30 UTC 切回美东；若美东预置本地 CoW 延迟副本（0.50 h），主库归位更可压进 2 小时内。物理独立的状态页底座则在 23:19 UTC 暂停 Pages 后仍秒级可用，消除外部缺少监控信号与猜测性重试 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[8]](https://sre.google/sre-book/managing-incidents/)。
- **常态工程代价**：持续维护与季度演练跨岸专线快照直传工具链、专用隔离备份源副本及物理带外状态发布基础设施。
- **新引入的失效模式**：若直接从承接线上读流量的美西只读副本拉取多 TB 快照且不设磁盘与带宽限流（如 `xtrabackup --throttle` 与 QoS 隔离），快照流会打垮美西仅剩的线上读池并反向拖死美西主库 [[12]](https://sre.google/sre-book/handling-overload/)。

---

## 第 5 章 · 回归 SRE 正传的工程落点

GitHub 2018 事故几乎无死角地击穿了光网络、控制面自动化、数据库复制共识、多 TB 灾备恢复与元监控沟通五大工程防线。下面这张决策树凝练了跨地域有状态集群的硬边界判定路径，随后将八个维度的具体设计规格与排障 Runbook 精确索引回 12 本 SRE 正传对应章节。

![跨地域数据库高可用必须在自动切主范围、复制一致性与独立重建通道间划清硬边界](assets/11-github-2018-split-brain/fig-06.svg)

### 5.1 八维工程病灶与 SRE 正传精准映射

- **MySQL 异步/半同步复制、Orchestrator 边界与 GTID 分叉处置**：本案核心病灶是跨岸异步复制与自动切主碰撞导致 GTID 集合互不包含 [[1]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) [[2]](https://github.com/openark/orchestrator) [[9]](https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html) [[4]](https://dev.mysql.com/doc/refman/8.4/en/replication-gtids-concepts.html)。关于同城 `AFTER_SYNC` 防退化配置、Orchestrator 跨区禁切规则与 Errant Transaction 无损处置，详见 [《SRE-Data》第 10 篇：MySQL/PG 复制与高可用](https://zyaochen.github.io/sre-data/10-mysql-pg-replication-ha/)（`DATA-10`）。
- **分布式租约失效与旧主强制隔离（Fencing）**：异步网络中控制面选主不等于旧主停写，必须依赖存储或代理层 Epoch 校验与带外隔离阻断孤儿事务 [[10]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。具体实现详见 [《SRE-Data》第 07 篇：时钟、租约与 Fencing 隔离](https://zyaochen.github.io/sre-data/07-clock-lease-fencing/)（`DATA-07`）。
- **Raft 多数派排布与跨区共识延迟权衡**：关于奇数仲裁票与数据主中心亲和排布法则、以及 3 地域 Raft 延迟代价建模 [[3]](https://raft.github.io/raft.pdf)，详见 [《SRE-Data》第 06 篇：Raft/Paxos 与法定人数拓扑](https://zyaochen.github.io/sre-data/06-raft-paxos-quorum/)（`DATA-06`）。
- **双主分叉数据对账与多 TB 灾备快速重建**：面对 461.5 倍抛弃代价不对称的冲突事务核对合并、本地 CoW 延迟副本与跨岸专线流式直传建设，详见 [《SRE-Data》第 13 篇：多地域数据对账与容灾重建](https://zyaochen.github.io/sre-data/13-multi-region-data-reconcile/)（`DATA-13`）。
- **DCI 骨干光层冗余与硬件维护优雅排空**：避免更换单台 100G 光设备割断整座主数据中心出口的 DCI 多平面冗余与 BGP/SRv6 流量无损排空方法，详见 [《SRE-Network》第 10 篇：DCI 骨干网与 SRv6 流量工程](https://zyaochen.github.io/sre-network/10-dci-backbone-srv6/)（`NET-10`）。
- **控制面自动化爆炸半径收口与静态稳定性**：为自动切主控制器配置跨集群并发熔断配额、作用域围栏与静态稳定性保护机制 [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)，详见 [《SRE-Control》第 12 篇：调谐自动化与爆炸半径收口](https://zyaochen.github.io/sre-control/12-reconcile-automation-blast-radius/)（`CTL-12`）。
- **跨岸亚稳态降级、过载卸载与多副本追平泄洪**：跨岸 70 ms RTT 下主动卸除 Webhook/Pages 流量、抑制连接池过载、数十台只读副本高峰追平卸压及逾 500 万积压队列限流泄洪（含 TTL 保护） [[12]](https://sre.google/sre-book/handling-overload/) [[14]](https://sre.google/sre-book/addressing-cascading-failures/) [[5]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)，详见 [《SRE-RunBook》第 14 篇：数据面高可用与跨区降级](https://zyaochen.github.io/sre-runbook/14-data-plane-ha/)（`SRE-14`）。
- **元监控与事故沟通平面的物理带外解耦**：杜绝官方状态博客与 GitHub Pages 共享命运的独立带外监控及状态通报底座 [[8]](https://sre.google/sre-book/managing-incidents/)，详见 [《SRE-Observability》第 05 篇：元监控平面与独立观测底座](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/)（`OBS-05`）。

### 5.2 可直接嵌入架构评审校验机制的五条硬红线

- **红线一：自动切主边界必须与强一致复制边界严格重合**：严禁在跨地域异步复制数据面上授权跨区自动切主；自动故障转移仅限同城半同步或跨区 Raft 强一致域，跨岸切换一律锁死为人工确认机制（查 `DATA-10`、`CTL-12`）。
- **红线二：探活确认窗必须覆过物理层瞬断尾端并内置集群级熔断器**：允许自动切主的同城域须覆盖常规光倒换与 GC 停顿，并对单时间窗内并发切主集群数设硬上限（如 5 分钟内超过 1 个核心分片失联即自动熔断转人工），阻断单一网络枢纽分区将全站分片一锅端（查 `CTL-12`、`NET-10`）。
- **红线三：切主必带旧主 Fencing，分叉必先核算不对称损失**：建立独立于旧主自愿配合的代理/存储层强制只读与 Epoch 隔离；确认 GTID 双主分叉后严禁盲目回切，须先量化两侧写入量级并恪守数据完整性优先原则（查 `DATA-07`、`DATA-13`）。
- **红线四：多 TB 有状态集群必须演练非对象存储快重建通道**：每 4 小时公有云备份仅作整站毁灭的最后底线，生产必须按季演练同城延迟 CoW 副本快照与跨岸隔离从库专线流式直传，并预设只读副本高峰追平卸压与积压队列 TTL 保护参数（查 `DATA-13`、`SRE-14`）。
- **红线五：外部状态通报与内部指挥工具必须彻底物理带外化**：状态页、官方博客与告警分发器不得共享主业务数据库、主构建流水线或主发布校验，确保最严酷止血期依然秒级畅通（查 `OBS-05`）。

---

## 参考文献

[1] GitHub Engineering, October 21: Post-incident analysis (2018-10-30) [https://github.blog/news-insights/company-news/oct21-post-incident-analysis/](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)

[2] Shlomi Noach / openark, orchestrator: MySQL replication topology management and HA [https://github.com/openark/orchestrator](https://github.com/openark/orchestrator)

[3] Diego Ongaro & John Ousterhout, In Search of an Understandable Consensus Algorithm (USENIX ATC 2014) [https://raft.github.io/raft.pdf](https://raft.github.io/raft.pdf)

[4] Oracle Corporation, MySQL 8.4 Reference Manual: Replication with GTIDs [https://dev.mysql.com/doc/refman/8.4/en/replication-gtids-concepts.html](https://dev.mysql.com/doc/refman/8.4/en/replication-gtids-concepts.html)

[5] Nathan Bronson et al., Metastable Failures in Distributed Systems (HotOS 2021) [https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)

[6] Becky Weiss & Mike Furr, Amazon Builders' Library: Static stability using Availability Zones [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[7] Marc Brooker, Amazon Builders' Library: Timeouts, retries, and backoff with jitter [https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)

[8] Betsy Beyer et al., Google SRE Book: Managing Incidents [https://sre.google/sre-book/managing-incidents/](https://sre.google/sre-book/managing-incidents/)

[9] Oracle Corporation, MySQL 8.4 Reference Manual: Semisynchronous Replication [https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html](https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html)

[10] Martin Kleppmann, How to do distributed locking (2016-02-08) [https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)

[11] Joe Magerramov, Amazon Builders' Library: Minimizing correlated failures in distributed systems [https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)

[12] Betsy Beyer et al., Google SRE Book: Handling Overload [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[13] Betsy Beyer et al., Google SRE Book: Release Engineering [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

[14] Betsy Beyer et al., Google SRE Book: Addressing Cascading Failures [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[15] Roy T. Fielding, Mark Nottingham, & Julian Reschke, IETF RFC 9110: HTTP Semantics [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

---

上一篇：[PM-10](./10-gcp-2025-service-control.md) · 下一篇：[PM-12](./12-gitlab-2017-db-backup-fail.md) · [目录](./README.md)
