# PM-15｜数据面与亚稳态｜Google Cloud 与 UniSuper 2024 删云：空白参数隐式 TTL 与双区共毁

> 工程界常把「跨两个可用区部署」等同于消灭单点故障，但这起发生于 2024 年 5 月的删云事故以最残酷的方式拆穿了物理拓扑与控制面拓扑的错位：物理上分散在两个可用区的计算与存储集群，只要隶属同一个私有云控制对象，在逻辑删除域上就仍是同一个不可分割的故障点。更值得警醒的是，引爆点来自一年前一次合规的内部容量例外开通中留空的输入字段——下游既没有按失败关闭（Fail-Closed）原则拒绝空白参数，也没有让到期销毁走过客户删除路径的提前通知、软删除与人工复核，最终把一次静默的参数缺省放大成了波及 62 万余名养老金会员、历时一至两周才完成冷重建的跨层灾难。

## 核心结论

- **双区物理冗余无法对抗控制面共享命运**：受影响的 Google Cloud VMware Engine（GCVE）私有云在澳大利亚单一区域内横跨两个可用区部署，原本用于抵御单机房或单可用区级基础设施中断；但由于两个可用区被绑定在同一个 GCVE Private Cloud 资源生命周期对象之下，当控制面下发销毁指令时，两区节点同步被清空，物理隔离被控制面共因系数 $`\beta = 1.0`$ 彻底击穿[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。
- **空白参数触发破坏性隐式默认值是配置约定的大忌**：2023 年初，Google 运维人员通过一款内部容量管理例外工具为 UniSuper 开通该私有云时，在表单中留空了一项输入参数；下游后端没有拒绝非法缺省，反而静默套用了「固定 1 年期限并在到期后自动删除」的隐藏默认行为，在操作者与客户均不知情的情况下，为生产金融工作负载埋下了一枚 365 天定时自毁炸弹[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[3]](https://sre.google/workbook/configuration-design/)。
- **工具退役却未清算存量数据库状态，造成 365 天零检出潜伏**：该内部容量管理工具已于 2023 年第四季度彻底废弃并替换为全自动化流程，但此前写入控制面持久层的到期时间戳既没有在退场时接受全库漂移扫描，也缺乏常态化的不变量对账任务，使这颗孤儿定时器在生产库中静默走完了整整一年[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[4]](https://sre.google/sre-book/release-engineering/)。
- **安全限制未下沉到底层状态机，导致内部路径直接旁路软删除**：GCVE 面向客户的常规删除接口具备提前通知、软删除延迟宽限期以及高风险操作人工复核等防误删机制[[5]](https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud)；然而本次由内部留白参数触发的到期自动删除走的是另一条内部代码路径，一次性绕过了全部三道防线，直接落入不可逆硬删除悬崖[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。
- **跨控制面独立备份将数据丢失压至最小，但无法替代低 RTO 架构**：事发时该客户同区域存放在 Google Cloud Storage（GCS）中的备份并未随 GCVE Private Cloud 一并删除，再叠加客户事先布设的第三方异云独立备份，双方联合声明明确指出未发生个人数据泄露，且独立外部备份使数据丢失被压至最小（minimised data loss）并显著加速了恢复；然而，由于缺乏独立控制面上的热备或试点灯骨架，全量私有云冷重建、网络与安全策略重配、TB 级数据回灌以及金融账务端到端对账仍迫使恢复周期拉长至一至两周[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)[[6]](https://sre.google/sre-book/data-integrity/)。

| 维度 | 核验事实与工程定性 |
|---|---|
| 发生日期与披露窗口 | 2023 年初（潜伏植入）→ 2023 Q4（内部工具退役）→ 2024 年 5 月初（到期触发删毁，持续约 1 至 2 周分阶段恢复）；官方复盘与联合声明未公开精确到分钟的 UTC 时刻[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud) |
| 精确影响边界 | 澳大利亚单一云区域内 UniSuper 名下一处跨两个可用区的 GCVE Private Cloud 被误删，导致 62 万余名会员的网站、App 与内部系统中断；该客户其他 GCVE 私有云、Google Account/Org/Folder/Project、其他 GCP 服务、其他客户，以及同区域 GCS 备份均未受波及[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident) |
| 跨越基础设施层 | 内部运维工具层 → GCVE 控制面 API 与定时引擎层 → 裸金属 SDDC（vSphere/vSAN/NSX-T）资源层 → 独立对象存储备份层（GCS/异云）→ 金融应用与会员账务层 |
| 直接触发源 | 2023 年初内部容量管理工具开通时遗留空白输入参数，触发后端隐式「1 年固定期限 + 到期自动删除」默认规则，并于 2024 年 5 月初计时届满执行[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident) |
| 核心放大器 | ① 双可用区绑定于单一 Private Cloud 控制对象导致双区共毁；② 工具退场未清理历史持久层孤儿定时器；③ 内部自动删除路径绕开提前通知、软删除与人工复核（HITL）三层保护机制[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident) |
| 恢复瓶颈 | 无现成异控制面热备集群；需从零重建 GCVE 私有云、逐项恢复网络/防火墙/IAM/KMS 安全配置、回灌海量备份数据，并完成养老基金级的全量账务一致性核对与分批放量[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)[[6]](https://sre.google/sre-book/data-integrity/) |
| 一手复盘来源 | Google Cloud 官方博客《Details of Google Cloud GCVE incident》（2024-05）[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)；UniSuper 与 Google Cloud 联合声明（2024-05）[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

在公有云演进的第二个十年里，托管式 VMware 私有云（Google Cloud VMware Engine，简称 GCVE）被定位为大型传统金融机构向云端平滑迁移的核心桥梁。对于像 UniSuper 这样管理超过 62 万名澳大利亚高校与科研人员退休资产的超级养老基金而言，其核心会员账户管理、雇主缴费清算、投资组合估值批次以及大量企业级 ERP 与合规审计系统长期构建在 VMware 虚拟化技术栈之上。将这些强事务一致性、拥有深厚历史耦合的金融系统彻底重写为云原生无状态微服务周期漫长且充满监管摩擦。借助 GCVE，UniSuper 得以在 Google Cloud 托管的专属裸金属物理服务器上原样运行完整的 VMware 软件定义数据中心（SDDC）——底层由专属裸金属 ESXi 宿主机承载 vSphere 计算虚拟化、vSAN 分布式块存储以及 NSX-T 软件定义网络，上层无缝衔接原生的 VMware 运维体系与灾备软件，同时通过云端骨干网络直接调用 Google Cloud Storage（GCS）、云监控、IAM 与专线互联等基础设施能力[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。

从常规企业架构评审的纸面视角看，UniSuper 在事发前的容灾布局已经显著高于行业基线。在运行态可用性层面，为了防止单一物理机房断电、制冷失灵或单可用区硬件池瘫痪引发停服，UniSuper 在澳大利亚同一云区域内将这处核心 GCVE Private Cloud 横跨两个可用区（across two zones）进行双地理部署，意图把单点物理基础设施故障完全屏蔽在业务层之外[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。在数据持久性保护层面，UniSuper 架构团队同样展现出金融级危机意识：他们没有把全部希望押在 VMware vSAN 集群自带的本地快照里，而是主动建设了一套跨控制面、乃至跨基础设施提供商的多层独立备份防线——一方面在同区域的 GCS 对象存储中持续留存独立的数据备份，另一方面还在另一家独立的第三方基础设施提供商处同步保存了额外的备份副本[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。事后证明，正是这笔在预算评审时极易被视作「过度冗余」的双重备份投入，在 2024 年 5 月挡住了可能导致 62 万余名会员退休资产记录永久灭失的灭顶之灾。

然而，若拨开物理机房与网络拓扑的表象，顺着云平台控制面资源树、内部运维工具通道与持久层生命周期状态机做深度剖析，就能看清三条早已埋伏在系统深处的结构性裂缝。它们在平时风平浪静的监控曲线上完全隐形，却在 2024 年 5 月初彼此咬合，形成了一次教科书级的跨层共振。

![双可用区看似物理隔离，实则共享同一 GCVE 控制面生命线](assets/15-gcp-unisuper-2024-deletion/fig-01.svg)

### 1.1 物理隔离与逻辑删除域的错位：跨双区拉伸集群的共因陷阱

工程实践中最危险的认知盲区，莫过于把「物理故障域隔离」与「控制面生命周期隔离」混为一谈[[7]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)[[8]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。

在传统自建数据中心里，虚拟化管理员掌握 vCenter，物理服务器带外口、底层存储阵列与核心交换机分属独立团队，几乎不可能出现「一条逻辑指令瞬间蒸发整座横跨两栋机房的数据中心」的场景。而在托管裸金属私有云模型中，底层物理硬件供给、集群组装与整个 SDDC 的创建销毁全部收口到云厂商的 GCVE 控制面里。从数据面和物理设施维度看，Zone A 与 Zone B 货真价实具备物理隔离：两区位于彼此独立的物理机房，拥有独立供电、制冷与光缆，vSAN 通过跨区同步复制与第三地见证节点（Witness）保证任意单区彻底断电时另一区无缝接管计算读写。

但切换到控制面生命周期维度，Zone A 与 Zone B 并非两套各自独立注册、各自独立持有生命周期主键的私有云实体，而是作为两个下属节点池共同绑定在「同一个 GCVE Private Cloud 资源对象」之下[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。在控制面数据库表结构里，这两个物理相隔的可用区共享同一条父记录、同一个到期销毁字段、同一个管理平面与同一套编排销毁工作流。针对机房断电这类硬件随机失效，两区是彼此独立的两道安全网；针对控制面逻辑销毁这类系统性指令失效，两区落在了完全重合的单一删除域内，共因失效系数高达 $`\beta = 1.0`$。一旦父级资源进入不可逆销毁流程，控制面编排器会并行向两区裸金属宿主机同时下发租约撤销、网络卸载与存储擦除指令，物理世界的地理间距在几条控制面 RPC 调用面前瞬间归零。

同样必须严格界定本次事故的真实影响边界，杜绝传言中的夸大与张冠李戴。按 Google Cloud 官方复盘的明确澄清，本次误删的精确爆炸半径严格局限于澳大利亚单一云区域内 UniSuper 名下的这一处跨双区 GCVE Private Cloud 对象[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。UniSuper 名下的其他 GCVE 私有云实例、Google Account、Organization、Folder 与 Project 层级结构、其他 Google Cloud 服务及其他租户均毫发无伤；即便物理位置同处澳大利亚这同一个云区域，存放在 GCS 对象存储里的客户数据备份也因隶属完全独立的 GCS 服务控制面，而完全逃过了这次 GCVE 删云波及[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。这一鲜明边界反证了一个底层铁律：决定两个组件会不会同生共死的，从来取决于它们是否挂在同一个控制面删除域的主键之下，而非它们物理相距多少公里。

### 1.2 内部例外工具的「旁路特权」与危险隐式默认值

第二条结构性裂缝，源于超大规模云平台中一类长期缺乏同构治理的灰区软件资产：内部例外管理工具（Internal Exception / Capacity Management Tool）。

公有云面向客户开放的自助控制台与公开 API 通常历经严苛的约定评审、强类型校验与防误删设计。例如在 GCVE 公开文档中，客户通过标准路径删除私有云时，可经由延迟参数（如 `delay_hours`）设置软删除保护窗口，允许在宽限期内随时撤回删除请求[[5]](https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud)。但在服务大型企业客户交付定制化裸金属集群时，常会出现标准自助流程尚未覆盖的容量放置例外需求。2023 年初，Google 运维人员正是为了满足 UniSuper 的特定容量放置需求，遵循既定内部流程使用了一款内部容量管理工具来开通这处跨双区 GCVE Private Cloud[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。

操作人员当时遵循了内部流程，仅是在工具表单中遗留了一个空白输入参数（blank input parameter）。真正把微观留白放大为灾难种子的，是后端控制系统对空白参数的静默处理：下游代码既没有按失败关闭（Fail-Closed）原则拒绝该次非法缺省请求，也没有把空白解释为「长期生产运行」，反而悄无声息地落入了一条操作者毫不知情的隐藏默认分支——为该私有云赋上「固定 1 年期限，并在到期后自动删除」的隐式生命周期属性[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。

从配置设计原理来看[[3]](https://sre.google/workbook/configuration-design/)[[9]](https://datatracker.ietf.org/doc/html/rfc9110)，这种「空白输入 → 静默定时自毁」的反模式通常源于历史复用与弱类型边界失守（机制推演）：工具早期为防止内部临时 PoC 或压测裸金属集群长期泄漏占用机架，顺手写了「未填期限即默认 1 年后自动回收」的备用保护分支，日后被复用到金融生产大客户交付时，前端回执又未将后端自动补全的销毁时间渲染回操作者与客户控制台；同时回归测试矩阵只覆盖了显式传参路径，遗漏了「破坏性字段全留空」的负向约定测试[[10]](https://sre.google/sre-book/testing-reliability/)。它一次性践踏了显式优于隐式、缺省指向最安全保守状态（Fail-Safe Default）以及高危状态双向可见三条软件工程铁律。

### 1.3 工具退役后的「孤儿持久状态」与双轨保护机制失衡

如果系统里只有 2023 年初那一次误写，长达 365 天的潜伏窗口本应留出无数次温和拆弹的机会。真正封死所有生路的，是另外两处紧随其后的治理断层。

首先是「代码退场，状态永生」引发的孤儿持久状态。Google Cloud 复盘披露，该内部容量管理工具早在 2023 年第四季度就已彻底废弃并改为全自动化流程[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。但在有状态基础设施控制面里，工具代码仅是修改数据库的写路径，历史上写进持久层的每一条状态记录都会在工具下线后继续存活[[4]](https://sre.google/sre-book/release-engineering/)。2023 Q4 工具退场时，团队完成了「禁止新增」，却遗漏了针对该工具历史创建记录的全库元数据回溯审计，也未建立常态化不变量对账任务，使那条 1 年到期自毁记录沦为脱离组织视野的孤儿定时器，在生产库中静默走完了剩余半年。

其次是更为致命的「双轨保护机制失衡」。GCVE 面向客户的常规删除通道早已布设了三道厚重防线——提前通知（advance notification）、软删除宽限期（soft delete）与人工复核（human-in-the-loop）[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[5]](https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud)。然而，这三道保护机制被绑定在了「客户发起删除」的业务入口上，未能下沉为底层资源销毁状态机的强制前置态。当内部定时器在一年后触发自动回收时，它直走另一条内部代码路径，一次性绕过全部三道闸门，将整座跨双区生产私有云直接推下不可逆硬删除悬崖[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。

---

## 第 2 章 · 逐分钟全栈时间线

还原本次事故的时间轴必须严守一手证据边界：Google Cloud 官方复盘《Details of Google Cloud GCVE incident》[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident) 与 UniSuper 联合声明《A joint statement from UniSuper and Google Cloud》[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud) 完整披露了贯穿一年多的宏观阶段锚点（2023 年初植入、2023 Q4 工具退役、2024 年 5 月初触发删毁、持续约 1 至 2 周的分阶段恢复），但出于客户安全保密与联合通报口径，两份官方文献均未公开精确到分钟的 UTC 内部系统时间戳。本章严格锚定官方真实时间节点，绝不杜撰分钟级假时刻；涉及底层控制面拆解与冷重建子阶段处统一按相对阶段窗口标注，并明标「机制推演」。

![从 2023 年初留白参数到 2024 年 5 月跨双区删毁的全栈时序](assets/15-gcp-unisuper-2024-deletion/fig-02.svg)

### 2.1 潜伏植入与静默倒计时阶段（2023 年初 — 2024 年 4 月底）

| 官方时间锚点 / 相对阶段 | 涉及层 | 关键事件还原与证据口径 |
|---|---|---|
| 2023 年初（官方披露） | 内部容量工具 → GCVE 控制面 | Google 运维遵循内部流程使用内部容量管理例外工具为 UniSuper 开通澳大利亚单区域跨双区 GCVE Private Cloud；遗留一处空白输入参数，下游未拒绝反而套用「固定 1 年期限 + 到期自动删除」隐式默认值[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident) |
| 2023 年中（机制推演 + 官方背景） | 双区 SDDC 运行态与独立备份域 | UniSuper 核心工作负载稳定上线服务 62 万余名会员，同时持续向同区域 GCS 桶及另一家独立第三方提供商同步数据备份；双方对库内潜伏的 1 年 TTL 毫无察觉[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud) |
| 2023 年 Q4（官方披露） | 内部工具治理层 | 该内部容量管理工具彻底废弃并替换为全自动化流程；但历史写入控制面持久层的到期自毁记录未经扫描清理，成为无人巡检的孤儿定时器[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident) |
| 2024 年 Q1 — 4 月底（机制推演） | GCVE 定时引擎与告警面 | 计时器跨过 T-30d、T-7d、T-1d 临界窗口。因属于内部留白写入字段而非标准客户订阅或删除流，全程零预警邮件、零控制台告警，监控大盘维持全绿假象[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident) |

这一长达 365 天的潜伏窗口彻底割裂了「故障注入」与「故障爆发」的时间因果感知。等到 2024 年 5 月炸弹引爆时，肇事工具早已退场半年，监控变更流里没有任何近期发布可供值班工程师关联，大幅增加了事发初期的定性难度。

### 2.2 触发引爆与双区同步硬删阶段（2024 年 5 月初，T+0 触发窗口）

- **T+0（到期触发与三层保护机制旁路，官方披露）**：距离 2023 年初开通满一年时，GCVE 定时清理引擎触发该 Private Cloud 的到期自动删除。由于请求源来自内部例外路径而非客户主动发起删除，提前通知、软删除宽限期与人工复核三道保护机制全部被直接跳过[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。
- **T+0 后短时间窗内（跨双区实例同步清空，官方披露 + 机制推演）**：控制面编排器对单一 Private Cloud 父对象执行不可逆硬删除，原本横跨两个地理可用区的 vSphere 计算集群、vSAN 分布式存储卷、虚拟机实例与内部 NSX-T 网络配置同批被销毁回收[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。
- **业务入口全面断流（官方披露）**：承载核心业务的底层集群瞬间蒸发，UniSuper 面向 62 万余名会员的官方网站、移动端 App、账户查询服务与部分内部运营系统全部中断[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。

### 2.3 战时排疑、边界定性与备份核验阶段（T+数小时至数日初段）

- **联合战时指挥与排除网络攻击（官方披露）**：UniSuper 与 Google Cloud 立即组建 24×7 联合应急响应团队，双方最高管理层直接介入并发布联合透明声明，首要排除外部勒索软件或网络入侵嫌疑、明确无会员隐私数据泄露，将事件定性为 Google Cloud 侧极其罕见的单租户配置误删事故[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)[[11]](https://sre.google/sre-book/managing-incidents/)。
- **三大幸存资产核验（官方披露）**：团队迅速核定爆炸半径严格局限于这一处 GCVE Private Cloud，客户 Google Account/Org/Folder/Project 及其他 GCP 服务完好；存放在同区域 GCS 里的独立备份丝毫未受波及；UniSuper 在第三方异云提供商处维护的独立备份同样完整无损[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。
- **拍板洁净室冷重建（机制推演 + 官方披露）**：确认原私有云因绕过软删除已被不可逆硬删、无法就地一键恢复后，联合指挥部果断转向洁净室全量冷重建方案[[12]](https://www.nist.gov/cyberframework)。

### 2.4 全量冷重建、数据回灌与分阶段复产阶段（持续约 1 至 2 周）

双方工程师 24×7 连续数日接力推进，跨越四重强串行工程关口完成恢复[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)：

1. **底层私有云重开（官方披露 + 机制推演）**：在澳大利亚目标区域重新调配跨双区专属裸金属宿主机，从零拉起全新 GCVE Private Cloud 并完成 vSphere、vSAN、NSX-T 控制平面初始化。
2. **网络与安全合规重配（官方披露 + 机制推演）**：逐项重建 VPC 对等连接、专线互联、NSX-T 东西向微隔离防火墙、IAM 最小权限与 KMS 密钥绑定，严守金融安全验真红线[[12]](https://www.nist.gov/cyberframework)。
3. **海量备份回灌与依赖树启动（官方披露 + 机制推演）**：依托同区域 GCS 备份与第三方独立备份软件回灌全量虚拟机镜像与数据库基线，按目录认证/DNS → 数据库日志重放 → 中间件 → 业务网关的拓扑依赖次序分层拉起工作负载[[6]](https://sre.google/sre-book/data-integrity/)。
4. **账务对账与分批开放（官方披露）**：对 62 万余名会员的账户余额与相关业务系统完成核对并按优先级分阶段恢复网站、App 与会员服务；双方联合声明明确指出未发生个人数据泄露，且独立外部备份使数据丢失被压至最小（minimised data loss）并显著加速了全量恢复[[2]](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)。

### 2.5 事后全域排雷与系统整改（2024 年 5 月中下旬起）

恢复完成后，Google Cloud 公开披露了四项对应上述根因的平台级整改措施[[1]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)：彻底退役此类内部例外工具并全面统一至客户自助 UI 自动化；全库扫描并人工逐一核查全球全部现存 GCVE Private Cloud，排除类似定时自毁隐患；修复后端对空白输入参数静默赋予固定期限与自动删除默认值的逻辑缺陷；全面复核软删除宽限期、提前通知与人工复核保护机制，堵死内部旁路。

---

## 第 3 章 · 跨层级联放大与止血受阻机理

单次表单留白只是微观输入失误；真正将它放大为波及 62 万余名金融会员、耗时一至两周才完成重建的系统级灾难的，是横跨物理层、控制面层与恢复工程层的四台串联放大器，以及事发瞬间彻底锁死常规回滚路径的止血障碍。本章结合独立可复跑的 Python 标准库复算脚本 `calc/15.py`（支持 `--json` 输出），用三个正交数学模型对核心机理进行定量验证；凡属工程建模参数均明确标注「示意」，并与官方公开的真实边界严格对齐。

![内部例外路径绕开软删除与人工复核，把单次留白变成硬删悬崖](assets/15-gcp-unisuper-2024-deletion/fig-03.svg)

### 3.1 机理一：控制面共享命运与共因失效天花板（模型 1 定量复算）

朴素的高可用估算习惯用独立冗余相乘：若单可用区年均毁灭性物理故障概率为 $`p_{\text{phys}}`$，跨 $`k`$ 区部署的物理共毁概率似乎能压低到 $`p_{\text{phys}}^k`$。然而，当两个或多个物理可用区挂载在同一个父级控制面对象（单一 GCVE Private Cloud）之下时，控制面逻辑销毁便成为共因系数 $`\beta = 1.0`$ 的串联单点[[7]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。设单控制面年均发生破坏性 Bug 或误删事件的概率为 $`p_{\text{cp}}`$，则单控制面跨 $`k`$ 区的年均全区中断概率为：

$$P_{\text{single-cp}}(k) = 1 - \left(1 - p_{\text{phys}}^k\right)\left(1 - p_{\text{cp}}\right) \approx p_{\text{phys}}^k + p_{\text{cp}}$$

若将两份部署拆分至两个各自独立生命周期的控制面（同云双独立控制面或跨云双独立控制面），引入工业可靠性工程中的 $`\beta`$ 因子共因失效模型表示跨控制面残余相关性（如全局 IAM/计费故障或客户共享 IaC 误删），则双控制面同时中断概率降为：

$$P_{\text{dual-cp}}(\beta) = 1 - \left(1 - p_{\text{phys}}^2\right)\left(1 - \left(p_{\text{cp}}^2 + \beta \cdot p_{\text{cp}}\right)\right) \approx p_{\text{phys}}^2 + \beta \cdot p_{\text{cp}} + p_{\text{cp}}^2$$

同时必须严格区分「可用性中断概率」与「永久数据丢失概率」。无外部隔离备份时，永久丢数概率等于 $`P_{\text{single-cp}}(2)`$；若引入同云商独立控制面且开启 Bucket Lock 不可变保留锁的 GCS 备份[[13]](https://cloud.google.com/storage/docs/bucket-lock)（设单备份库独立恢复失败概率为 $`p_{\text{bk}}`$，组织/账单级残余共因因子为 $`\beta_{\text{org}}`$），以及进一步叠加跨提供商不可变冷金库（残余共因因子为 $`\beta_{\text{airgap}}`$，对应 UniSuper 实际架构），两者的永久丢数概率分别为：

$$P_{\text{data,GCS}} = P_{\text{single-cp}}(2) \cdot p_{\text{bk}} + \beta_{\text{org}} \cdot p_{\text{cp}}$$

$$P_{\text{data,GCS+CrossCloud}} = P_{\text{single-cp}}(2) \cdot p_{\text{bk}}^2 + \beta_{\text{airgap}} \cdot p_{\text{cp}}$$

在 `calc/15.py` 模型 1 中代入工程示意参数：$`p_{\text{phys}} = 1.0 \times 10^{-3}\,\text{yr}^{-1}`$、$`p_{\text{cp}} = 5.0 \times 10^{-4}\,\text{yr}^{-1}`$、$`p_{\text{bk}} = 2.0 \times 10^{-3}\,\text{yr}^{-1}`$、$`\beta_{\text{prov}} = 0.05`$、$`\beta_{\text{xc}} = 0.005`$、$`\beta_{\text{org}} = 0.01`$、$`\beta_{\text{airgap}} = 1.0 \times 10^{-4}`$（以上均标明示意口径），实跑输出如下：

| 架构拓扑与隔离层级（`calc/15.py` 示意） | 耦合参数 | 年均双区中断概率 | 可用性改善倍数 | 年均永久丢数概率 | 丢数风险降幅 |
|---|---|---:|---:|---:|---:|
| 单控制面跨 2 区，无外部备份（脆弱基线） | $`k=2, \beta=1.0`$ | $`5.010 \times 10^{-4}`$ | $`1.00\times`$ | $`5.010 \times 10^{-4}`$ | $`1.0\times`$ |
| 单控制面扩至 3 区（仅增物理区不拆控制面） | $`k=3, \beta=1.0`$ | $`5.000 \times 10^{-4}`$ | $`1.00\times`$ | $`5.000 \times 10^{-4}`$ | $`1.0\times`$ |
| 单控制面跨 2 区 + 同云独立 GCS Bucket Lock | $`\beta_{\text{org}}=0.01`$ | $`5.010 \times 10^{-4}`$ | $`1.00\times`$ | $`6.002 \times 10^{-6}`$ | $`83.5\times`$ |
| 单控制面跨 2 区 + GCS + 跨云独立金库（UniSuper 格局） | $`\beta_{\text{airgap}}=10^{-4}`$ | $`5.010 \times 10^{-4}`$ | $`1.00\times`$ | $`5.200 \times 10^{-8}`$ | $`9,633.9\times`$ |
| 同云双独立控制面（两套独立生命周期 Private Cloud） | $`\beta_{\text{prov}}=0.05`$ | $`2.625 \times 10^{-5}`$ | $`19.09\times`$ | — | 另配独立备份 |
| 跨云双独立控制面（双异构提供商独立运行态） | $`\beta_{\text{xc}}=0.005`$ | $`3.750 \times 10^{-6}`$ | $`133.60\times`$ | — | 另配独立备份 |

模型 1 的定量结果揭示了两条极具冲击力的结论：第一，在单控制面跨双区架构下，控制面共因删毁风险（$`5.0 \times 10^{-4}`$）是物理双区同时毁灭风险（$`1.0 \times 10^{-6}`$）的整整 500.0 倍，占总中断风险的 99.8%；哪怕把集群继续扩至 3 区甚至 4 区，年均中断概率依然被钉死在 $`5.000 \times 10^{-4}`$ 的共因天花板上（$`\lim_{k\to\infty} P_{\text{single-cp}}(k) = p_{\text{cp}}`$）。第二，UniSuper 架构的成败在表中一目了然——它在可用性维度承受了单控制面共毁，但在持久性维度凭借「独立 GCS + 异云独立备份」将永久丢数风险压低了 9,633.9 倍（接近四个数量级），直接解释了「周级中断但数据丢失被压至最小」的真实结局。该模型的边界条件在于：一旦客户把两套独立控制面的自动化销毁权限合并进同一条无隔离审批的 CI/CD 流水线，有效共因系数 $`\beta`$ 会瞬间反弹回 1.0，使跨云隔离失效。

### 3.2 机理二：365 天静默潜伏暴露与软删除宽限期拦截概率（模型 2 定量复算）

单次留白参数穿过四级放大器最终引发两周级中断的因果结构如下图所示。

![单次参数留白经四级放大演变为两周级跨双区灾难性中断](assets/15-gcp-unisuper-2024-deletion/fig-04.svg)

在 `calc/15.py` 模型 2 中，我们将 365 天潜伏期与触发瞬间的保护机制拆为两段串联方程。第一段刻画触发前周期性元数据不变量巡检的累计检出率（全年巡检 $`N_{\text{scans}}`$ 次，单次覆盖与检出乘积为 $`c \cdot q`$）：

$$P_{\text{detect}}(N_{\text{scans}}) = 1 - \left(1 - c \cdot q\right)^{N_{\text{scans}}}$$

第二段刻画标准受保护路径下的多级拦截能力：先执行 $`m = 3`$ 轮提前通知（T-30d、T-7d、T-1d，单轮被察觉中止概率 $`p_{\text{ack}} = 0.65`$，示意，累计拦截率 $`P_{\text{warn}} = 1 - (1 - p_{\text{ack}})^3 = 95.713\%`$），再强制落入长度为 $`W`$ 天的软删除宽限期。设 Tier-0 活跃生产系统停服告警后的跨组织紧急叫停响应均值 $`\mu_{\text{prod}} = 0.5\,\text{days}`$（12 小时），考虑节假日与复杂升级链路的保守响应均值 $`\mu_{\text{cons}} = 2.0\,\text{days}`$（48 小时，均标明示意），并叠加大爆炸半径人工双签复核（双人同漏率 $`p_{\text{hitl}} = 0.02`$，示意）：

$$P_{\text{intercept}}(W) = 1 - e^{-W / \mu_{\text{halt}}}, \qquad P_{\text{residual}}(W) = \left(1 - P_{\text{warn}}\right)\left(1 - P_{\text{intercept}}(W)\right) \cdot p_{\text{hitl}}$$

`calc/15.py` 模型 2 的实跑结果首先显示了潜伏期巡检的巨大乘数效应：在 2023 Q4 工具退场后未做漂移扫描（$`N = 0`$）的真实状态下，365 天内提前检出率为 0.0%，逃逸引爆率 100.0%；一旦引入季度元数据审计（$`N = 4, c \cdot q = 0.85`$），检出率即跃升至 99.949%；即便是单次仅抽检 25% 的轻量级周度自动化对账（$`N = 52`$），全年累计检出率也高达 99.99997%（逃逸率仅 $`3 \times 10^{-5}\%`$）。

更为震撼的是软删除宽限期 $`W`$ 的独立拦截对比：

| 软删除宽限期 $`W`$（天） | 无通知 + 活跃生产拦截（$`\mu=0.5\,\text{d}`$） | 无通知 + 保守响应拦截（$`\mu=2.0\,\text{d}`$） | 3 轮通知 + 宽限保守拦截 | 全保护机制(+HITL)残余硬删率 |
|---:|---:|---:|---:|---:|
| 0 天（事发旁路实况） | 0.0000% | 0.0000% | 95.71250% | $`8.575 \times 10^{-4}`$ |
| 1 天 | 86.4665% | 39.3469% | 97.39950% | $`5.201 \times 10^{-4}`$ |
| 3 天 | 99.7521% | 77.6870% | 99.04333% | $`1.913 \times 10^{-4}`$ |
| 7 天（参考 GCS 软删默认） | 99.9999% | 96.9803% | 99.87053% | $`2.589 \times 10^{-5}`$ |
| 14 天 | 100.0000% | 99.9088% | 99.99609% | $`7.820 \times 10^{-7}`$ |
| 30 天 | 100.0000% | >99.9999%（99.99997%） | >99.99999% | $`2.62 \times 10^{-10}`$（脚本 9 位小数下趋近 0） |

数字的对比无需修饰：内部例外路径将宽限期归零并跳过通知，直接把拦截率压成了绝对的 0%；反过来，只要把 14 天不可绕过软删除宽限期下沉到 GCVE 底层状态机（参考 GCS Soft Delete 默认 7 天最长 90 天[[14]](https://cloud.google.com/storage/docs/soft-delete)及 GCVE 客户删除延迟窗口[[5]](https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud)），即便处于零提前通知的最恶劣场景，保守 48 小时响应下依然能拦截 99.9088% 的误删，叠加通知与 HITL 双签后残余硬删率跌破百万分之一（$`7.82 \times 10^{-7}`$）。边界条件在于：软删除防御意外误删极度有效，但无法单独抵御持有最高管理员权限且同步篡改宽限期的蓄意攻击者，必须与不可变保留锁（Bucket Lock[[13]](https://cloud.google.com/storage/docs/bucket-lock)）和带外双签联用。

### 3.3 机理三：私有云全量冷重建 RTO 分解与成本-RTO 帕累托前沿（模型 3 定量复算）

面对「同区域 GCS 备份完好、云端骨干网络带宽充裕，为何仍需 1 至 2 周才能恢复」的普遍困惑，`calc/15.py` 模型 3 给出了穿透「容量除以带宽」幻觉的工程分解[[6]](https://sre.google/sre-book/data-integrity/)。以一套对齐公开恢复量级的养老基金示意规模为例（承载 800 台 VM、450 条网络微隔离规则、待恢复备份有效总量 $`V_{\text{data}} = 120\,\text{TB}`$，计入目录重建、解压解密、vSAN 双区写入放大后的持续有效回灌吞吐 $`B_{\text{eff}} = 3.2\,\text{Gbps} = 1.44\,\text{TB/h}`$，均明标示意）：

| 冷重建阶段（`calc/15.py` 示意模型） | 耗时 | 占串行总耗时 | 串行工程约束 |
|---|---:|---:|---|
| S1 故障定性、排除网络攻击、备份完好性核验与战时决策 | 12.00 h | 5.6% | 金融合规底线：须先排除勒索潜伏与备份污染再启洁净室重建[[12]](https://www.nist.gov/cyberframework) |
| S2 双区 GCVE 私有云重开与 SDDC / vSAN / NSX-T 初始化 | 24.00 h | 11.1% | 跨两区重调专属裸金属宿主机池，完成集群与管理平面初始化 |
| S3 VPC、专线互联、NSX-T 防火墙、IAM 与 KMS 安全重配 | 30.00 h | 13.9% | 逐条还原微隔离与审计策略，通过安全验真前严禁挂载生产数据 |
| S4 120 TB 备份跨通道回灌（3.2 Gbps 有效吞吐） | 83.33 h | 38.7% | 受限于目标存储集群写放大、解压解密与并发恢复通道上限 |
| S5 数据库增量日志重放与 800 VM 分层拓扑依赖拉起 | 18.00 h | 8.4% | 严守认证/DNS → 核心库 → 中间件 → 业务前端的依赖拉起次序 |
| S6 62 万+会员账务对账、一致性审计与分阶段放量 | 48.00 h | 22.3% | 所有会员账户余额、缴费队列与估值批次须零误差核平后放量[[6]](https://sre.google/sre-book/data-integrity/) |
| 串行总 RTO / 核心流水线并行 RTO / 含长尾全业务恢复 | 215.33 h（8.97 天） / 193.83 h（8.08 天） / 311.33 h（12.97 天） | 100.0% | 高度吻合官方「1 至 2 周分阶段恢复」包络；非传输开销高达 132.0 h（61.3%） |

吞吐灵敏度扫描暴露出冷重建的「阿姆达尔串行底线」：当有效恢复吞吐从 1.6 Gbps 提速至 3.2、6.4 乃至 12.8 Gbps 时，S4 数据传输时间虽从 166.67 小时一路压缩到 83.33、41.67 乃至 20.83 小时，但串行总 RTO 仍分别高达 298.67 h（12.44 天）、215.33 h（8.97 天）、173.67 h（7.24 天）和 152.83 h（6.37 天）。无论把网线加多粗，132.0 小时的非传输固定开销（定性排疑、重开私有云、安全重配、依赖启动与金融对账）依然将冷重建死死按在周级台阶上。

进一步引入年度总风险成本（Total Cost of Risk，$`\text{TCOR} = C_{\text{infra,yr}} + p_{\text{wipeout}} \cdot \text{RTO} \cdot c_{\text{outage}}`$），以单套双区私有云基线年化成本 $`C_0 = \$2.40\text{M/yr}`$、每小时全量停服综合损失 $`c_{\text{outage}} = \$0.15\text{M/h}`$（均标明示意），分别在 $`p = 5\times10^{-4}\,\text{yr}^{-1}`$ 与 $`p = 5\times10^{-3}\,\text{yr}^{-1}`$ 下对比四类容灾架构：

| 容灾架构方案（示意测算口径） | 成本倍数 | 年化基建投入 | 典型 RTO | 典型 RPO | TCOR（$`p=5\times10^{-4}`$） | TCOR（$`p=5\times10^{-3}`$） | 核心权衡 |
|---|---:|---:|---:|---:|---:|---:|---|
| 冷重建（独立 GCS + 跨云不可变备份） | $`1.08\times`$ | $`\$2.592\text{M}`$ | 215.3 h | 1.00 h | $`\$2.608\text{M}`$ | $`\$2.754\text{M}`$ | 数据损失压至最小且期望 TCOR 最低，但尾部停服 1–2 周声誉冲击极大 |
| 试点灯（异控制面骨架 + 不可变 IaC + 持续日志归档） | $`1.35\times`$ | $`\$3.240\text{M}`$ | 36.0 h | 0.25 h | $`\$3.243\text{M}`$ | $`\$3.267\text{M}`$ | 成本仅增 25%，砍掉 S2/S3 瓶颈将 RTO 压至 1.5 天，性价比前沿 |
| 热备（异云/自建 30% 容量 SDDC + 准实时复制） | $`1.65\times`$ | $`\$3.960\text{M}`$ | 8.0 h | 0.08 h | $`\$3.961\text{M}`$ | $`\$3.966\text{M}`$ | 小时级切换，长期双栈运维与演练同步成本明显攀升 |
| 跨云双活（双独立控制面 100% 全量容量） | $`2.30\times`$ | $`\$5.520\text{M}`$ | 0.5 h | 0.01 h | $`\$5.520\text{M}`$ | $`\$5.520\text{M}`$ | 分钟级切换，造价翻倍且显著放大跨云事务延迟与脑裂风险 |

这组测算给出了冷静的经济答案：针对罕见的整云误删事件盲目追求跨云双活（$`2.30\times`$），每年多付 228 万美元以上基建投入不说，双活本身引入的跨云分布式脑裂风险在平时反而更易制造数据损坏事故。真正的帕累托最优解，是云厂商用底层软删除将误删频率再压低三个数量级，同时高监管企业采用「异云不可变备份 + 独立控制面试点灯骨架 + 声明式 IaC」（$`1.35\times`$），以克制的边际投入将最坏 RTO 锁死在天级可承受区间。

### 3.4 止血受阻机理：为何三类常规回滚手段在 T+0 同时失效

传统生产故障的黄金止血法则在本次删云瞬间全部失灵：第一，流量切流失灵，因为跨双区节点挂在同一父对象下同步清空，已无存活后端可切；第二，变更回滚失灵，因为写入定时器的变更远在一年前且工具已退场半年，更因为硬删除属于不可逆有状态销毁，修复代码无法让已回收的物理块存储凭空重现；第三，原地解冻失灵，因为内部到期路径跳过了软删除回收站，彻底堵死了分钟级 `Undelete` 的最后一条生路。在有状态基础设施里，拦截不可逆销毁的唯一窗口永远在销毁指令触碰底层存储之前。

---

## 第 4 章 · 反事实推演

为了将历史悲剧转化为可迁移的工程设计准绳，我们将时钟拨回因果链尚未锁死的四个关键锚点，逐一追问：若改做 X，级联链条会在哪一层被截断？代价几何？又会引入什么新的失效模式？

![四个反事实干预锚点的级联截断层级、工程代价与残留风险对照](assets/15-gcp-unisuper-2024-deletion/fig-05.svg)

### 4.1 锚点一（T-365d，2023 年初开通瞬间）：参数约定强制 Fail-Closed 拒空

- **若改做 X**：将 GCVE 控制面建云 API 与内部容量工具的生命周期字段改为强类型非空枚举（严格隔离 `PERMANENT_PRODUCTION` 与仅限测试租户的 `EPHEMERAL_FIXED_TERM`），彻底删除后端「空白输入静默套用 1 年固定期限并自动删除」的备用保护分支；对未显式指定合法期限的请求一律返回 HTTP `400 Bad Request` 拒绝写入[[3]](https://sre.google/workbook/configuration-design/)[[9]](https://datatracker.ietf.org/doc/html/rfc9110)，并在 CI 中固化「破坏性字段全置空」负向回归测试[[10]](https://sre.google/sre-book/testing-reliability/)。
- **级联截断层**：在第一级（参数约定层）实现 100% 根治阻断。2023 年初留白提交当场报错提示补填，定时自毁字段从未落库，后续四级放大链条完全不会发生。
- **工程代价**：四个锚点中性价比最高——仅需少量后端校验代码、数据库非空约束与单测，运行期几乎零额外资源消耗。
- **新失效模式与完整链路**：贸然强推 Fail-Closed 可能导致依赖旧默认行为的内部测试自动化脚本批量开通失败；若草率改默认值为「永久保留」，又会造成内部测试裸金属集群长期泄漏霸占昂贵机架。完整链路解法是按租户等级物理隔离生产与测试接口，对生产商业租户彻底禁用隐式 TTL，对测试租户同样要求显式传参拒空。

### 4.2 锚点二（T-180d，2023 年 Q4 内部工具退役时）：工具退场绑定全库状态清算与季度不变量巡检

- **若改做 X**：将有状态内部工具的下线规范升级为「代码退场 + 持久层状态清零」双校验机制[[4]](https://sre.google/sre-book/release-engineering/)：归档旧容量工具前，强制全库扫描该工具历史创建的所有 GCVE 记录，核查生产级客户是否误挂非空自动删除时间；同时上线只读常态化不变量对账任务，周期性交叉比对底层到期表与商业计费合约库。
- **级联截断层**：在第二级（生命周期治理层）无痛截断。按 `calc/15.py` 模型 2 测算，即便只是单次覆盖 85% 的季度元数据审计，365 天潜伏期内的提前检出率亦达 99.949%；工具退场定向全扫更能在距引爆还有半年时纯元数据静默拆弹，业务零中断。
- **工程代价**：维护跨控制面与合约库的只读对账流水线及工单完整链路，年化算力与人力开销极低。
- **新失效模式与完整链路**：若内部测试、试用与商业生产集群标签不清，巡检器会产生大量假阳性告警诱发值班员告警疲劳，进而淹没真实孤儿定时器；若给巡检器错误授予自动修改数据库的写权限，巡检器自身的 Bug 反而会酿成误改事故。必须死守「严格只读 + 高信噪比合约交叉核验 + 人工确认完整链路」。

### 4.3 锚点三（T+0，2024 年 5 月初触发瞬间）：提前通知、14 至 30 天软删除与人工双签下沉至底层状态机

- **若改做 X**：消除「客户路径有保护机制、内部路径直通硬删」的双轨割裂，将 `PENDING_NOTIFICATION`（T-30d/7d/1d 多通道预警）→ `SOFT_DELETED`（14 至 30 天不可缩短宽限期，锁定物理宿主机与 vSAN 存储块严禁回收再售）→ `HITL_REVIEW`（跨多区或超节点阈值生产私有云强制双人人工复核与客户带外确认）焊死在底层资源状态机的唯一销毁跃迁路径上[[5]](https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud)[[14]](https://cloud.google.com/storage/docs/soft-delete)。
- **级联截断层**：在第三级（控制面保护机制层）充当终极安全气囊。即便前两道防线全部失守、且通知通道同时失灵，14 天不可绕过宽限期仍能以 99.9088%（保守 48 小时响应）至接近 100%（活跃生产 12 小时响应）的概率拦截硬删，将两周级冷重建压缩为分钟至小时级原地解冻。
- **工程代价**：云厂商在宽限期内须冻结专属裸金属硬件回收，承担短期物理容量周转率折损与缓冲成本，但相比跨双区误删造成的品牌重创与联合救灾投入，这笔直接成本微不足道。
- **新失效模式与完整链路**：一刀切的 14 天强软删会摩擦合规速删诉求（如司法或 GDPR 限期擦除）及高频测试集群回收并引发计费争议。完整链路解法是软删期免收计算费、测试集群走白名单短宽限，同时为生产合规速删提供经客户与云端双签的独立加密密钥销毁（Crypto-Shredding）逃生通道，而非留下一条内部自动脚本可直通的无保护机制后门。

### 4.4 锚点四（客户侧前置架构决策）：控制面解耦与「异云不可变备份 + 异控制面试点灯」

- **若改做 X**：站在高监管金融租户视角，将「单一云控制面可能发生灾难性误删」纳入威胁模型[[7]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)[[8]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。在守住「同区域独立 GCS Bucket Lock + 跨提供商不可变冷金库」最小化丢数底线之上，将架构升级为两套独立控制面（双独立区域私有云，或年化约 $`1.35\times`$ 成本的异控制面声明式 IaC 试点灯骨架）。
- **级联截断层**：在第一级（消除控制面共因）与第四级（消除冷建前置瓶颈）双重截断。按模型 1 与模型 3 复算，控制面共因中断风险下降 19.09 倍（同云双控制面）至 133.60 倍（跨云双控制面）；试点灯方案可将最坏核心 RTO 由 ~215 小时压缩至 ~36 小时以内。
- **工程代价**：年化基础设施投入增加 25% 至 35%，且要求彻底消除手工控制台配置漂移，实现全量基础设施即代码（IaC）。
- **新失效模式与完整链路**：备骨架长期不演练会导致配置静默过时（真灾切换拉不起）；若把主备两套控制面并入同一套无隔离审批的 IaC 状态文件与流水线，一次错误全局 `destroy` 会重新制造共因团灭。须坚持「分域独立状态文件 + 独立凭据 + 季度洁净室真实拉起演练」。

---

## 第 5 章 · 回归 SRE 正传的工程落点

2024 年 5 月的删云风波迫使整个行业重新正视两件事：对于云平台构建者，破坏性控制面必须把 Fail-Closed 校验、工具退场状态清算与底层不可绕过软删除当作硬定律；对于云上企业租户，必须穿透「多可用区高可用」的物理表象直抵控制面删除域，并将「防永久丢数」与「压低恢复时间 RTO」拆成两套独立完整链路的容灾蓝图。

![企业级云上核心系统抗控制面删毁的隔离与容灾选型决策树](assets/15-gcp-unisuper-2024-deletion/fig-06.svg)

下表将本次事故暴露的每一层薄弱环节精确映射回 12 本 SRE 正传对应章节，方便工程团队直达原书查阅具体 Runbook、架构隔离模式与防护阈值：

| 事故暴露的跨层缺陷 | 精准映射的 SRE 正传章节 | 在正传中应查阅的具体工程规范与防护阈值 |
|---|---|---|
| 物理跨双区与逻辑删除域错位（单 Private Cloud 共因系数 $`\beta = 1.0`$） | [SRE-03｜故障域建模与共因隔离](https://zyaochen.github.io/sre-runbook/03-failure-domains/) | 查阅共享命运图谱测绘方法，严格区分物理机房域、网络域与控制面删除域，消灭「伪多区高可用」盲区 |
| 数据损失压至最小却耗时 1 至 2 周冷重建（低 RPO 与周级 RTO 错配） | [SRE-11｜容灾目标 RTO/RPO 与分级演练](https://zyaochen.github.io/sre-runbook/11-dr-objectives/) | 查阅金融与核心业务 RTO/RPO 分级矩阵、非传输串行恢复税估算方法及跨控制面真实演练验收标准 |
| 内部例外工具空白参数触发隐式 TTL 并绕过软删除与人工复核 | [CTL-12｜控制面对账自动化与爆炸半径保护机制](https://zyaochen.github.io/sre-control/12-reconcile-automation-blast-radius/) | 查阅控制面状态机底层保护机制下沉模式、爆炸半径熔断器、不可绕过软删除宽限期与大半径 HITL 双签闸门 |
| 私有云硬删后 VPC、专线、微隔离防火墙与集群从零手工重配 | [PLT-01｜IaC 状态管理与变更爆炸半径](https://zyaochen.github.io/sre-platform/01-iac-state-blast-radius/) | 查阅声明式 IaC 按故障域拆分状态文件、`prevent_destroy` 保护锁、配置漂移检测与洁净室一键拉起规范 |
| 单云控制面毁灭威胁下的双独立控制面、试点灯与跨云双活权衡 | [PLT-19｜云厂商故障与跨云撤离架构](https://zyaochen.github.io/sre-platform/19-cloud-provider-outage-evacuation/) | 查阅 TCOR 成本-RTO 帕累托选型框架、试点灯保鲜演练机制及防范跨云脑裂与共因自动化的隔离红线 |
| 同区域独立 GCS 备份与第三方异云备份将 62 万余名会员数据丢失压至最小 | [DATA-05｜数据损坏、不可变备份与时间点恢复](https://zyaochen.github.io/sre-data/05-corruption-backup-pitr/) | 查阅 3-2-1-1-0 不可变备份（Bucket Lock / WORM）设计、备份与生产凭据双隔离、日志重放及真实吞吐实测方法 |
| 事发初期排除勒索网络攻击、洁净室合规重建与跨企业透明复盘 | [SEC-23｜网络韧性、洁净室恢复与金融合规](https://zyaochen.github.io/sre-security/23-cyber-resilience-clean-room-compliance/) | 查阅误删与恶意入侵鉴别排疑清单、洁净室安全验真、独立 KMS 密钥托管及面向客户与监管的透明危机沟通机制[[15]](https://sre.google/sre-book/postmortem-culture/) |

### 5.1 给云平台构建者的三条刚性自检

- **消除特权例外旁路，强推内外路径同构**：任何面向内部 SRE 或交付团队的例外开通工具，必须与公网客户 API 共享同一套强类型参数校验与生命周期状态机；旧工具退役变更单必须把「全库扫描并清零历史持久层异常状态」设为阻塞前提[[4]](https://sre.google/sre-book/release-engineering/)。
- **破坏性字段严禁隐式自毁默认**：控制面 API 与数据库 Schema 对 TTL、自动淘汰与销毁字段实施 Fail-Closed 显式必填校验，并在 CI 中常规运行「所有可选参数全部置空」的边界模糊测试[[10]](https://sre.google/sre-book/testing-reliability/)[[3]](https://sre.google/workbook/configuration-design/)。
- **软删除与人工双签焊死在底层状态机**：无论销毁请求来自客户控制台、欠费流水线还是内部定时器，生产级高影响资源必须强制经过提前多轮通知、7 至 30 天物理存储冻结不回收的软删除宽限期，以及大半径销毁人工双签复核[[5]](https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud)[[14]](https://cloud.google.com/storage/docs/soft-delete)。

### 5.2 给云上企业架构师的三条刚性自检

- **穿透多区标签，核定控制面删除域**：逐一盘点所有标称「多可用区高可用」的托管服务，核实其底层到底有几个独立控制面父对象；凡共因系数 $`\beta = 1.0`$ 者，一律在架构风险登记册中如实标注控制面单点边界[[7]](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)。
- **死守独立控制面与异云不可变备份底线**：核心资产系统必须标配与生产控制面凭据彻底隔离的对象存储不可变保留锁（Bucket Lock / WORM[[13]](https://cloud.google.com/storage/docs/bucket-lock)）叠加独立账号或第三方异云冷金库，把永久丢数概率压低近四个数量级。
- **用真实洁净室冷建演练校准 RTO 并理性选型**：切勿用「单库恢复 20 分钟」的局部演练代替整云蒸发后的全链路重建压测[[6]](https://sre.google/sre-book/data-integrity/)；对照业务尾部容忍度与预算，在冷重建（$`1.08\times`$）、异控制面试点灯（$`1.35\times`$）与跨云双活（$`2.30\times`$）之间做出有数据支撑的清醒决策，同时将 UniSuper 与 Google Cloud 在危机中坚持的透明通报与无指责复盘文化纳入跨组织应急协作规范[[11]](https://sre.google/sre-book/managing-incidents/)[[15]](https://sre.google/sre-book/postmortem-culture/)。

---

## 参考文献

[1] Google Cloud. Details of Google Cloud GCVE incident (2024-05) [https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)

[2] UniSuper & Google Cloud. A joint statement from UniSuper and Google Cloud (2024-05) [https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud](https://www.unisuper.com.au/about-us/media-centre/2024/a-joint-statement-from-unisuper-and-google-cloud)

[3] Google SRE Workbook. Configuration Design and Best Practices [https://sre.google/workbook/configuration-design/](https://sre.google/workbook/configuration-design/)

[4] Google SRE Book. Release Engineering [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

[5] Google Cloud Documentation. Delete a Google Cloud VMware Engine private cloud [https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud](https://cloud.google.com/vmware-engine/docs/private-clouds/howto-delete-private-cloud)

[6] Google SRE Book. Data Integrity: What You Read Is What You Wrote [https://sre.google/sre-book/data-integrity/](https://sre.google/sre-book/data-integrity/)

[7] Amazon Builders' Library. Minimizing correlated failures in distributed systems [https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems](https://builder.aws.com/content/3Ev2H7t3l2eZa9xBXiZcAjz12JK/minimizing-correlated-failures-in-distributed-systems)

[8] Amazon Builders' Library. Static stability using Availability Zones [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[9] IETF. RFC 9110: HTTP Semantics [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[10] Google SRE Book. Testing for Reliability [https://sre.google/sre-book/testing-reliability/](https://sre.google/sre-book/testing-reliability/)

[11] Google SRE Book. Managing Incidents [https://sre.google/sre-book/managing-incidents/](https://sre.google/sre-book/managing-incidents/)

[12] National Institute of Standards and Technology (NIST). Cybersecurity Framework (CSF) [https://www.nist.gov/cyberframework](https://www.nist.gov/cyberframework)

[13] Google Cloud Documentation. Cloud Storage Bucket Lock and Retention Policies [https://cloud.google.com/storage/docs/bucket-lock](https://cloud.google.com/storage/docs/bucket-lock)

[14] Google Cloud Documentation. Cloud Storage Soft Delete [https://cloud.google.com/storage/docs/soft-delete](https://cloud.google.com/storage/docs/soft-delete)

[15] Google SRE Book. Postmortem Culture: Learning from Failure [https://sre.google/sre-book/postmortem-culture/](https://sre.google/sre-book/postmortem-culture/)

---

上一篇：[PM-14](./14-roblox-2021-consul-73h.md) · 下一篇：[PM-16](./16-cloudflare-2023-pdx04-power.md) · [目录](./README.md)
