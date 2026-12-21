# PM-07｜云基础设施与区域雪崩｜AWS Kinesis 2020 扩容崩塌：全连接线程撞墙与跨服务连带受波及

> 2020 年 11 月 25 日，AWS us-east-1 区域对 Amazon Kinesis 前端机队做了一次例行小幅扩容，反而引爆了持续 17 小时 8 分钟的区域级连锁中断。拖垮 CloudWatch、Cognito、Lambda、EventBridge、AutoScaling、ECS/EKS 与主状态页发布通路的根因，在于前端数千台节点之间的全互联操作系统线程模型——仅多加一小批机器，全池节点就同步超出操作系统最大线程上限，`shard-map` 路由缓存构建集体失效，迫使全区经历十余小时的受控冷重启。

## 核心结论

这起事故是超大规模云基础设施中最典型的「非单调扩容崩塌」样本。横跨系统内核、流式数据面、运行期缓冲、观测平面与平台编排五层看，五条判断值得固化为架构评审红线：

- **直接触发源是一次常规小幅扩容，真正致命的是前端单一大池的全互联线程耦合**：Kinesis 后端流处理集群早已按细胞（cell-cluster）实现故障隔离，但负责鉴权、限流与分片路由的前端机队仍是单一大池，每台前端会为池内其余每台前端创建操作系统线程以交换 `shard-map` 消息 [[1]](https://aws.amazon.com/message/11201/)。单机线程随节点数呈 $`O(N)`$ 增长、全池呈 $`O(N^2)`$ 膨胀，逼近 Linux 内核线程上限（`pid_max`、`threads-max` 或 `RLIMIT_NPROC`）后，小幅加机即可令全池同步撞上 `EAGAIN` 悬崖 [[2]](https://man7.org/linux/man-pages/man3/pthread_create.3.html)。
- **最长 1 小时的对端发现延迟制造了静默引信与全域共振**：10:44–11:47 UTC（02:44–03:47 PST）完成扩容后，存量节点需最长 1 小时陆续发现新成员并建线程，13:15 UTC（05:15 PST）才爆发首批告警 [[1]](https://aws.amazon.com/message/11201/)。引爆时受损的不仅是新机器，而是全池数千台节点同时落入 `shard-map` 残缺态。
- **摘容无法自愈，冷启动资源争用与健康检查将恢复拉长至 12 小时 16 分钟**：撤回新增节点无法修复进程内已经构建失败的残缺 `shard-map`，必须全池重启；而冷启动拉取缓存与在线业务争抢同一宿主机资源，上线过快会触发健康检查把慢节点踢出机队，团队被迫将数千台节点的重启节奏限速在每小时数百台（18:07 UTC 至次日 06:23 UTC，共 736 min） [[1]](https://aws.amazon.com/message/11201/) [[3]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)。
- **「尽力而为」的旁路本地缓冲在长时黑洞下反噬核心主链路**：Cognito 仅把 Kinesis 用于异步收集 API 访问模式，但长时故障触发本地缓冲代码潜伏缺陷，阻塞 WebServer 致登录与临时凭证失败；Lambda 指标代理在宿主机堆积待发往 CloudWatch 的指标，于 14:15 UTC 引发宿主机内存争用并推高函数调用错误率 [[1]](https://aws.amazon.com/message/11201/) [[4]](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)。
- **监控平面失明与状态页自依赖形成双重运维摩擦**：CloudWatch 依赖 Kinesis 处理指标与日志，13:15 UTC 起告警大面积跌入 `INSUFFICIENT_DATA`，响应式 AutoScaling 延迟 12 h 32 min [[1]](https://aws.amazon.com/message/11201/) [[5]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Alarms.html)；AWS 主状态页（SHD）发布工具依赖 Cognito 鉴权，被迫转用较生疏的手动备用工具，重演了 2017 年 S3 事故的公告通路同域耦合 [[1]](https://aws.amazon.com/message/11201/) [[6]](https://aws.amazon.com/message/41926/)。

| 档案维度 | 核心事实与一手口径 |
|---|---|
| 发生日期与 UTC 窗口 | 2020-11-25 10:44–11:47 UTC（02:44–03:47 PST）扩容；13:15 UTC（05:15 PST）首波告警；2020-11-26 06:23 UTC（22:23 PST）Kinesis 复原（17 h 8 min / 1,028 min）；06:31 UTC CloudWatch 告警复原（17 h 16 min） [[1]](https://aws.amazon.com/message/11201/) |
| 影响范围 | AWS us-east-1 Amazon Kinesis Data Streams，并连带受波及 CloudWatch、Cognito、Lambda、EventBridge / CloudWatch Events、AutoScaling、ECS、EKS 与 AWS Service Health Dashboard 主发布工具 [[1]](https://aws.amazon.com/message/11201/) |
| 跨越基础设施层 | System（Linux OS 线程上限 `EAGAIN`） → Data（Kinesis 前端 `shard-map`） → Runtime（Cognito 缓冲阻塞 / Lambda 指标代理内存争用） → Observability（CloudWatch `INSUFFICIENT_DATA`） → Platform（EventBridge / ECS / EKS / AutoScaling 与 SHD） |
| 直接触发源 | 面向 Kinesis 前端机队的例行小幅容量扩充（10:44–11:47 UTC） [[1]](https://aws.amazon.com/message/11201/) |
| 核心放大器 | 前端全互联 OS 线程呈单机 $`O(N)`$ / 全池 $`O(N^2)`$ 膨胀，叠加最长 1 h 对端发现延迟，致全池越界失路由 [[1]](https://aws.amazon.com/message/11201/) [[2]](https://man7.org/linux/man-pages/man3/pthread_create.3.html) |
| 恢复瓶颈 | 全链路杂错与初期内存假说拖慢定因（4 h 24 min）；摘容不自愈须全量重启；冷启动缓存与业务争抢资源受健康检查制约，被迫按数百台/小时耗时 12 h 16 min [[1]](https://aws.amazon.com/message/11201/) |
| 一手复盘与权威来源 | AWS 官方复盘 `aws.amazon.com/message/11201/` [[1]](https://aws.amazon.com/message/11201/)；S3 历史先例 41926 [[6]](https://aws.amazon.com/message/41926/)；Linux 内核与 man-pages 文档 [[7]](https://docs.kernel.org/admin-guide/sysctl/kernel.html) [[2]](https://man7.org/linux/man-pages/man3/pthread_create.3.html)；AWS 细胞化与 Builders' Library [[8]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html) [[9]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

绝大多数线上故障源于把缺陷代码推入生产，而 2020-11-25 这起事故恰恰相反：新上线的前端机器运行着经过验证的成熟镜像，扩容动作本身也再普通不过。要理解一次小幅加机为何能瘫痪一座超级区域的半壁江山，必须先拆开 Kinesis 前后端不对称的拓扑结构与压在其上的隐性依赖网。

### 1.1 前后端不对称演进：已细胞化的后端与单一大池前端

Amazon Kinesis Data Streams 通过按分区键切分的分片（Shard）提供海量实时数据流的低延迟写入（`PutRecord` / `PutRecords`）与拉取（`GetRecords`） [[10]](https://docs.aws.amazon.com/streams/latest/dev/key-concepts.html)。据 AWS 官方复盘披露，区域内的 Kinesis 数据面分为职责明确的两层 [[1]](https://aws.amazon.com/message/11201/)：

- **后端细胞集群（Back-end Cell-Clusters）**：承担流数据持久存储、分发与读写扩展的主力工作负载。每个后端集群管理一批分片，既是一致的水平扩展单元，也是彼此隔离的故障域 [[1]](https://aws.amazon.com/message/11201/)。
- **前端路由机队（Front-end Fleet）**：由数千台无状态接入服务器组成，负责请求鉴权、限流，并将每次调用路由到目标分片所在的后端细胞集群 [[1]](https://aws.amazon.com/message/11201/)。

为在毫秒内定位分片归属，每台前端服务器在本地维护一份称为 `shard-map` 的内存缓存，保存后端集群成员详情与分片所有权 [[1]](https://aws.amazon.com/message/11201/)。这份缓存由三条路径共同拼装：调用内部成员关系微服务、从 Amazon DynamoDB 拉取配置元数据、以及持续处理来自池内其他前端服务器发来的对端消息 [[1]](https://aws.amazon.com/message/11201/)。

隐患正藏在第三条路径与前后端不对称演进的交汇处。后端早就完成了细胞化隔离，但前端机队的细胞化改造因工程庞大尚未完工，整个 us-east-1 的数千台前端节点依旧共处一个无边界大池 [[1]](https://aws.amazon.com/message/11201/)。更关键的是，前端之间没有采用固定连接池或 $`O(\log N)`$ 感染式成员协议（如经典的 SWIM Gossip 协议 [[11]](https://www.cs.cornell.edu/projects/Quicksilver/public_pdfs/SWIM.pdf)），而是让每台前端服务器为池内其余每一台前端服务器创建独立的操作系统线程 [[1]](https://aws.amazon.com/message/11201/)。

![后端已细胞化而前端仍全互联，隐性线程耦合把区域核心服务绑进同一故障域](assets/07-aws-kinesis-2020-threads/fig-01.svg)

如上图所示，这只横在所有上游服务与健康后端细胞之间的单一大池前端，悄然在底层埋下了三道互为放大的潜伏脆弱点。

### 1.2 潜伏脆弱点一：全互联 $`O(N)`$ 线程与 Linux 内核四道硬上限

当机队只有几百台时，每台节点为每个对端建 OS 线程直观省事；但单机线程数 $`T_{\text{host}}(N) = T_{\text{base}} + k(N-1)`$ 随节点数线性爬升、全池总线程按 $`\Theta(N^2)`$ 膨胀，早晚会与操作系统硬上限正面相撞。在 Linux 下，POSIX 线程底层经 `clone(2)` 创建轻量级进程（LWP），每个线程均占用内核 `task_struct`、内核栈与全局 PID/TID 槽位 [[12]](https://man7.org/linux/man-pages/man2/clone.2.html)。根据 `pthread_create(3)` 与内核文档，触发以下四道限制中任何一道都会立即返回 `EAGAIN` [[7]](https://docs.kernel.org/admin-guide/sysctl/kernel.html) [[13]](https://docs.kernel.org/admin-guide/cgroup-v2.html) [[2]](https://man7.org/linux/man-pages/man3/pthread_create.3.html) [[14]](https://man7.org/linux/man-pages/man2/getrlimit.2.html) [[15]](https://man7.org/linux/man-pages/man5/proc.5.html)：

| Linux 硬上限 | 作用域 | 默认口径与内核依据 | 越界后果 |
|---|---|---|---|
| `RLIMIT_NPROC`（`ulimit -u`） | 同真实 UID 下全部进程与线程 | 由 `setrlimit(2)` 设定，常见配置落在 4,096–65,536 [[14]](https://man7.org/linux/man-pages/man2/getrlimit.2.html) | 同 UID 新建线程立即返回 `EAGAIN` |
| `/proc/sys/kernel/pid_max` | 全局 PID 分配回绕上限 | 经典 64 位默认 32,768，最大 $`2^{22} = 4,194,304`$ [[7]](https://docs.kernel.org/admin-guide/sysctl/kernel.html) [[15]](https://man7.org/linux/man-pages/man5/proc.5.html) | PID 槽位耗尽，全机拒绝创建进程/线程 |
| `/proc/sys/kernel/threads-max` | 全局内核可建线程总数 | 初始化按线程结构占可用 RAM $`1/8`$ 自动估算，上限 `0x3fffffff` [[7]](https://docs.kernel.org/admin-guide/sysctl/kernel.html) | 全局 `fork()` / `clone()` 返回 `EAGAIN` |
| cgroup v2 `pids.max` | 单个容器或服务控制组 | 静态约束控制组内并发任务数 [[13]](https://docs.kernel.org/admin-guide/cgroup-v2.html) | 仅组内线程创建返回 `EAGAIN` |

此类硬天花板的凶险在于零渐进预警：水位升到 85%、95% 甚至 98% 时，CPU 与延迟可能一切平静；若缺乏细粒度线程消耗告警 [[1]](https://aws.amazon.com/message/11201/)，运维对仅剩几百个线程的悬崖浑然不觉。叠加存量节点最长 1 小时的成员发现滞后，变更验收期一片绿灯，真正的引爆点埋伏在扩容完成之后。

### 1.3 潜伏脆弱点二：「尽力而为」旁路本地缓冲在长时故障下的同步反噬

在 us-east-1 中，Kinesis 还是多项核心 AWS 服务的内部数据总线 [[1]](https://aws.amazon.com/message/11201/)。两条原本按弱依赖设计的异步旁路，在长达数小时的黑洞中暴露出致命的缓冲反转：

- **Amazon Cognito 审计缓冲阻塞缺陷**：Cognito 提供 User Pools 认证与 Identity Pools 临时 AWS 凭证签发 [[16]](https://docs.aws.amazon.com/cognito/latest/developerguide/what-is-amazon-cognito.html)，使用 Kinesis 以「尽力而为（best effort）」方式收集 API 访问模式，并通过本地缓冲吸收短暂抖动 [[1]](https://aws.amazon.com/message/11201/)。但持续故障触发了缓冲代码里的潜伏缺陷，使 Cognito WebServer 线程反向阻塞在积压缓冲区上，非核心审计旁路直接拖垮核心登录与凭证接口 [[1]](https://aws.amazon.com/message/11201/)。
- **AWS Lambda 指标代理宿主机内存争用**：Lambda 每次函数调用都会自动向 CloudWatch 上报调用指标 [[17]](https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics.html)，本地指标代理在 CloudWatch 不可达时会暂存数据 [[1]](https://aws.amazon.com/message/11201/)。当中断持续一小时，积压指标在物理宿主机上引发严重内存争用，反向导致无辜的函数调用报错 [[1]](https://aws.amazon.com/message/11201/)。

这正印证了静态稳定性与负载削峰原则：凡缺少严格内存封顶与满载早丢弃（drop-on-full）策略的本地缓冲，都只是把同步失败推迟几十分钟后以更剧烈的资源耗尽形式引爆 [[18]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones) [[4]](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)。

### 1.4 潜伏脆弱点三：监控平面、事件编排与状态页共享底层故障域

除运行期缓冲陷阱外，区域观测、编排与公告链路同样直接或间接挂在 Kinesis 之下 [[1]](https://aws.amazon.com/message/11201/)：

1. **CloudWatch 指标中断与弹性停摆**：CloudWatch 通过 Kinesis 处理 `PutMetricData` 与 `PutLogEvents`，事发前尚未建立本地热指标持久化存储 [[1]](https://aws.amazon.com/message/11201/)。写入受阻后，告警按默认缺失策略转入 `INSUFFICIENT_DATA` [[5]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Alarms.html)，响应式 EC2 AutoScaling 随之失去伸缩依据。
2. **EventBridge 串联容器生命周期**：Amazon EventBridge（原 CloudWatch Events）驱动 ECS 与 EKS 的集群创建、扩缩及任务下线等内部工作流 [[1]](https://aws.amazon.com/message/11201/) [[19]](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-what-is.html)，底层流中断让上层容器编排集体滞塞。
3. **状态页主发布工具经 Cognito 形成二跳自锁**：2017 年 S3 事故中，AWS Service Health Dashboard 因图标存放在受损区域 S3 而受阻 [[6]](https://aws.amazon.com/message/41926/)；三年后的本次事故里，支持团队更新状态页的主工具仍依赖 Cognito 鉴权，故障顺着 `Kinesis → Cognito → SHD 主工具` 二跳链条再次阻滞了客户公告 [[1]](https://aws.amazon.com/message/11201/)。

---

## 第 2 章 · 逐分钟全栈时间线

本章严格依据 AWS 官方复盘还原全栈事件链 [[1]](https://aws.amazon.com/message/11201/)。所有精确分钟时刻均由官方复盘的 PST（UTC-8）严格加 8 小时换算为 UTC 并附原 PST 锚点；官方未披露精确分钟的内部排障环节一律标注相对窗口，不杜撰时间戳。

![10:44 常规扩容触发 17 小时 8 分钟跨服务连带受波及，冷重启吞掉超七成恢复窗口](assets/07-aws-kinesis-2020-threads/fig-02.svg)

### 2.1 第一阶段：例行小幅扩容与 1 小时潜伏期（2020-11-25 10:44–13:15 UTC）

- **10:44 UTC（02:44 PST，一手官方记录）**：启动面向 us-east-1 Kinesis 前端机队的例行小幅扩容 [[1]](https://aws.amazon.com/message/11201/)。
- **11:47 UTC（03:47 PST，一手官方记录）**：历时 63 min，新增前端节点扩容完毕，表面无任何告警 [[1]](https://aws.amazon.com/message/11201/)。
- **11:47–13:15 UTC（相对窗口：88 min 成员发现与越界期）**：存量前端服务器在最长 1 小时的窗口内逐步感知新对端并补建 OS 通信线程 [[1]](https://aws.amazon.com/message/11201/)。全池单机线程跨过操作系统硬上限后，`shard-map` 缓存构造相继中断，节点陆续只剩残缺无效的路由表。

### 2.2 第二阶段：全池报错、多服务级联与状态页受阻（13:15–15:51 UTC）

- **13:15 UTC（05:15 PST，一手官方记录）**：Kinesis `PutRecord` / `GetRecords` 首批错误告警拉响；同一时刻 CloudWatch `PutMetricData` / `PutLogEvents` 报错飙升且告警转入 `INSUFFICIENT_DATA`，响应式 AutoScaling 开始滞后；CloudWatch Events / EventBridge 同步报错并阻塞 ECS 与 EKS 内部编排工作流 [[1]](https://aws.amazon.com/message/11201/)。
- **13:15 UTC 后初期排障（相对窗口，一手事实）**：工程师翻查日志发现新旧节点几乎所有内部调用都在报五花八门的错误，极难将副作用与真因剥离；作为预防措施，团队启动摘除新增容量流程 [[1]](https://aws.amazon.com/message/11201/)。Cognito 团队初期靠给自身扩容来扩大本地缓冲容量，短时缓和了错误率 [[1]](https://aws.amazon.com/message/11201/)。
- **14:15 UTC（06:15 PST，一手官方记录）**：Lambda 宿主机指标代理因持续缓冲发不出去的 CloudWatch 指标引发宿主机内存争用，Lambda 函数调用错误率上升 [[1]](https://aws.amazon.com/message/11201/)。
- **15:01 UTC（07:01 PST，一手官方记录）**：Cognito 扩容缓冲的权宜之计被持久黑洞压垮，缓冲代码潜伏缺陷触发 WebServer 阻塞，User Pools 与 Identity Pools 错误率骤升 [[1]](https://aws.amazon.com/message/11201/)。依赖 Cognito 的 Service Health Dashboard 主发布工具失灵，支持团队改用更手动、平时较生疏的备用发布工具，并并行借助 Personal Health Dashboard 与全局横幅补救，早期客户沟通出现多次延迟 [[1]](https://aws.amazon.com/message/11201/)。

### 2.3 第三阶段：内存压力假说与 OS 线程上限确诊（15:51–17:39 UTC）

- **15:51 UTC（07:51 PST，一手官方记录）**：告警后 2 h 36 min（156 min），Kinesis 团队将根因收窄至数个候选（头号嫌疑为某种内存压力问题），并确认无论命中哪项都必须修改配置并重启全部前端节点 [[1]](https://aws.amazon.com/message/11201/)。鉴于重启全池极为耗时、一旦押错假说将使恢复时间直接翻倍，团队克制了立即重启的冲动，继续证伪真因；同时并行开发启动配置变更，令冷启动节点直接从权威元数据存储而非邻居前端节点引导 `shard-map` [[1]](https://aws.amazon.com/message/11201/)。
- **17:39 UTC（09:39 PST，一手官方记录）**：耗时 4 h 24 min（264 min），团队推翻内存假说，确诊全池前端因扩容越过操作系统配置的最大线程数上限，导致 `shard-map` 构造失败 [[1]](https://aws.amazon.com/message/11201/)。团队决定不在事故中贸然调大未经验证的 OS 限额；恰好早先发起的新增容量摘除作业刚执行完毕，存量节点重启后线程数即可回归安全红线以内 [[1]](https://aws.amazon.com/message/11201/)。

### 2.4 第四阶段：权威源直连引导与 12 小时 16 分钟受控冷重启（17:39 UTC – 11-26 06:31 UTC）

- **18:07 UTC（10:07 PST，一手官方记录）**：首波完成配置变更与重启的前端节点重新接流 [[1]](https://aws.amazon.com/message/11201/)。面对数千台前端机队，为避免缓存填充与在线请求争抢宿主机资源触发健康检查误摘除，团队严格按每小时数百台节奏推进重启 [[1]](https://aws.amazon.com/message/11201/)。
- **18:15 UTC（10:15 PST，一手官方记录）**：Cognito 开始部署削弱 Kinesis 依赖的变更，错误率拐头下降 [[1]](https://aws.amazon.com/message/11201/)。
- **18:36 UTC（10:36 PST，一手官方记录）**：Lambda 缓解指标代理宿主机内存争用，调用错误率复原（受损 4 h 21 min） [[1]](https://aws.amazon.com/message/11201/)。
- **~20:00 UTC 与 20:15 UTC（12:00 / 12:15 PST，一手官方记录）**：Kinesis 错误率自太平洋正午起稳步下滑；20:15 UTC Cognito 错误率显著回落 [[1]](https://aws.amazon.com/message/11201/)。
- **22:18 UTC（14:18 PST，一手官方记录）**：Cognito 全面恢复正常（距 13:15 UTC 历时 9 h 3 min） [[1]](https://aws.amazon.com/message/11201/)。
- **11-26 00:15 UTC（16:15 PST，一手官方记录）**：EventBridge 逐步消化积压，ECS 与 EKS 绝大部分集群开通、扩缩及任务下线问题解决（受阻 11 h 0 min） [[1]](https://aws.amazon.com/message/11201/)。
- **11-26 01:47 UTC（17:47 PST，一手官方记录）**：CloudWatch 显现早期复苏迹象，响应式 AutoScaling 延迟开始缓解（停滞 12 h 32 min） [[1]](https://aws.amazon.com/message/11201/)。
- **11-26 06:23 UTC 与 06:31 UTC（22:23 / 22:31 PST，一手官方记录）**：历时 12 h 16 min（736 min）受控重启，Kinesis 于 06:23 UTC 全面复原（总中断 17 h 8 min / 1,028 min）；CloudWatch 指标与告警于 06:31 UTC 全面复原（总中断 17 h 16 min），延迟数据随后数小时回补，但故障期未能持久化的部分指标形成永久缺口 [[1]](https://aws.amazon.com/message/11201/)。

| UTC 时刻（2020-11-25 / 26） | 原 PST 锚点 | 涉事层 / 服务 | 一手事实记录 |
|---|---|---|---|
| 11-25 10:44–11:47 | 02:44–03:47 | Data / Platform（Kinesis） | 例行小幅前端扩容（63 min），随后进入最长 1 h 成员发现期 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 13:15 | 05:15 | System / Data / Obs | Kinesis 告警爆发；CloudWatch 跌入 `INSUFFICIENT_DATA`；EventBridge / ECS / EKS / AutoScaling 受损 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 14:15 | 06:15 | Runtime（Lambda） | 指标代理本地缓冲致宿主机内存争用，调用错误上升 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 15:01 | 07:01 | Runtime / Platform（Cognito / SHD） | Cognito 缓冲阻塞 WebServer 致错误激增，锁死 SHD 主发布工具 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 15:51 | 07:51 | Control / Ops（Kinesis） | 收窄至内存压力等候选，确认需全池重启；并行改直连权威源引导 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 17:39 | 09:39 | System / Ops（Kinesis） | 确诊全池越过 OS 最大线程上限；新增容量恰好摘除完毕 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 18:07 | 10:07 | Platform（Kinesis） | 首波重启节点接流，按每小时数百台节奏推进受控冷启动 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 18:15–22:18 | 10:15–14:18 | Runtime（Cognito） | 18:15 部署去 Kinesis 依赖变更，20:15 大幅好转，22:18 恢复正常 [[1]](https://aws.amazon.com/message/11201/) |
| 11-25 18:36 | 10:36 | Runtime（Lambda） | 缓解内存争用，函数调用错误率复原（受损 4 h 21 min） [[1]](https://aws.amazon.com/message/11201/) |
| 11-26 00:15 | 16:15 | Platform（EB / ECS / EKS） | EventBridge 消化积压，ECS/EKS 编排问题大部解决（11 h 0 min） [[1]](https://aws.amazon.com/message/11201/) |
| 11-26 01:47 | 17:47 | Observability / Control | CloudWatch 显现复苏，响应式 AutoScaling 恢复（受阻 12 h 32 min） [[1]](https://aws.amazon.com/message/11201/) |
| 11-26 06:23 / 06:31 | 22:23 / 22:31 | Data / Observability | Kinesis 全面复原（17 h 8 min）；CloudWatch 告警全面复原（17 h 16 min） [[1]](https://aws.amazon.com/message/11201/) |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

本章依托独立复算脚本 `calc/07.py`（纯 Python 3 标准库）拆解三组决定事故体量的放大与自锁机理：为何小幅加机触发全池相变崩溃、为何摘容无法自愈且冷重启吞掉七成窗口、以及单服务故障如何经两跳依赖演变为区域级连带受波及（官方未披露的微观台数与单对端线程数均明标「示意」）。

### 3.1 机理一：全互联 $`O(N^2)`$ 线程膨胀与 Linux `EAGAIN` 临界相变

传统无状态接入层扩容时，单机压力按 $`1/N`$ 递减；但全互联线程模型把单机内核配额消耗变成了 $`N`$ 的增函数。设单台前端基础线程为 $`T_{\text{base}}`$、为每台对端分配 $`k`$ 个 OS 线程，操作系统有效硬上限为：

$$L_{\text{os}} = \min\!\Big(\text{RLIMIT\_NPROC},\; \text{pid\_max},\; \text{threads-max},\; \text{cgroup }\text{pids.max}\Big)$$

则机队规模为 $`N`$ 时的单机线程数、全池对端总线程数及不触发 `EAGAIN` 的最大临界台数 $`N_{\text{crit}}`$ 分别为：

$$T_{\text{host}}(N) = T_{\text{base}} + k(N - 1), \quad T_{\text{peer,fleet}}(N) = kN(N - 1), \quad N_{\text{crit}} = \left\lfloor \frac{L_{\text{os}} - T_{\text{base}}}{k} \right\rfloor + 1$$

首先核对 Linux 四道上限的相对位置（`calc/07.py` Model 1）。内核初始化 `threads-max` 时以线程内核栈不超过可用内存页 $`1/8`$ 为准 [[7]](https://docs.kernel.org/admin-guide/sysctl/kernel.html)：按 x86_64 典型 16 KiB 内核栈折算，16 / 32 / 64 GiB 宿主机默认 `threads-max` 分别达 131,072 / 262,144 / 524,288；而经典 64 位 Linux 默认 `/proc/sys/kernel/pid_max` 仅为 32,768 [[15]](https://man7.org/linux/man-pages/man5/proc.5.html)，常见账户 `RLIMIT_NPROC` 也常锁在 32,768 或 65,536 [[14]](https://man7.org/linux/man-pages/man2/getrlimit.2.html)。内存充裕的物理机往往最先撞上 `pid_max` 或 `RLIMIT_NPROC`，这正是早期杂错容易把排查引入「内存压力」歧途的内核根源。

依据官方复盘「数千台前端服务器」与「相对较小的容量增加」口径 [[1]](https://aws.amazon.com/message/11201/)，取示意参数 $`L_{\text{os}} = 32,768`$、$`T_{\text{base}} = 800`$、$`k = 4`$（每对端收发、控制与心跳通道），`calc/07.py` 给出精确临界点 $`N_{\text{crit}} = 7,993`$ 台及全周期增长曲线：

| 机队规模 $`N`$（示意） | 单机总线程 $`T_{\text{host}}`$ | 占 32,768 比例 | 全池对端总线程（百万） | 运行状态 |
|---|---|---|---|---|
| 1,000 台 | 4,796 | 14.64% | 4.00M | 安全，全互联开销可忽略 |
| 2,000 台 | 8,796 | 26.84% | 15.99M | 安全，台数翻倍、全池线程 4 倍 |
| 4,000 台 | 16,796 | 51.26% | 63.98M | 过半，CPU/延迟仍无异象 |
| 6,000 台 | 24,796 | 75.67% | 143.98M | 高位预警区（无告警则隐身） |
| 7,850 台（事发前示意） | 32,196 | 98.25% | 246.46M | 仅余 572 线程（143 台裕度） |
| 7,993 台（临界点 $`N_{\text{crit}}`$） | 32,768 | 100.00% | 255.52M | 悬崖边缘，多 1 台即 `EAGAIN` |
| 8,100 台（+250 台 / +3.18%） | 33,196 | 101.31% | 262.41M | 超限 +428 线程，100% 机队失路由 |

两组定量结论尤为刺眼：其一，从 1,000 台增至 8,100 台，机队规模扩大 8.1 倍，全池对端总线程却暴涨 65.67 倍（4.00M → 262.41M）；其二，仅仅 +3.18%（250 台）的常规扩容，就把故障爆炸半径从 0% 瞬间拉到 100%——因拓扑完全对称，7,850 台健康老节点在 1 小时发现窗内全部跨过 32,768 红线，内核 `pthread_create()` / `clone()` 密集抛出 `EAGAIN` [[2]](https://man7.org/linux/man-pages/man3/pthread_create.3.html)。敏感性矩阵同样显示，当 $`L_{\text{os}} = 32,768`$ 时，$`k = 2 / 4 / 6`$ 对应临界规模为 15,985 / 7,993 / 5,329 台；即便将上限翻倍至 65,536，临界点也仅推后至 32,369 / 16,185 / 10,790 台，未能改变二次膨胀的数学宿命。

### 3.2 机理二：亚稳态锁死、冷启动资源争用与「错判翻倍」惩罚

早先作为预防措施撤回新增节点后，系统依然深陷故障，这是典型的亚稳态失效——初始触发器已经移除，系统却自我维持在退化稳态中无法自愈 [[20]](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)。背后叠加了三道锁：

![全互联线程越界后陷入残缺路由与冷启动争用陷阱，单纯缩容无法自愈](assets/07-aws-kinesis-2020-threads/fig-03.svg)

1. **进程内路由缓存不可逆残缺**：线程耗尽令 `shard-map` 构造中途失败，存量进程只握有残缺无用的路由表；同时线程表满载令新旧节点各类内部调用随机报错，制造出极高噪音 [[1]](https://aws.amazon.com/message/11201/)。即便摘除新增节点让潜在对端数降回红线以下，已毁的本地缓存仍无法自愈，必须全池重启。
2. **冷启动争用与健康检查误杀完整链路**：前端节点冷启动填充 `shard-map` 所需的宿主机资源，直接与在线请求处理争夺同一批 CPU 与内存 [[1]](https://aws.amazon.com/message/11201/)。若一次性大批量上线，缓存预热拖慢请求响应，负载均衡器健康检查随即将慢节点判死并踢出机队 [[3]](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)，迫使流量涌向剩余节点、把恢复进度打回原点；同时大批冷节点并发拉取元数据也容易形成大机队压垮小控制面的风暴 [[21]](https://builder.aws.com/content/3EukISjbJAGNdrxjKaN6RG0wlHG/avoiding-overload-in-distributed-systems-by-putting-the-smaller-service-in-control)。团队因此被迫一边把引导源改为直连权威元数据存储，一边将重启速率死死压在每小时数百台 [[1]](https://aws.amazon.com/message/11201/)。
3. **12 小时重启窗口下的错判双倍惩罚**：用 `calc/07.py` Model 3 对 18:07–06:23 UTC（736 min = 12.27 h）实测重启窗反算，4,000 / 6,000 / 7,850 台机队对应的平均重启速率分别为 326.1 / 489.1 / 639.9 台/小时，与官方「数千台、每小时数百台」严丝合缝。由于单轮全池重启就占去总中断窗口的 71.6%，15:51 UTC 面对头号嫌疑「内存压力」时，倘若押错假说贸然启动重启，后续纠偏再重启一轮将使总中断从 1,028 min 飙升至 1,764 min（29 h 24 min） [[1]](https://aws.amazon.com/message/11201/)。这 108 min 的谨慎证伪实为全区止住了半天以上的二次浩劫。

### 3.3 机理三：两跳区域连带受波及、CloudWatch 失明与通报自锁

Kinesis 前端失路由后，故障沿着云厂商内部复用依赖链在四层设施间逐跳放大：

![从内核线程耗尽到状态页失声，局部缓冲缺陷把单服务故障放大为区域级雪崩](assets/07-aws-kinesis-2020-threads/fig-04.svg)

- **监控失明与指标代理反噬链（`Kinesis → CloudWatch → Lambda / AutoScaling`）**：13:15 UTC 起 CloudWatch 写流报错，默认 `TreatMissingData = missing` 将大批告警切换为 `INSUFFICIENT_DATA` [[5]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Alarms.html)，响应式 AutoScaling 停摆 12 h 32 min（752 min）；14:15 UTC 起 Lambda 宿主机指标代理因本地缓冲积压触发内存争用，导致函数调用报错 4 h 21 min（261 min） [[1]](https://aws.amazon.com/message/11201/)。
- **审计缓冲阻塞与状态页自锁链（`Kinesis → Cognito → Service Health Dashboard`）**：Cognito 靠扩容缓冲苦撑 106 min 后于 15:01 UTC 触发缓冲阻塞缺陷，重度受损 7 h 17 min 直至 22:18 UTC 复原（自 13:15 UTC 起全窗共 9 h 3 min）；依赖 Cognito 鉴权的 AWS 主状态页工具同步锁死，迫使支持团队转用生疏的手动备用工具并延误早期客户公告 [[1]](https://aws.amazon.com/message/11201/)。

`calc/07.py` Model 3 对跨服务依赖与监控失明给出两组定量锚点：
1. **两跳串联窗口可用性坍塌（示意口径）**：设 17.13 h 故障期内 Kinesis 有效可用度跌至 25.0%，即便 Cognito、CloudWatch、Lambda 与 SHD 本地自身可用度高达 99.99%，在缓冲阻塞与主链未解耦条件下，二跳串联可用度 $`A_{\text{serial}} = 0.25 \times 0.9999^2 = 25.00\%`$；而实施有界早丢弃、本地 3 h 指标库与独立状态页后，上游可用度仍稳居 99.99%。
2. **监控失明对 MTTR 的边际拖长**：完整 1,028 min 中，定因与摘容占 264 min（25.7%）、首波准备占 28 min（2.7%）、受控冷重启占 736 min（71.6%）。若仅补齐独立于 CloudWatch 的宿主元监控与线程水位告警，将定因与准备压至示意 110 min（45 min 确诊 + 65 min 摘容准备），总 MTTR 降至 846 min（缩减 17.7%，省 182 min）。这说明独立元监控能显著缩短盲排期，但要彻底砍掉七成以上的恢复长尾，必须动手术拆解巨型单一大池与慢冷启动耦合。

---

## 第 4 章 · 反事实推演

本节挑选从 T-90d 架构评审到 T+156 min 止血决策的四个关键锚点，量化推演不同工程保护机制的截断层级、收益与新增失效模式。

### 4.1 锚点一（T-90d 架构评审）：前端细胞化与外置独立 `shard-map` 缓存池

在 AWS 事后披露的短期与中期整改清单中，核心主线包含垂直迁移至更大规格 CPU/内存机型（减台数降线程）、加速前端细胞化、将 `shard-map` 缓存外置到独立缓存机队，以及把 CloudWatch 等超级内部服务拆至专属分区前端池 [[1]](https://aws.amazon.com/message/11201/)。`calc/07.py` Model 2 在同等 8,100 台等效算力下对比六种方案：

![垂直升配只换时间不封顶爆炸半径，唯有细胞化与独立缓存才能切断二次增长](assets/07-aws-kinesis-2020-threads/fig-05.svg)

三层对比结论一目了然：

- **垂直升配（2x / 4x 机型）只是争取窗口期的短期止血**：合并为 4,050 台 2x 机型（示意基础线程 1,000）使单机线程从 33,196 降至 17,196（降 48.20%，占上限 52.48%），全池对端线程砍至 65.59M；合并为 2,025 台 4x 机型则压至 9,296（降 72.00%，占 28.37%）。它无需改动通信协议、落地最快，但爆炸半径仍是 100%，且单机线程依旧随未来流量增长线性抬升。
- **定界细胞化（16 / 32 细胞）同步截断线程膨胀与全区连带受波及**：依照 AWS 细胞架构原则给单细胞设定固定最大节点上限，增长靠增加细胞数量而非放大单细胞 [[8]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html) [[9]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。切分为 16 细胞（每细胞封顶 507 台），单机线程降至 2,824（降 91.49%，占上限 8.62%），单点爆炸半径由 100% 缩至 6.25%；切分为 32 细胞（每细胞 254 台），单机线程再降至 1,812（降 94.54%），爆炸半径仅 3.12%。更重要的是，若仅 1 个金丝雀细胞遭遇未知扩容故障，即便沿用保守的 400 台/小时冷启动速率，507 台节点冷重启仅需 76 min，加上 40 min 定位准备，总 MTTR 从 1,028 min 骤降至 116 min（降 88.7%），按受影响租户比例加权的综合影响降低 141.8 倍，单次事故后的年度可用性由 99.8044% 跃升至 99.99862%。
- **外置独立 `shard-map` 缓存池 + 32 细胞彻底根除 $`O(N)`$ 线程并提速冷启动**：前端改用固定小连接池（示意 $`P = 16`$）访问专用缓存机队，单机线程降至 864（降 97.40%，仅占上限 2.64%），全池连接线程压至 0.52M；即使发生全区 7,850 台级别重启，在解除缓存构建与在线业务争用后（示意 1,500 台/小时速率），冷重启耗时从 736 min 压至 314 min，总 MTTR 降至 404 min（降 60.7%）。

新代价与失效模式同样须提前布防：前端之上新增的细胞路由层（Cell Router）必须极薄且具备本地静态映射缓存，否则会沦为新的全区单点 [[8]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html) [[18]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)；面对 CloudWatch 这类巨型内部租户，需拆入独立前端池并在共享细胞内叠加洗牌分片（Shuffle Sharding）以防热点挤占 [[1]](https://aws.amazon.com/message/11201/) [[22]](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding)。

### 4.2 锚点二（T-1d / T+0 变更校验）：70% 内核线程红线与扩容前置仿真

事发前缺乏细粒度线程水位告警与扩容前上限校验，致 10:44 UTC 扩容盲目越界 [[1]](https://aws.amazon.com/message/11201/)。若在变更流水线中接入 `/proc` 四级线程上限实时采集（`/proc/[pid]/status` 的 `Threads` 与 `RLIMIT_NPROC` / `pid_max` / `threads-max` 比值 [[15]](https://man7.org/linux/man-pages/man5/proc.5.html)），设定 70% 容量预警、80% 熔断横向加机，并在审批期自动核算目标规模 $`T_{\text{host}}(N_0 + \Delta N)`$，即可在变更执行前直接拦截本次事故，将爆炸半径归零且实施成本极低。

它的边界在于：静态配额红线只拦住已经列入清单的 OS 资源项，无法拦截尚未认知的「未知隐藏缩放上限」，因此只能作为细胞化落地前的近端安全带，而非终极替代品 [[1]](https://aws.amazon.com/message/11201/)。

### 4.3 锚点三（T+0 依赖边界）：有界早丢弃、CloudWatch 本地 3 小时库与独立状态页演练

若下游消费方提前落实三条静态稳定性边界——Cognito 审计流与 Lambda 指标代理使用固定容量环形缓冲区与满载早丢弃（drop-on-full）且以 `cgroup v2` 锁死内存上限 [[13]](https://docs.kernel.org/admin-guide/cgroup-v2.html) [[4]](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)、CloudWatch 在本地指标库持久化最近 3 小时热数据直接供给告警与 AutoScaling（AWS 事后已于 us-east-1 率先落地 [[1]](https://aws.amazon.com/message/11201/)）、状态页发布工具移除对同区 Cognito 的依赖并把备用工具纳入支持团队定期实操演练 [[1]](https://aws.amazon.com/message/11201/) [[6]](https://aws.amazon.com/message/41926/)——即便 Kinesis 本身中断，级联雪崩也会被牢牢锁死在第 1 跳边缘，Cognito、Lambda、AutoScaling 与 SHD 窗口可用度从 25.0% 稳回 99.99%。

其工程代价是明确且可控的：长时黑洞期间部分审计日志与遥测样本会被主动丢弃以保住主链路存活；CloudWatch 本地 3 h 指标库则增加双写存储成本，且若底层中断超过 3 h，超出窗口的历史基线对比仍会降级。

### 4.4 锚点四（T+156 min 止血窗口）：15:51 UTC 盲目按内存假说重启的负向对照

15:51 UTC 时内存压力是头号嫌疑假说，且团队已知必须重启全池 [[1]](https://aws.amazon.com/message/11201/)。设想一种负向反事实：若指挥官迫于跨服务连带受波及的舆论压力，不等确诊便立即按内存调优方案推动数千台节点冷重启，新启节点仍会在发现全量对端后再度超出线程上限并损毁 `shard-map`，最终被迫再执行第二轮 736 min 受控冷重启，令总中断恶化至 1,764 min（29 h 24 min）。对比现实中团队忍住 108 min 证伪真因、同步开发「权威源直连引导」配置再于 17:39 UTC 精准动刀的决策，这条负向反事实说明：在单次全量恢复代价高达十余小时的场景下，花一两小时证伪假说并并行构筑无风险恢复脚手架，是比「先重启碰运气」更优的事故指挥策略。

| 反事实锚点 | 原发脆弱路径 | 改做动作 | 截断层与量化收益（`calc/07.py`） | 工程代价与新失效模式 |
|---|---|---|---|---|
| T-90d 架构评审 | 单一大池前端全互联 $`O(N)`$ 线程与冷启动争用 | 16/32 细胞定界 + 外置 `shard-map` 独立缓存池 | 截断于 System/Data 层：单机线程降 91.5%–97.4%，爆炸半径 100%→6.25%/3.12%；16 细胞 MTTR 1,028→116 min，加权影响降 141.8x | 新增细胞路由层须保持静态稳定防单点；超级大户（CloudWatch）需单独分区防热点 |
| T-1d / T+0 变更校验 | 缺线程水位告警，扩容未预演临界台数 | 接入 `/proc` 四级限额监控，70% 预警 / 80% 熔断加机 | 截断于变更前（爆炸半径 0%），数周低成本可上线 | 仅防已知 OS 上限，无法替代细胞化防御未知缩放天花板 |
| T+0 依赖边界 | 旁路缓冲阻塞/内存争用；CW 无本地库；SHD 依赖 Cognito | 旁路有界早丢弃 + CW 3 h 本地热库 + 无依赖 SHD 常态演练 | 截断于第 1 跳边缘：Cognito/Lambda/SHD 窗口可用度 25.0%→99.99%，阻断区域连带受波及 | 长时故障期主动丢弃部分遥测/审计；CW 本地库增双写开销且超 3 h 仍退化 |
| T+156 min 止血窗口 | 15:51 UTC 内存假说居首，单轮冷重启耗 736 min | 负向对照：盲目立即重启 vs 证伪确诊并加权威源引导 | 盲目重启致二轮重启，总中断飙至 1,764 min（29.4 h）；证伪实省 12 h+ | 证伪期需顶住 ~1.8 h 持续高报错与外部沟通压力 |

---

## 第 5 章 · 回归 SRE 正传的工程落点

本书专注跨层事故因果全景，具体的内核巡检脚本、细胞路由模板、有界队列实现与元监控落地方案沉淀在 12 本 SRE 正传对应卷册中。面对全互联线程逼近天花板、漫长冷启动亚稳态与跨服务监控失明，可按下图直接路由至正传章节。

![面对大规模全互联机队与跨服务监控失明，按线程裕度、缓存解耦与细胞边界分流治理](assets/07-aws-kinesis-2020-threads/fig-06.svg)

### 5.1 系统内核与容量层：守住线程硬上限与非单调扩容红线

- **Linux 进程调度与四级线程上限**：参见 `SYS-02` [进程调度与线程模型](https://zyaochen.github.io/sre-system/02-process-scheduler/)，详解 `clone(2)` 任务结构、`RLIMIT_NPROC`、`pid_max` 与 `threads-max` 的裁决顺序及 `EAGAIN` 快速排障；配合 `SYS-11` [cgroups v2 与 PSI 压力隔离](https://zyaochen.github.io/sre-system/11-cgroups-v2-psi/) 为宿主机旁路采集代理设置 `pids.max` 与 `memory.max` 硬边界，杜绝代理内存膨胀反噬业务进程。
- **非单调容量建模与过载校验机制**：参见 `PLT-13` [容量建模与需求预测](https://zyaochen.github.io/sre-platform/13-capacity-modeling-demand-forecast/) 与 `SRE-10` [容量规划与过载保护](https://zyaochen.github.io/sre-runbook/10-capacity-overload/)，给出 $`O(N)`$ / $`O(N^2)`$ 隐性内核资源消耗的识别方法、扩容前临界节点数自动校验与准入削峰规范。

### 5.2 数据流、细胞化与冷启动层：拆掉全互联大池并压缩恢复长尾

- **流式系统元数据与分区路由解耦**：参见 `DATA-16` [Kafka、Pulsar 与流式日志系统](https://zyaochen.github.io/sre-data/16-kafka-pulsar-log-stream/)，对照 Kinesis 前后端分层与主流流系统分区元数据同步演进，落位独立元数据/缓存层以根除全互联路由线程耦合。
- **定界多活与细胞化架构**：参见 `SRE-12` [多活与细胞化架构](https://zyaochen.github.io/sre-runbook/12-multi-active-cells/)，涵盖细胞最大规模封顶、薄细胞路由静态稳定性、大租户专属池与洗牌分片组合核算。
- **区域冷启动与亚稳态脱困**：参见 `PLT-20` [区域冷启动与自举恢复](https://zyaochen.github.io/sre-platform/20-regional-cold-start-bootstrap/) 与 `CTL-03` [亚稳态故障与自持雪崩](https://zyaochen.github.io/sre-control/03-metastable-failures/)，拆解触发器移除后为何仍困于退化稳态、冷启动缓存预热与在线流量资源隔离以及健康检查 fail-open 防误杀阈值。

### 5.3 运行期缓冲、观测平面与依赖治理层：斩断跨服务两跳连带受波及

- **独立故障域的元监控与状态页通报**：参见 `OBS-05` [元监控平面与监控自身故障域](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/)，解决主力监控随底层瘫痪、告警成片落入 `INSUFFICIENT_DATA` 时的盲排困局，落位独立带外采集、本地热指标库与零同区依赖状态页演练。
- **进程内有界背压与强弱依赖治理**：参见 `RT-08` [进程内背压与有界内存队列](https://zyaochen.github.io/sre-runtime/08-inprocess-backpressure-memory-queues/) 与 `SRE-15` [强弱依赖治理与静态稳定性](https://zyaochen.github.io/sre-runbook/15-dependency-governance/)，对照 Cognito 缓冲阻塞与 Lambda 指标代理争用教训，落实固定环形缓冲、满载早丢弃（drop-on-full）与周期性「长时依赖黑洞」混沌验收。

| 事故暴露的脆弱环节 | 所属基础设施层 | 精确回链 SRE 正传章节 | 核心工程落点 |
|---|---|---|---|
| 全互联前端小幅扩容超出 OS 线程上限 | System / Platform | `SYS-02` / `PLT-13` / `SRE-10` | 巡检四级内核线程限额、70%/80% 扩容熔断、排查 $`O(N^2)`$ 隐性资源 |
| 后端已细胞化而前端仍是无边界单一大池 | Data / Architecture | `SRE-12` / `DATA-16` | 16/32 定界细胞化、独立 `shard-map` 缓存池、大客户专属池 |
| 摘容不自愈、冷启动争用且健康检查误摘除 | Platform / Control | `PLT-20` / `CTL-03` | 冷启动直连权威源、预热与在线资源隔离、健康检查防全量误杀 |
| Cognito 旁路缓冲阻塞与 Lambda 内存争用 | Runtime / System | `RT-08` / `SYS-11` / `SRE-15` | 有界环形缓冲 + 满载早丢弃、`cgroup v2` 硬限、长时黑洞演练 |
| CloudWatch 失明且状态页依赖 Cognito 自锁 | Observability / Platform | `OBS-05` / `SRE-15` | 独立故障域元监控、3 h 本地热指标库、无依赖状态页常态轮训 |

---

## 参考文献

[1] Amazon Web Services, "Summary of the Amazon Kinesis Event in the Northern Virginia (US-EAST-1) Region", AWS Post-Event Summary, 2020-11-25 [https://aws.amazon.com/message/11201/](https://aws.amazon.com/message/11201/)

[2] Linux man-pages project, "pthread_create(3) — create a new thread (EAGAIN limits)", man7.org [https://man7.org/linux/man-pages/man3/pthread_create.3.html](https://man7.org/linux/man-pages/man3/pthread_create.3.html)

[3] David Yanacek, "Implementing health checks", Amazon Builders' Library [https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks)

[4] David Yanacek, "Using load shedding to avoid overload", Amazon Builders' Library [https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)

[5] Amazon Web Services, "Using Amazon CloudWatch Alarms (INSUFFICIENT_DATA and TreatMissingData)", AWS Documentation [https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Alarms.html](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Alarms.html)

[6] Amazon Web Services, "Summary of the Amazon S3 Service Disruption in the Northern Virginia (US-EAST-1) Region", AWS Post-Event Summary, 2017-03-02 [https://aws.amazon.com/message/41926/](https://aws.amazon.com/message/41926/)

[7] The Linux Kernel Documentation, "Documentation for /proc/sys/kernel/ (threads-max and pid_max)", kernel.org [https://docs.kernel.org/admin-guide/sysctl/kernel.html](https://docs.kernel.org/admin-guide/sysctl/kernel.html)

[8] Amazon Web Services, "Reducing the Scope of Impact with Cell-Based Architecture", AWS Well-Architected Whitepaper [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html)

[9] Joe Magerramov, "Minimizing correlated failures in distributed systems", Amazon Builders' Library [https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)

[10] Amazon Web Services, "Amazon Kinesis Data Streams Terminology and Concepts", AWS Documentation [https://docs.aws.amazon.com/streams/latest/dev/key-concepts.html](https://docs.aws.amazon.com/streams/latest/dev/key-concepts.html)

[11] Abhinandan Das, Indranil Gupta, and Ashish Motivala, "SWIM: Scalable Weakly-consistent Infection-style Process Group Membership Protocol", IEEE/IFIP DSN 2002 [https://www.cs.cornell.edu/projects/Quicksilver/public_pdfs/SWIM.pdf](https://www.cs.cornell.edu/projects/Quicksilver/public_pdfs/SWIM.pdf)

[12] Linux man-pages project, "clone(2) — create a child process / lightweight thread", man7.org [https://man7.org/linux/man-pages/man2/clone.2.html](https://man7.org/linux/man-pages/man2/clone.2.html)

[13] The Linux Kernel Documentation, "Control Group v2 (PIDs Controller)", kernel.org [https://docs.kernel.org/admin-guide/cgroup-v2.html](https://docs.kernel.org/admin-guide/cgroup-v2.html)

[14] Linux man-pages project, "getrlimit(2) / setrlimit(2) — get/set resource limits (RLIMIT_NPROC)", man7.org [https://man7.org/linux/man-pages/man2/getrlimit.2.html](https://man7.org/linux/man-pages/man2/getrlimit.2.html)

[15] Linux man-pages project, "proc(5) — process information pseudo-filesystem", man7.org [https://man7.org/linux/man-pages/man5/proc.5.html](https://man7.org/linux/man-pages/man5/proc.5.html)

[16] Amazon Web Services, "What is Amazon Cognito?", AWS Documentation [https://docs.aws.amazon.com/cognito/latest/developerguide/what-is-amazon-cognito.html](https://docs.aws.amazon.com/cognito/latest/developerguide/what-is-amazon-cognito.html)

[17] Amazon Web Services, "Using CloudWatch Metrics with AWS Lambda", AWS Documentation [https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics.html](https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics.html)

[18] Becky Weiss and Mike Furr, "Static stability using Availability Zones", Amazon Builders' Library [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[19] Amazon Web Services, "What Is Amazon EventBridge?", AWS Documentation [https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-what-is.html](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-what-is.html)

[20] Lexiang Huang, Matthew Magnusson, Abishek Bangalore Muralikrishna, Salman Estyak, Rebecca Isaacs, Abutalib Aghayev, Timothy Zhu, and Aleksey Charapko, "Metastable Failures in the Wild", USENIX OSDI 2022 [https://www.usenix.org/conference/osdi22/presentation/huang-lexiang](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang)

[21] David Yanacek, "Avoiding overload in distributed systems by putting the smaller service in control", Amazon Builders' Library [https://builder.aws.com/content/3EukISjbJAGNdrxjKaN6RG0wlHG/avoiding-overload-in-distributed-systems-by-putting-the-smaller-service-in-control](https://builder.aws.com/content/3EukISjbJAGNdrxjKaN6RG0wlHG/avoiding-overload-in-distributed-systems-by-putting-the-smaller-service-in-control)

[22] Colm MacCárthaigh, "Workload isolation using shuffle-sharding", Amazon Builders' Library [https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding)

---

上一篇：[PM-06](./06-aws-s3-2017-typo-restart.md) · 下一篇：[PM-08](./08-aws-useast1-2021-network-auto.md) · [目录](./README.md)
