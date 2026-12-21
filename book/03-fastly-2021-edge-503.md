# PM-03｜控制面与全球路由｜Fastly 2021 全球 503：单客户有效配置如何引爆潜伏缺陷

> 2021 年 6 月 8 日 09:47 UTC，一次没有任何语法错误、完全合规的单客户配置推送，瞬间令全球边缘云平台 Fastly 的 85% 网络返回 HTTP 503，将 GOV.UK、Reddit、The New York Times、CNN、BBC、GitHub 静态资产与 PyPI 等大批互联网入口一同挡在门外。底层 IPv4/IPv6 与 BGP Anycast 路由全程完好，外部亦未发起恶意攻击；真正引爆这场全球中断的，是早在 27 天前（5 月 12 日）便已静默部署到共享运行时里的潜伏软件缺陷，在秒级全网配置分发、多租户运行时共域与单 CDN 高度集中三重结构性耦合下的必然共振。

## 核心结论

这起事故是「潜伏代码 × 合法客户变更 × 多租户共享边缘运行时」共振的典型样本。横跨边缘交付、平台发布、运行时隔离与控制回路四层，五条核心判断值得固化进架构评审基线：

- **直接触发源是一次合法的单客户配置变更，真正的「炸药」早在 27 天前就已埋入全网运行时**：Fastly 官方复盘确认，2021 年 5 月 12 日启动的一次软件部署引入了一个未检出缺陷，仅在特定客户配置与特定运行条件同时满足时触发 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。6 月 8 日 09:47 UTC，单个客户推送了一条完全合规的配置更新，立即在共享边缘运行时中命中该路径，令 85% 的 Fastly 网络返回错误 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。仅靠语法校验与离线 QA 无法拦截「合规输入与潜伏运行时状态交汇」的长尾缺陷 [[2]](https://sre.google/sre-book/testing-reliability/)。
- **底层互联网路由全程正常，故障位于应用层共享缓存，BGP Anycast 反而把全球流量持续送入报错节点**：APNIC 事后分析指出，6 月 8 日通往 Fastly 边缘节点的 IPv4/IPv6 与 BGP 路由并未中断，用户无法访问是因为边缘 Web 缓存服务器在应用层返回了 HTTP 503 Service Unavailable [[3]](https://blog.apnic.net/2021/06/09/no-the-internet-was-not-down/) [[4]](https://datatracker.ietf.org/doc/html/rfc9110)。由于 Anycast 路由层未感知应用层故障（符合 RFC 4786 特征 [[5]](https://datatracker.ietf.org/doc/html/rfc4786)），Kentik 遥测到 Fastly 出口流量体积自 09:49 UTC 起暴跌 75% [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)。
- **秒级全球配置推送与多租户共享进程叠加，将单租户变更的爆炸半径放大至全网 85%**：Fastly 将基于 Varnish 的 VCL 编译执行与秒级全球配置同步作为核心优势 [[7]](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/about-fastly-vcl/) [[8]](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease)。在缺少细胞级逻辑分片（Shuffle Sharding） [[9]](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding)、每请求沙箱隔离 [[10]](https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime) 与配置分波灰度校验的前提下，全球秒推机制反而充当了零延迟放大器，使单个客户的常规操作瞬间波及绝大多数全球站点 [[11]](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/)。
- **49 分钟恢复 95% 网络虽属极快响应，但对依赖人工观察与慢速 DNS 切流的客户，逃逸窗口恰好与恢复窗口迎头相撞**：Fastly 监测在 1 min 内（09:48 UTC）发现异常，10:27 UTC（T+40 min）锁定并禁用触发配置，10:36 UTC 启动恢复并在 49 min 内恢复 95% 网络 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。GOV.UK 一手复盘显示，团队 T+4 min 发现故障、按预案观察 15 min 后启动次级 CDN 切流、30 min 内完成 DNS 部署开始导流（累计恰好 49 min）——切流刚起量，主 CDN 便已开始恢复 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)。单 CDN 站点的 49 min 中断一次就会吃掉全年 99.99% 错误预算的 79.2% 至 93.2%。
- **恢复期 119 分钟长尾与 14 至 50 倍冷缓存回源放大，说明「逃离故障 CDN」与「回到恢复后的 CDN」同样暗藏二次雪崩风险**：Fastly 直到 12:35 UTC（总耗时 168 min）才宣告事故全面缓解 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)，当日状态页亦提示客户缓存重填期间将面临偏低命中率与更高源站负载。按 GOV.UK 披露的 93% 稳态缓存命中率测算 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)，直切源站叠加 1.5× 重试积压将带来 21.43× 瞬时回源；对 98% 命中率站点更可放大至 75.0×。唯有保持温热双活多 CDN，叠加 POP 内 Clustering、Origin Shielding 请求折叠 [[13]](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/clustering-in-vcl/) [[14]](https://www.fastly.com/documentation/guides/concepts/shielding/) 与 `stale-if-error` [[15]](https://datatracker.ietf.org/doc/html/rfc5861)，才能将切流冲击压回 2.14× 至 7.5× 的安全区间。

| 档案维度 | 核心事实与一手口径 |
|---|---|
| 发生日期与 UTC 窗口 | 2021-05-12 部署引入潜伏缺陷（潜伏 27 天）；2021-06-08 09:47 UTC 触发、09:48 监测发现、09:58 发状态页、10:27 定位配置、10:36 启动恢复（49 min 内 95% 正常）、11:00 多数恢复、12:35 全面缓解（168 min）、12:44 状态页关闭、17:25 启动永久修复部署 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage) |
| 影响范围 | 85% Fastly 全球网络返回错误（主要为 HTTP 503）；Kentik 测得 Fastly 出口流量暴跌 75%（09:49–10:39 UTC） [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)；波及 GOV.UK、Reddit、The New York Times、CNN、BBC、The Guardian、Amazon、Twitch、Pinterest、Spotify、GitHub 静态资源与 PyPI 等 |
| 跨越基础设施层 | Edge（Anycast / 共享 Varnish 缓存 / Origin Shield） → Platform（05-12 发布 QA 盲区 / 秒级全球分发） → Runtime（VCL 编译与多租户共享进程） → Control（客户配置无灰度 / 客户侧 DNS 观察窗与 TTL 滞后） |
| 直接触发源 | 单个客户于 2021-06-08 09:47 UTC 推送一条完全有效的配置变更，命中 05-12 软件部署潜伏边界缺陷 |
| 核心放大器 | 全球秒级配置推送 + 多租户共享运行时缺少细胞分片与沙箱隔离 + 头部 CDN 市场高度集中 |
| 恢复瓶颈 | 海量配置中定位单一触发配置耗去 40 min；缓存重填与源站负载拉出 119 min 长尾；客户侧观察窗叠加 DNS 传播错失 49 min 窗口 |
| 一手复盘与观测 | Fastly 官方复盘 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)；GOV.UK 官方报告 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)；Kentik 公网观测 [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)；APNIC 技术评析 [[3]](https://blog.apnic.net/2021/06/09/no-the-internet-was-not-down/) [[11]](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

一条没有语法错误、完全通过校验的单客户配置，为何能在几秒内令全球 85% 的边缘节点齐齐吐出 `503 Service Unavailable`？拆开 2021 年 6 月 8 日之前的 Fastly 架构就会看到，那些平时构成核心竞争力的可编程速度、护源效率与秒级同步，在底层悄悄叠出了三条互为放大器的结构性共因。

### 1.1 Varnish 原生编译、二级护源拓扑与「即时全球推送」体系

自 2011 年上线起，Fastly 便将「即时（instant）」作为区别于传统 CDN 的核心信条：把原本需要数小时才能生效的配置发布、缓存刷新与日志回传压缩到秒级乃至毫秒级 [[8]](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease)。这套可编程边缘平台建立在四大工程支柱之上：

1. **深度定制的 Varnish 引擎与 VCL 原生编译**：Fastly 边缘数据面源自开源 Varnish Cache 并对 Varnish Configuration Language（VCL）做了大量专有扩展，支持地理路由、边缘限流、安全防护、实时日志流与集群控制 [[11]](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/) [[7]](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/about-fastly-vcl/)。依据 Varnish 官方文档，VCL 并非由脚本解释器逐行运行，而是由管理进程翻译为 C 源代码、交由系统 C 编译器编为原生共享对象（`.so`），随后动态加载进缓存服务进程内部，在请求状态机各钩子（`vcl_recv`、`vcl_hash`、`vcl_hit`、`vcl_miss`、`vcl_fetch`、`vcl_deliver`、`vcl_error` 等）上以接近零解释开销执行 [[16]](https://www.varnish.org/docs/users-guide/vcl.html)。客户可通过控制台与 API 生成 VCL，也可注入 VCL 片段或上传包含 `#FASTLY` 占位宏的自定义 VCL [[7]](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/about-fastly-vcl/)。
2. **POP 内 Clustering 与跨 POP Origin Shielding 两级护源**：公网入口经 BGP Anycast（RFC 4786 [[5]](https://datatracker.ietf.org/doc/html/rfc4786)）将用户就近导入各互联枢纽的边缘 POP。在单 POP 内部，Fastly 默认对 `GET`/`HEAD` 请求启用 Clustering：接入流量的 Delivery 节点按缓存键一致性哈希将请求转发至 POP 内指定 Fetch 节点统一回源与缓存，消除副本重复并在单 POP 内实现并发请求折叠 [[13]](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/clustering-in-vcl/)。在 POP 之间，客户可指定邻近源站的 POP 充当 Origin Shield，将全球边缘未命中请求二次汇聚折叠后再触达源站——按照 Fastly 文档，开启护源后同一请求通常在边缘 POP 与 Shield POP 各执行一次 VCL [[14]](https://www.fastly.com/documentation/guides/concepts/shielding/)。
3. **不可变版本锁与秒级全球配置分发控制面**：为支撑客户接入 Terraform 与 CI/CD 持续交付，Fastly 将服务配置设计为不可变版本序列（草稿 → 校验 → 激活 → 锁定）。新版本激活后，控制面在数秒至数十秒内同步至全球边缘机队并锁定旧版以支持秒级回滚 [[8]](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease)。配套的即时清除（Instant Purge）同样支持按 URL、Surrogate Key 或全量快速失效，并提供 Soft Purge 标记过期而非立即删空以配合 `stale-while-revalidate` 保护源站 [[17]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/getting-started-with-purging/) [[15]](https://datatracker.ietf.org/doc/html/rfc5861)。
4. **演进中的 WebAssembly 沙箱路线（Compute@Edge）**：2019 年 Fastly 开源原生 WebAssembly AOT 编译器与运行时 Lucet，实现低于 50 微秒的实例化延迟与几 KB 内存开销，可在单进程内并发运行数万个独立请求沙箱 [[10]](https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime)。但至 2021 年 6 月，承载全球大站绝对主流交付流量的仍是共享 Varnish/VCL 数据面，而非全面迁移后的 Compute@Edge [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。

![全球边缘共享单一 VCL 运行时机队，令单客户有效配置获得全域爆炸半径](assets/03-fastly-2021-edge-503/fig-01.svg)

平时这套体系兼顾极低首字节延迟与秒级运维响应，但在软件升级、客户配置与全球分发交汇处，三条隐性脆弱点早已埋下。

### 1.2 潜伏脆弱点一：高维配置状态空间下的潜伏代码与 QA 盲区

凡是允许租户以类编程语言（VCL）自由组合数十种边缘特性（集群、护源、条件重写、自定义头、缓存键变换与重启）的运行时，其合法输入空间必然呈组合爆炸 [[7]](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/about-fastly-vcl/)。Fastly 于 2021 年 5 月 12 日开始向全球边缘节点推送一次软件更新，其中潜藏了一个常规软件 QA 与自动化测试未能检出的边界缺陷 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。

这类潜伏缺陷极具欺骗性：部署后的整整 27 天里，全球成千上万项客户服务平稳运转，每天都有海量配置激活通过校验，却始终未同时满足触发该缺陷的特定配置与运行上下文。正如 Google SRE 著作《Testing for Reliability》指出的，离线单测、集成测试与短窗金丝雀难以覆盖极低先验概率的高维组合态 [[2]](https://sre.google/sre-book/testing-reliability/)。近四周的「风平浪静」让含缺陷代码顺利覆盖至全网绝大部分节点，在 6 月 8 日清晨前完成了全域装药 [[11]](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/)。

### 1.3 潜伏脆弱点二：多租户共享边缘进程与无灰度秒推的耦合

倘若缺陷只令「触发它的那一位客户」报错，事故便只停留在单租户级别。真正把单客户变更放大为 85% 全网中断的，是运行时隔离平面与配置控制面同时缺少爆炸半径上限：

1. **多租户共享底层边缘进程池**：大批客户的 VCL 编译产物与路由逻辑运行在同一套全球 Varnish 运行时机队之上，缺少类似 AWS Shuffle Sharding 那样的组合细胞硬隔离（将租户分散至互不完全重叠的逻辑细胞子集 [[9]](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding)），也未普遍运行在请求级内存隔离的 WebAssembly 沙箱内 [[10]](https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime)。一旦单客户合法配置命中共享引擎的致命边界，同一物理机队上托管的其余所有客户随之陷入 503 连带受波及 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。
2. **「秒级全网同步」对客户配置缺少分波灰度与自动熔断**：工程团队通常会对平台二进制发布实施分批波次推进，却容易将「通过语法校验的客户配置」视作低危租户数据而放行至全局秒推通道 [[8]](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease) [[18]](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)。当「27 天前推完的潜伏代码」遇上「当下秒推的合法配置」构成二元引信时，无灰度秒推在几秒内就把引信送达全球 POP，连让监控拦截在首个金丝雀机房的物理时间窗都不复存在。Fastly 直到 2025 年 1 月才推出免改域名的原生 Staging Environment [[8]](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease)，从侧面印证了 2021 年变更前隔离验证防线的历史空白。

### 1.4 潜伏脆弱点三：行业单 CDN 集中度、高缓存护源依赖与慢速逃逸

在客户侧与互联网生态层，同样潜伏着结构性脆弱点。APNIC 首席科学家 Geoff Huston 指出，受规模经济驱动，全球主流在线服务高度集中在七大核心 CDN 厂商（Fastly、Akamai、CloudFront、Google Cloud、Azure、Cloudflare 与 Limelight）手中，令互不隶属的政府门户、新闻媒体、电商与开源软件仓库在底层共命运（fate-sharing） [[11]](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/)。

更关键的是，高流量站点依赖 CDN 绝不止于「加速」，而是把它当作核心容量护盾。以 GOV.UK 一手数据为例，其日常约 93% 的请求直接由 CDN 缓存命中返回，仅约 7% 穿透至源站 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)。众多单 CDN 站点缺乏自动化多 CDN 调度与低 TTL 预设，即便建有降级冷备 CDN，面对小时级全局中断也陷入两难：切早了怕主 CDN 闪断恢复反而徒增功能降级，切晚了或直切冷源站又要面对十倍乃至数十倍的回源洪峰 [[19]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。

---

## 第 2 章 · 逐分钟全栈时间线

以下时间线严格区分一手观测与机制推演：全部精确 UTC 时刻直接引自 Fastly 官方事故复盘 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage) 与 Kentik 公网遥测 [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)；客户侧应急节奏直接引自 GOV.UK 官方报告给出的相对分钟刻度 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)；未公开分钟级细节的内部排查与缓存重填过程一律标注「相对窗口 / 机制推演」，不编造假时间戳。

![09:47 潜伏缺陷被单客户配置引爆，49 分钟恢复 95% 后仍耗两小时消化长尾](assets/03-fastly-2021-edge-503/fig-02.svg)

### 2.1 潜伏与引爆阶段（2021-05-12 至 2021-06-08 09:58 UTC）

- **2021-05-12（一手记录：Fastly）**：启动一次例行边缘软件部署，意外引入仅在特定客户配置与特定运行条件同时满足时触发的潜伏缺陷 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。此后 27 天全网静默运行，未现异常告警。
- **2021-06-08 09:47 UTC（一手记录：Fastly）**：全球服务中断起始。一名客户在常规操作中推送了一条完全有效的配置变更，命中 5 月 12 日潜伏缺陷的触发条件 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。经全球秒推通道同步后，85% 的 Fastly 网络立即向外返回错误，终端广泛看到 `Error 503 Service Unavailable` 页面 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/) [[4]](https://datatracker.ietf.org/doc/html/rfc9110)。
- **09:48 UTC（一手记录：Fastly）**：T+1 min，Fastly 内部监控即刻捕捉到全局异常并触发应急响应 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。1 分钟的发现耗时证明瓶颈不在告警覆盖，而在全域瞬爆后的隔离定位速度。
- **09:49 UTC（一手观测：Kentik）**：T+2 min，Kentik 全球网络遥测观测到 Fastly 中断起始，流出 Fastly 的全球流量体积暴跌 75%，CNN、The New York Times 与 Reddit 等大站同步断服 [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)。APNIC 次日技术分析明确指出，此刻通往 Fastly 的 IPv4/IPv6 与 BGP Anycast 路由全程正常，路由层仍在将用户流量持续导往在应用层吐出 503 的缓存服务器 [[3]](https://blog.apnic.net/2021/06/09/no-the-internet-was-not-down/)。
- **~09:51 UTC（相对窗口，一手记录：GOV.UK）**：据 GOV.UK 官方复盘「开始 4 分钟后检出」，英国政府数字服务团队发现 `www.gov.uk` 持续返回无法自定义内容的 `Error 503 Service Unavailable`，迅速指定事件指挥官并确认问题位于主 CDN [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)。由于次级备 CDN 仅提供降级体验（搜索与地理定位等动态能力受限），事件指挥官与技术架构负责人依预案决定先观察主 CDN 状态 15 min，避免短时闪断时盲切反而扩大影响。
- **09:58 UTC（一手记录：Fastly & Kentik）**：T+11 min，Fastly 在状态页发布首条公告，确认正在调查 CDN 服务性能影响 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage) [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)。正值欧洲上午高峰与美东清晨，The Guardian、BBC、Financial Times、Twitch、Pinterest、Spotify 以及 GitHub 静态资源与 PyPI 等站点均陷入不可用或资源加载残缺 [[3]](https://blog.apnic.net/2021/06/09/no-the-internet-was-not-down/) [[11]](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/)。

### 2.2 根因排查、客户切流与止血阶段（09:58–10:39 UTC）

- **09:58–10:27 UTC（相对窗口 / 机制推演，锚定 Fastly 官方结论）**：在近半小时密集排障中，Fastly 工程团队面临典型的「时间错位陷阱」——近期并无正在铺开的平台二进制升级（含缺陷版本早在 27 天前发布完毕），而 09:47 UTC 的触发配置本身完全合规 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。团队需要在海量实时客户变更与 85% 报错 POP 的堆栈特征间做交叉归因，才最终揪出那条触发潜伏路径的特定客户配置。
- **~10:06 UTC（相对窗口，一手记录：GOV.UK）**：检出后满 15 min（累计约 T+19 min），主 CDN 状态毫无好转，GOV.UK 正式决策向次级备 CDN 切流，并执行预先代码化的 DNS 记录更新流程 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)。受 DNS 部署与递归缓存 TTL 传播制约（RFC 1034 [[20]](https://datatracker.ietf.org/doc/html/rfc1034)），这次切流将在随后 30 min 内逐步生效。
- **10:27 UTC（一手记录：Fastly）**：T+40 min，Fastly 工程团队锁定引发全球报错的客户配置，随即对其实施隔离与禁用 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。
- **10:36 UTC（一手记录：Fastly）**：T+49 min，受影响服务开始恢复；Fastly 确认在事故发生后 49 分钟内，95% 的全球网络已恢复正常运转 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。几乎就在同一分钟（累计约 T+49 min），GOV.UK 的 DNS 切流刚刚部署完成、流量刚开始导入备 CDN，团队便观察到主 CDN 呈现恢复迹象；经数分钟确认企稳后，GOV.UK 选择切回功能完整的主 CDN 并持续监控一小时后关闭事件 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)。
- **10:39 UTC（一手观测：Kentik）**：T+52 min，Kentik 公网流量曲线确认 Fastly 出口流量自此刻起明显回升，从第三方视角印证了 10:36 UTC 恢复节点 [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)。

### 2.3 缓存重填长尾、全面缓解与永久修复（11:00–17:25+ UTC）

- **11:00 UTC（一手记录：Fastly）**：T+73 min（1 h 13 min），绝大多数受影响服务恢复正常交付 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。但边缘缓存经历近一小时中断后进入冷态或部分失效态，叠加用户重新加载与浏览器补拉静态资源，大批客户源站迎来回源负载爬升与偏低缓存命中率（符合 RFC 9111 缓存失效重填行为 [[21]](https://datatracker.ietf.org/doc/html/rfc9111)）。
- **12:35 UTC（一手记录：Fastly）**：T+168 min（2 h 48 min），Fastly 宣布事故全面缓解（Incident mitigated） [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。从 10:36 UTC 开始恢复到 12:35 UTC 彻底稳态，长尾消化耗时达 119 min，超过核心断服时长（49 min）的两倍。
- **12:44 UTC（一手记录：Fastly）**：T+177 min（2 h 57 min），状态页事件正式标记为已解决。
- **17:25 UTC（一手记录：Fastly）**：T+458 min（7 h 38 min），永久代码修复补丁开始向全球网络滚动部署，彻底封堵 5 月 12 日引入的潜伏路径 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。

| UTC 时刻 | 相对耗时 | 观测层 | 事实记录 | 证据来源 |
|---|---|---|---|---|
| 2021-05-12 | T-27 d | Platform / Runtime | 部署软件更新，引入仅在特定配置与条件下激活的潜伏缺陷 | 一手复盘（Fastly） |
| 2021-06-08 09:47 | T+0 min | Control / Edge | 单客户推送有效配置触发潜伏缺陷，85% Fastly 网络返回 503 | 一手复盘（Fastly） [[1]](https://www.fastly.com/blog/summary-of-june-8-outage) |
| 09:48 | T+1 min | Observability | Fastly 内部监控 1 分钟内检出全球中断 | 一手复盘（Fastly） |
| 09:49 | T+2 min | Network / Telemetry | Kentik 测得 Fastly 流量暴跌 75%；底层 IP/BGP 路由正常 | 一手观测（Kentik / APNIC） [[6]](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/) [[3]](https://blog.apnic.net/2021/06/09/no-the-internet-was-not-down/) |
| ~09:51 | T+4 min | Customer | GOV.UK 发现 503 中断，确认系主 CDN 问题并启动 15 min 观察窗 | 一手复盘（GOV.UK） [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/) |
| 09:58 | T+11 min | Comms | Fastly 状态页发首条公告，确认调查 CDN 性能影响 | 一手复盘（Fastly / Kentik） |
| ~10:06 | T+19 min | Customer | 观察 15 min 无改善，GOV.UK 执行备 CDN DNS 切流（耗时 30 min） | 一手复盘（GOV.UK） |
| 10:27 | T+40 min | Control / Ops | Fastly 工程团队定位触发配置并予以禁用隔离 | 一手复盘（Fastly） |
| 10:36 | T+49 min | Edge / Customer | 受影响服务开始恢复，49 min 内 95% 网络正常；GOV.UK 刚起量撞上主 CDN 恢复 | 一手复盘（Fastly / GOV.UK） |
| 10:39 | T+52 min | Network / Telemetry | Kentik 观测到 Fastly 出口流量曲线开始回升 | 一手观测（Kentik） |
| 11:00 | T+73 min | Edge | 绝大多数服务恢复，进入缓存重填与源站负载消化长尾 | 一手复盘（Fastly） |
| 12:35 / 12:44 | T+168 / 177 min | Edge / Comms | 12:35 事故全面缓解（长尾 119 min），12:44 状态页关闭 | 一手复盘（Fastly） |
| 17:25 | T+458 min | Platform / Release | 永久软件缺陷修复补丁启动全网滚动部署 | 一手复盘（Fastly） |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

本章拆解让单条合法配置演变为全球 503 中断的三组跨层机理，并结合独立复算脚本 `calc/03.py` 给出定量边界（凡非一手复盘披露的参数一律明标「示意」）。

![潜伏代码、有效配置与共享运行时三者交汇，把局部边界缺陷放大为全域 503](assets/03-fastly-2021-edge-503/fig-03.svg)

### 3.1 机理一：27 天潜伏缺陷的概率陷阱与多租户共享爆炸半径

为什么足以击穿 85% 全球网络的缺陷能穿透 5 月 12 日前全部 QA，并在生产机队安稳潜伏 27 天？根源在于「小样本离线测试」与「全网海量连续配置激活」之间的泊松概率鸿沟。

设单次有效客户配置激活命中该稀有边界条件的概率为 $`p`$，全网日均有效配置激活次数为 $`\Lambda`$。离线 QA 覆盖 $`M_{\text{qa}}`$ 套多样化配置样本时，检出概率仅为：

$$P_{\text{detect}} = 1 - (1 - p)^{M_{\text{qa}}} \approx 1 - e^{-p M_{\text{qa}}}$$

而潜伏版本覆盖生产机队并运行 $`T`$ 天（累计 $`N = \Lambda T`$ 次客户配置激活）后，全网至少触发一次的累积概率服从指数分布：

$$P_{\text{trigger}}(T) = 1 - e^{-\Lambda p T}$$

用 `calc/03.py` 代入示意参数（日均有效配置激活 $`\Lambda = 5{,}000/\text{d}`$，稀有边界命中率 $`p = 10^{-5}`$，日触发率 $`\lambda = 0.05/\text{d}`$，离线测试套件 $`M_{\text{qa}} = 500`$ 套），结果清晰暴露出常规发布校验的统计盲区：

- **离线 QA 几乎必然漏检**：500 套配置测试的检出概率仅 0.499%，漏检概率高达 99.501% [[2]](https://sre.google/sre-book/testing-reliability/)。
- **24 小时金丝雀极易给出虚假绿灯**：在生产上观察 1 天（5,000 次激活），触发概率仅 4.88%（超 95% 概率放行）；观察 3 天仅 13.93%，7 天也只有 29.53%。
- **潜伏 27 天后触发成为必然大概率事件**：运行至本次实发窗口 $`T = 27`$ 天（累计 135,000 次激活），累积触发概率跃升至 74.08%（期望等待时间 $`E[T] = 20.0`$ 天，中位触发时间 $`T_{50} = 13.86`$ 天）；拖延至 60 天更将达到 95.02%。

| 阶段 / 观察窗（示意 $`\Lambda=5{,}000/\text{d}`$，$`p=10^{-5}`$） | 累计配置激活次数 | 累计触发概率 $`P(T)`$ | 工程含义 |
|---|---|---|---|
| 离线 QA 套件（500 套配置） | 500 | 0.499% | 99.501% 概率漏检，常规回归难以触达 |
| 生产金丝雀观察 1 天 | 5,000 | 4.88% | 95.12% 概率绿灯放行，易误判发布安全 |
| 全网运行第 7 天 | 35,000 | 29.53% | 潜伏风险累积，但发布盯防窗口早已撤除 |
| 全网运行第 14 天 | 70,000 | 50.34% | 跨过中位触发时间（13.86 天） |
| 全网运行第 27 天（本次实发锚点） | 135,000 | 74.08% | 触发成为大概率事件，且与 05-12 变更脱节难归因 |
| 全网运行第 60 天 | 300,000 | 95.02% | 几乎必然在某个业务高峰爆发 |

潜伏缺陷必然在某一天被某位客户触发，但真正决定影响尺度的是运行时隔离边界。在共享 Varnish 进程机队中，单客户触发直接牵连全网 85% POP [[1]](https://www.fastly.com/blog/summary-of-june-8-outage) [[16]](https://www.varnish.org/docs/users-guide/vcl.html)。若引入 AWS Builders' Library 提出的 Shuffle Sharding 组合隔离模型 [[9]](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding)，把全球边缘逻辑拆分为 $`K`$ 个独立故障域细胞，每客户仅分配 $`k`$ 个细胞，共形成 $`\binom{K}{k}`$ 个虚拟分片：单租户触发的异常配置至多波及 $`k/K`$ 的边缘容量，与任意另一家客户完全重叠的概率仅 $`1/\binom{K}{k}`$。

| 多租户隔离架构 | 独立细胞数 $`K`$ | 每租户细胞 $`k`$ | 虚拟分片组合数 $`\binom{K}{k}`$ | 单租户最大爆炸半径 | 与任意他客完全重叠概率 |
|---|---|---|---|---|---|
| 共享全网机队（2021 实况基线） | 1 | 1 | 1 | 85.00%（一手实测） | 100.0% |
| Shuffle Sharding（16 细胞选 2） | 16 | 2 | 120 | 12.50% | 0.83333% |
| Shuffle Sharding（32 细胞选 2） | 32 | 2 | 496 | 6.25% | 0.20161% |
| Shuffle Sharding（64 细胞选 4） | 64 | 4 | 635,376 | 6.25% | 0.00016% |

只需划分为 32 个逻辑细胞并按 $`k=2`$ 分配，单客户最大爆炸半径便从 85% 骤降至 6.25%（降幅 92.6%），与任意他客完全重叠概率仅 0.20%。再叠加 Fastly 复盘中明确的 WebAssembly / Compute@Edge 每请求内存沙箱（基于 Lucet 实现微秒级启动与独立虚拟地址围栏） [[1]](https://www.fastly.com/blog/summary-of-june-8-outage) [[10]](https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime)，即可在微观层面彻底切断跨租户进程连带受波及。

![四层正向优化叠加为共振链，从 27 天静默潜伏推演至 14 至 50 倍冷回源冲击](assets/03-fastly-2021-edge-503/fig-04.svg)

### 3.2 机理二：单 CDN 85% 爆炸半径 vs 多 CDN DNS/BGP 逃逸切换窗口

从客户侧视角看，面对头部 CDN 49 分钟内恢复 95% 网络的抢修节奏，常规主备人工切换预案往往跑不赢主 CDN 自身的恢复时钟。GOV.UK 一手复盘给出了极具代表性的实战算术 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)：

$$t_{\text{failover}} = t_{\text{detect}} + t_{\text{hold}} + t_{\text{dns\_exec}} = 4\text{ min} + 15\text{ min} + 30\text{ min} = 49\text{ min}$$

以全年 99.99% 可用性 SLO 错误预算（52.56 min/年）和 99.95% 预算（262.80 min/年）为标尺，在 `calc/03.py` 中对 49 min 核心窗口内的有效错误率积分，计算等效全损分钟数：

$$T_{\text{eq}} = \int_{0}^{T_{\text{out}}} w_{\text{fastly}}(t) \cdot e_{\text{fastly}} \, dt = \left(t_{\text{pre}} + \frac{1}{2} t_{\text{drain}}\right) \cdot w_{0} \cdot e_{\text{fastly}}$$

其中 $`T_{\text{out}} = 49\text{ min}`$，$`e_{\text{fastly}} = 0.85`$（若站点完全落在受损 POP 则取 1.00），$`w_0`$ 为事发时分配给 Fastly 的流量权重，$`t_{\text{pre}}`$ 为切流生效前的暴露时间，$`t_{\text{drain}}`$ 为线性排空阶段。实跑对比六类架构：

| 客户侧边缘容灾架构 | 有效暴露窗 | 等效全损分钟 $`T_{\text{eq}}`$ | 消耗全年 99.99% 预算（52.56 min） | 消耗全年 99.95% 预算（262.80 min） | 相比单 CDN（85%）降损幅度 |
|---|---|---|---|---|---|
| 单 CDN（站点全落入受损 POP 区域） | 49.00 min | 49.00 min | 93.2% | 18.6% | — |
| 单 CDN（按全网 85% 报错面加权） | 49.00 min | 41.65 min | 79.2% | 15.8% | 基线 0.0% |
| 主备双 CDN 人工观察切流（GOV.UK 4+15+30 min） | 49.00 min | 41.65 min | 79.2% | 15.8% | +0.0%（撞上主 CDN 恢复） |
| 主备双 CDN 自动 DNS 逃逸（示意：检测 2m + 切 2m + 排空 2m） | 5.00 min | 4.25 min | 8.1% | 1.6% | +89.8% |
| 双活多 CDN（示意：50/50 权重 + 检测切流 2m + 排空 2m） | 3.00 min | 1.27 min | 2.4% | 0.5% | +96.9% |
| 端侧多域名容灾 / BGP Anycast 秒级逃逸（示意：50/50 + 1 min 收敛） | 1.00 min | 0.42 min | 0.8% | 0.2% | +99.0% |

进一步结合 RFC 1034 递归解析缓存语义 [[20]](https://datatracker.ietf.org/doc/html/rfc1034)，权威 DNS 改写记录后，遵循标准的递归解析器按剩余 TTL 均匀排空，而公网中部分粘性 ISP 解析器会忽略过短 TTL 并强制下限（示意设 10% 解析器下限为 300 s）。`calc/03.py` 算出的 DNS 排空尾长如下：

| 权威 DNS 配置 TTL | 90% 流量切离耗时 | 95% 流量切离耗时 | 粘性解析器全量排空上限（示意 10% 下限 300 s） |
|---|---|---|---|
| 30 s | 30 s | 150 s（2.50 min） | 300 s |
| 60 s | 59 s | 150 s（2.50 min） | 300 s |
| 300 s | 270 s | 286 s（4.77 min） | 300 s |
| 1,800 s（30 min） | 1,620 s | 1,711 s（28.52 min） | 1,800 s |
| 3,600 s（60 min） | 3,240 s | 3,421 s（57.02 min） | 3,600 s |

当调度域名 TTL 设在 1,800 s 或 3,600 s 时，即便控制面瞬间完成改写，95% 流量逃离仍需 28.52 min 至 57.02 min，根本来不及救场；将 TTL 压至 60 s（再降至 30 s 因粘性 ISP 下限令 95% 切离仍为 150 s，收益递减）并配合自动化探测摘流，才能在 4–6 min 内完成逃逸，把等效损失压至 4.25 min（单主备）或 1.27 min（50/50 双活）。

### 3.3 机理三：切流逃逸与长尾恢复期的瞬时源站回源放大

逃离故障 CDN 或等待主 CDN 恢复，都会立刻撞上第二道物理约束：源站冷缓存回源冲击。Fastly 在 10:36 UTC 恢复启动后又耗时 119 min（至 12:35 UTC）才宣告全面缓解 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)，当日状态页同时提醒客户恢复期会出现缓存命中率偏低与源站负载升高。设稳态命中率为 $`H_0`$，切流或冷恢复瞬间的有效命中率为 $`H_{\text{eff}}`$，叠加近一小时中断后的用户刷新与静态资产补拉积压倍率 $`B`$（示意取 1.5），则源站瞬时回源放大倍率为：

$$A_{\text{origin}} = B \cdot \frac{1 - H_{\text{eff}}}{1 - H_0}$$

以 GOV.UK 一手披露的 $`H_0 = 93\%`$ 为锚点 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)，延伸至 95%、98% 与 99% 三类示意画像，`calc/03.py` 给出定量对比：

| 业务缓存画像 | 稳态回源占比 $`1-H_0`$ | 直切冷源站（纯冷 / 含 1.5× 积压） | 切冷备 CDN（示意 $`H=20\%`$，纯 / 含积压） | 切温热备 CDN（示意 $`H=80\%`$，纯 / 含积压） | 温热备 CDN + Shield + stale-if-error（示意 $`H=90\%`$，含积压） |
|---|---|---|---|---|---|
| GOV.UK 一手基线（$`H_0 = 93\%`$） | 7.0% | 14.29× / 21.43× | 11.43× / 17.14× | 2.86× / 4.29× | 2.14× |
| 典型内容与电商站点（示意 $`H_0 = 95\%`$） | 5.0% | 20.00× / 30.00× | 16.00× / 24.00× | 4.00× / 6.00× | 3.00× |
| 高静态占比新闻媒体（示意 $`H_0 = 98\%`$） | 2.0% | 50.00× / 75.00× | 40.00× / 60.00× | 10.00× / 15.00× | 7.50× |
| 软件包仓库与静态资产（示意 $`H_0 = 99\%`$） | 1.0% | 100.00× / 150.00× | 80.00× / 120.00× | 20.00× / 30.00× | 15.00× |

这组数字揭示了两项硬约束：

1. **高命中率站点直切源站极易触发二次雪崩**：对 93% 命中率站点，直切源站含积压达 21.43×；对 98% 新闻站点与 99% 软件包仓库，瞬时冲击高达 75.0× 至 150.0×，远超常规源站容量余量，极易刚逃出 CDN 503 就把源站打成 502/504。
2. **冷备 CDN 仍不够安全，须靠温热双活 + 多级请求折叠 + `stale-if-error` 护源**：平时 0% 流量的冷备 CDN 在切换初期仍会放大 17.14×（GOV.UK 画像）至 60.0×（98% 站点），且对热点首页与核心静态资源会爆发全球 POP 并发未命中惊群。按 Fastly Clustering 与 Shielding 机制建立热点键折叠模型（示意 60 座边缘 POP 同时对同一热门对象产生 100 个并发未命中，原始回源 6,000 次） [[13]](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/clustering-in-vcl/) [[14]](https://www.fastly.com/documentation/guides/concepts/shielding/)：
   - 开启 POP 内 Clustering（Delivery → Fetch 一致性哈希折叠）：压至 60 次回源（降幅 100×）；
   - 再叠加双活 Origin Shielding 二次折叠：到达源站的瞬时热键并发压缩至 2 次（累计压缩 3,000×）；
   - 配合备 CDN 常态承载 5%–50% 温热流量预热热键，并按 RFC 5861 启用 `stale-if-error` 允许边缘在源站高压时以陈旧副本备用保护 [[15]](https://datatracker.ietf.org/doc/html/rfc5861)，即可将 GOV.UK 级站点的切流冲击压回 2.14×，安全落入常规扩容余量内。

---

## 第 4 章 · 反事实推演

反事实推演旨在回到四个关键时间锚点，检验「若提前落地某项防线，级联链条将在哪一层截断、需付出什么长期代价、又会引入哪些新失效模式」。以下结论均基于前文机理与 `calc/03.py` 定量模型，属假设推演。

![在发布校验、隔离单元与自动切流四处布防，可将全域瘫痪压至局部可逆波动](assets/03-fastly-2021-edge-503/fig-05.svg)

### 4.1 锚点一（T-27d · 2021-05-12 发布前）：配置模糊测试与生产影子回放

- **假设改造（What-If）**：在 5 月 12 日软件部署进入生产前，对脱敏后的海量真实客户 VCL 语料执行生产影子流量回放，并对 VCL 语法树、指令组合与运行时状态机执行持续性模糊测试与变异测试 [[22]](https://sre.google/sre-book/release-engineering/) [[2]](https://sre.google/sre-book/testing-reliability/)。
- **截断层级与预期结果（推演）**：截断 Platform / QA 层。突破 500 套常规测试仅 0.499% 检出率的天花板，将潜伏缺陷在进入全球机队前暴露于隔离环境。
- **工程代价**：需长期维护与生产同构的影子集群、脱敏配置语料库及高算力模糊测试流水线，显著拉长发布前回归验证时长 [[18]](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)。
- **引入的新失效模式**：存量配置影子回放无法 100% 覆盖 27 天后客户新写入的未知组合。若团队因重投入影子测试而松懈运行时隔离与灰度保护机制，反而会放大零日边界态命中后的后果。

### 4.2 锚点二（T-0 · 架构层）：Shuffle Sharding 细胞化与请求级 Wasm 沙箱

- **假设改造（What-If）**：即便潜伏缺陷依然漏网并在 09:47 UTC 触发，全球边缘机队已预先划分为 32 个逻辑独立细胞并采用 Shuffle Sharding 为每客户分配 2 细胞 [[9]](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding)，同时将客户可编程扩展迁入基于 WebAssembly 的每请求内存沙箱 [[10]](https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime)。
- **截断层级与预期结果（推演）**：截断 Runtime 层。按 `calc/03.py` 算出的组合边界，单客户最大爆炸半径由 85% 骤降至 6.25%（降幅 92.6%），与任意他客完全重叠概率仅 0.20%；若叠加请求级 Wasm 沙箱，故障甚至可被锁死在单个租户服务内部。
- **工程代价**：细胞化切碎共享缓存池导致长尾命中率微降，增加容量碎片与调度编排复杂度；由经典 VCL 向 Wasm 迁移需长期维护双栈并改写存量客户脚本。
- **引入的新失效模式**：单细胞绝对容量池变小，若缺少跨细胞弹性溢出保护，单一大客户突发流量峰或 DDoS 在小细胞内更容易先触达过载阈值。

### 4.3 锚点三（T+0 · 09:47 UTC 触发瞬间）：客户配置分波灰度与自动回滚

- **假设改造（What-If）**：将客户可执行配置激活纳入与平台二进制同等级的渐进交付控制器——按 1% 金丝雀 POP → 10% 区域波次 → 100% 推进，边缘监测捕捉到跨租户 5xx 突增即自动中止并回滚（参照 AWS 无人工干预渐进部署范式 [[18]](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)）。
- **截断层级与预期结果（推演）**：截断 Control 层。Fastly 监控在 09:48 UTC（T+1 min）已捕获异常 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)；若 09:47 UTC 的触发配置仅落入 1% 金丝雀 POP，09:48 UTC 即可在 1% 范围内拦截并自动回退该批变更，省去 40 min 人工定位耗时，将全球中断压缩为局部一两分钟的可逆波动。
- **工程代价**：挑战 Fastly 自 2011 年起「秒级全球配置生效」的产品承诺 [[8]](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease)。需把纯数据策略（即时清除、封禁名单）与改变可执行 VCL 路径的版本激活拆道，仅前者保留全球秒推。
- **引入的新失效模式**：自动回滚误判。若边缘未严格区分「平台进程级 503」与「客户自家源站返回的 502/503」，可能误把客户紧急上线的限流保护规则自动撤销，制造人机对抗。

### 4.4 锚点四（T+4 min · 客户侧应急）：温热双活多 CDN 与自动短 TTL 逃逸

- **假设改造（What-If）**：客户遵循静态稳定性原则 [[19]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)，日常以 50/50（或 90/10）向两家独立 CDN 分发真实流量，调度域名设 60 s TTL，由第三方全球合成拨测驱动 2–4 min 自动摘流，并在双 CDN 同步开启 Origin Shield 与 `stale-if-error` [[14]](https://www.fastly.com/documentation/guides/concepts/shielding/) [[15]](https://datatracker.ietf.org/doc/html/rfc5861)。
- **截断层级与预期结果（推演）**：截断客户 Edge 接入层。49 min 核心窗口内等效全损由 41.65 min 压至 1.27 min（全年 99.99% 预算仅耗 2.4%，降损 96.9%），GOV.UK 级站点切流回源放大从直切的 21.43× 压回 2.14×。
- **工程代价**：双家 CDN 采购摊薄单家带宽阶梯折扣，须借助 IaC 抽象出跨厂商通用配置层并放弃部分单家专有 VCL 语法糖，同时投入常态演练维护成本。
- **引入的新失效模式**：双 CDN 长期配置漂移（缓存键、`Vary` 或安全规则不一致）可能在切流瞬间暴露异常；过于敏感的自动探活还可能引起双 CDN 高频来回震荡，破坏边缘缓存局部性。

---

## 第 5 章 · 回归 SRE 正传的工程落点

本书专注事故全景还原与跨层量化推演，不抄录值班 Runbook。下表与分节将 PM-03 暴露的每一层脆弱点精确映射回 12 本 SRE 正传，指明对应排障清单、阈值与设计范式的查阅入口。

![单 CDN 依赖度与源站抗冲击能力，决定多 CDN 逃逸与边缘隔离的工程优先级](assets/03-fastly-2021-edge-503/fig-06.svg)

### 5.1 边缘交付层：多 CDN 编排、护源折叠与常态 POP 疏散演练

- **多 CDN 编排与自动逃逸**：参见 `EDGE-03` [多 CDN 编排与全局流量调度](https://zyaochen.github.io/sre-edge/03-multi-cdn-orchestration/)，详述 60 s TTL 与粘性 ISP 权衡、合成拨测加 RUM 双源判活、防震荡迟滞阈值及跨厂商配置抽象方案。
- **边缘混沌与 POP 疏散演练**：参见 `EDGE-20` [边缘混沌工程与 POP 疏散演练](https://zyaochen.github.io/sre-edge/20-edge-chaos-pop-evacuation-drill/)，直击 GOV.UK「4+15+30 = 49 min」切换慢于主 CDN 恢复的痛点 [[12]](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)，给出常态化 5 min 级自动切流演练与状态页解耦核查清单。
- **多级缓存、Origin Shield 与请求折叠**：参见 `EDGE-05` [多级缓存与源站护盾](https://zyaochen.github.io/sre-edge/05-multi-tier-cache-origin-shield/) 与 `EDGE-07` [请求折叠与缓存惊群防护](https://zyaochen.github.io/sre-edge/07-request-coalescing-thundering-herd/)，落实 POP 内一致性哈希折叠、双活 Origin Shield 与 RFC 5861 `stale-if-error` 护源组合，把高命中率站点切流与恢复期的 21×–150× 冲击压回源站安全线。

### 5.2 平台与运行时层：供应商级疏散与运行时配置隔离

- **云与基础供应商故障疏散**：参见 `PLT-19` [云厂商与基础供应商故障疏散](https://zyaochen.github.io/sre-platform/19-cloud-provider-outage-evacuation/)，回应 APNIC 警示的头部厂商集中度风险 [[11]](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/)，给出按 SLO 错误预算分级的双活投入决策矩阵。
- **运行时配置重载与隔离沙箱**：参见 `RT-18` [运行时配置重载与 SDK 膨胀治理](https://zyaochen.github.io/sre-runtime/18-runtime-config-reload-sdk-bloat/)，结合 Varnish `.so` 动态加载机理 [[16]](https://www.varnish.org/docs/users-guide/vcl.html) 与 WebAssembly 沙箱隔离实践 [[10]](https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime)，详解热重载双缓冲与异常隔离边界。

### 5.3 控制回路与变更治理层：渐进交付、序贯检验与异常配置防护

- **渐进交付控制器**：参见 `CTL-14` [渐进交付控制器与波次推进](https://zyaochen.github.io/sre-control/14-progressive-delivery-controllers/)，覆盖细胞化波次推送、烘烤期设定以及区分平台进程 503 与上游源站 503 的自动回滚状态机 [[18]](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)。
- **金丝雀序贯假设检验**：参见 `CTL-15` [金丝雀分析与序贯假设检验](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/)，量化短窗金丝雀对低概率潜伏缺陷的检出上限，补足多维度异常判别与误报控制 [[2]](https://sre.google/sre-book/testing-reliability/)。
- **配置推送异常配置与规范化变更**：参见 `CTL-13` [配置推送异常配置与全局发布保护机制](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/) 与 `SRE-09` [变更管理与安全发布](https://zyaochen.github.io/sre-runbook/09-change-management/)，固化「动态客户配置与平台代码同级防护」铁律，配套原生 Staging 预演 [[8]](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease)、Shuffle Sharding [[9]](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding) 与自动熔断 [[22]](https://sre.google/sre-book/release-engineering/)。

| 事故暴露的脆弱环节 | 所属基础设施层 | 精确回链 SRE 正传章节 | 核心工程手段 |
|---|---|---|---|
| 05-12 潜伏缺陷穿透 QA 滞留 27 天后被激活 | Platform / Control | `CTL-15` / `SRE-09` | 生产 VCL 脱敏影子回放、配置模糊测试、Native Staging 环境 |
| 单客户有效配置经秒推引爆共享进程致 85% POP 报错 | Runtime / Control | `CTL-13` / `CTL-14` / `RT-18` | Shuffle Sharding 细胞隔离（压至 6.25%）、Wasm 沙箱、配置分波回滚 |
| 客户侧人工观察 15 min + DNS 实施 30 min 撞上恢复窗 | Edge / Platform | `EDGE-03` / `EDGE-20` / `PLT-19` | 50/50 温热双活多 CDN、TTL ≤ 60 s 自动摘流（降损 96.9%）、常态演练 |
| 93%–99% 高命中率站点切流与长尾恢复冲击源站 | Edge / Control | `EDGE-05` / `EDGE-07` | POP 内 Clustering + 双活 Origin Shield（热键压 3,000×）+ `stale-if-error` |

---

## 参考文献

[1] Nick Rockwell, "Summary of June 8 outage", Fastly Blog, 2021-06-08 [https://www.fastly.com/blog/summary-of-june-8-outage](https://www.fastly.com/blog/summary-of-june-8-outage)

[2] Alex Perry and Max Luebbe, "Chapter 17: Testing for Reliability", Site Reliability Engineering (Google SRE Book), O'Reilly [https://sre.google/sre-book/testing-reliability/](https://sre.google/sre-book/testing-reliability/)

[3] George Michaelson, "No, the Internet was not 'down'", APNIC Blog, 2021-06-09 [https://blog.apnic.net/2021/06/09/no-the-internet-was-not-down/](https://blog.apnic.net/2021/06/09/no-the-internet-was-not-down/)

[4] R. Fielding, M. Nottingham, and J. Reschke, "RFC 9110: HTTP Semantics", IETF, 2022 [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[5] J. Abley and K. Lindqvist, "RFC 4786: Operation of Anycast Services", IETF, 2006 [https://datatracker.ietf.org/doc/html/rfc4786](https://datatracker.ietf.org/doc/html/rfc4786)

[6] Doug Madory, "Fastly Outage Knocks Major Websites Offline", Kentik Network Analysis Center, 2021-06-08 [https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/](https://www.kentik.com/analysis/fastly-outage-knocks-major-websites-offline/)

[7] Fastly Documentation, "About Fastly VCL", Fastly Developer Hub [https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/about-fastly-vcl/](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/about-fastly-vcl/)

[8] Simon Wistow, "Introducing Fastly Staging Environment: Test with Confidence, Deploy with Ease", Fastly Blog, 2025-01-27 [https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease](https://www.fastly.com/blog/introducing-fastly-staging-environment-test-with-confidence-deploy-with-ease)

[9] Colm MacCárthaigh, "Workload isolation using shuffle-sharding", The Amazon Builders' Library, 2019-12-05 [https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding](https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding)

[10] Pat Hickey, "Lucet Takes WebAssembly Beyond the Browser (Announcing Lucet)", Fastly Blog, 2019-03-28 [https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime](https://www.fastly.com/blog/announcing-lucet-fastly-native-webassembly-compiler-runtime)

[11] Geoff Huston, "Opinion: CDNs and centrality", APNIC Blog, 2021-07-02 [https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/](https://blog.apnic.net/2021/07/02/opinion-cdns-and-centrality/)

[12] GOV.UK Support Team (Government Digital Service), "Incident report: GOV.UK outage on 8 June 2021", Inside GOV.UK Blog, 2021-06-11 [https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/](https://insidegovuk.blog.gov.uk/2021/06/11/incident-report-gov-uk-outage-on-8-june-2021/)

[13] Fastly Documentation, "Clustering in VCL", Fastly Developer Hub [https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/clustering-in-vcl/](https://www.fastly.com/documentation/guides/full-site-delivery/fastly-vcl/clustering-in-vcl/)

[14] Fastly Documentation, "Shielding", Fastly Developer Hub [https://www.fastly.com/documentation/guides/concepts/shielding/](https://www.fastly.com/documentation/guides/concepts/shielding/)

[15] M. Nottingham, "RFC 5861: HTTP Cache-Control Extensions for Stale Content", IETF, 2010 [https://datatracker.ietf.org/doc/html/rfc5861](https://datatracker.ietf.org/doc/html/rfc5861)

[16] Varnish Cache Project, "Varnish Configuration Language (VCL) — Users Guide", Varnish Cache Documentation [https://www.varnish.org/docs/users-guide/vcl.html](https://www.varnish.org/docs/users-guide/vcl.html)

[17] Fastly Documentation, "Getting started with purging", Fastly Developer Hub [https://www.fastly.com/documentation/guides/full-site-delivery/purging/getting-started-with-purging/](https://www.fastly.com/documentation/guides/full-site-delivery/purging/getting-started-with-purging/)

[18] Clare Liguori, "Automating safe, hands-off deployments", The Amazon Builders' Library, 2020-06-18 [https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments](https://builder.aws.com/content/3ErTKQOTKc5NIw031UePBPxTQ6I/automating-safe-hands-off-deployments)

[19] Becky Weiss and Mike Furr, "Static stability using Availability Zones", The Amazon Builders' Library [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[20] P. Mockapetris, "RFC 1034: Domain Names - Concepts and Facilities", IETF, 1987 [https://datatracker.ietf.org/doc/html/rfc1034](https://datatracker.ietf.org/doc/html/rfc1034)

[21] R. Fielding, M. Nottingham, and J. Reschke, "RFC 9111: HTTP Caching", IETF, 2022 [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[22] Dinah McNutt, "Chapter 8: Release Engineering", Site Reliability Engineering (Google SRE Book), O'Reilly [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

---

上一篇：[PM-02](./02-cloudflare-2019-waf-regex.md) · 下一篇：[PM-04](./04-cloudflare-2022-spine-bgp.md) · [目录](./README.md)
