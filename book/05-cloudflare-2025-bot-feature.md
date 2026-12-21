# PM-05｜控制面与全球路由｜Cloudflare 2025 特征文件翻倍：权限变更、代理恐慌与误判 DDoS

> 2025 年 11 月 18 日，Cloudflare 遭遇自 2019 年以来最严重的全球核心流量中断，历时 5 h 46 min，边缘 HTTP 5xx 峰值逼近每秒 2,900 万次。引爆事故的既非外部攻击，也非路由配置错误，而是一次旨在提升隔离性的 ClickHouse 权限收口变更：它让一条未限定库名的元数据查询返回重复列，令 Bot Management 特征文件翻倍超出 Rust 代理 200 槽硬上限，并在 5 分钟锯齿震荡与状态页巧合离线掩护下将排障团队引入 DDoS 误区。

## 核心结论

这起事故完整展现了现代边缘平台从数据库权限治理到全球数据面崩溃的五层穿透链条。跨越数据存储、控制面、运行时、边缘代理与可观测五个平面，五条核心判断值得固化为架构评审红线：

- **数据库权限显式化属于高敏感接口行为约定变更**：11:05 UTC 滚动部署 ClickHouse `r0` 底层表显式权限，本意是让分布式子查询按初始用户身份运行以收紧资源隔离，却改变了 `system.columns` 的行可见性 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[2]](https://clickhouse.com/docs/concepts/features/security/access-rights)。下游生成特征文件的 SQL 未写明 `database = 'default'`，随即同时吐出 `default` 与 `r0` 两份列元数据，令特征文件行数翻倍 [[3]](https://clickhouse.com/docs/reference/system-tables/columns)。
- **内存安全语言无法阻止生产路径上的裸 `.unwrap()` 将配置异常升格为全局崩溃**：Rust 新一代核心代理 FL2 为优化性能，对 Bot Management 运行时特征缓冲区硬编码了 200 槽预分配上限（常态仅活跃使用约 60 项特征） [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[4]](https://blog.cloudflare.com/20-percent-internet-upgrade/)。官方公开的 `fetch_features` 已声明返回 `Result<(), (ErrorFlags, i32)>`，却在第 82 行调用 `.unwrap()`，越界即触发工作线程 panic 与全局 5xx [[5]](https://doc.rust-lang.org/std/result/enum.Result.html)；旧版 FL1 代理未报 5xx，却把全流量 `bot score` 置零引发客户规则大面积误杀 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **上游渐进滚动撞上高频周期瞬发，会把确定性内部缺陷伪装成脉冲攻击**：ClickHouse 权限按节点滚动推进期间，每 5 分钟运行的特征生成任务随机落在新旧节点上，好坏文件交替覆盖全球边缘，在 11:28–13:00 UTC 制造出多轮锯齿震荡与间歇自愈 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。叠加独立托管的外部状态页巧合离线及 Aisuru 僵尸网络 29.7 Tbps 级攻击先验，团队花费近两小时按超大规模 DDoS 与 KV 流量异常排障 [[6]](https://blog.cloudflare.com/ddos-threat-report-2025-q3/)。
- **未限流调试增强与控制面反向依赖，衍生出全站延迟飙升与双波次控制台失联**：调试与可观测系统自动为未捕获 panic 补充诊断上下文，消耗大量边缘 CPU 推高健康 CDN 响应延迟；Workers KV、Access 与 Turnstile 共享核心代理故障域，令 Dashboard 在 11:30–13:10 UTC（KV 受阻）与 14:40–15:30 UTC（恢复后登录积压）两度降级 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **内部生成配置须按不可信外部输入同等设防，并以健康介导灰度与 `fail stale` 封顶爆炸半径**：本起事故与 12 月 5 日 25 分钟故障共同推动 Cloudflare 启动最高优先级工程「Code Orange: Fail Small」，并于 2026 年 5 月交付配置灰度系统 Snapstone、不可读配置自动保旧（`fail stale`）与强制审查的内部 Codex [[7]](https://blog.cloudflare.com/fail-small-resilience-plan/) [[8]](https://blog.cloudflare.com/code-orange-fail-small-complete/) [[9]](https://blog.cloudflare.com/5-december-2025-outage/)。

| 档案维度 | 核心事实与一手口径 |
|---|---|
| 发生日期与 UTC 窗口 | 2025-11-18 11:05 UTC 权限变更部署，11:20 UTC 故障始（时间线表首笔客户 HTTP 错误 11:28 UTC），14:30 UTC 核心流量恢复（核心中断 3 h 10 min），17:06 UTC 长尾全量恢复（总窗口 5 h 46 min） [[1]](https://blog.cloudflare.com/18-november-2025-outage/) |
| 影响范围 | 全球核心 CDN 与安全代理（FL2 返回 HTTP 5xx，官方博文 5xx 曲线图峰值约 29M req/s；FL1 输出 `bot score = 0` 致误杀）、Workers KV、Access、Turnstile、Dashboard 两段降级（11:30–13:10 与 14:40–15:30 UTC）及 Email Security 部分 IP 信誉与 Auto Move 异常 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) |
| 跨越基础设施层 | Data（ClickHouse `default`/`r0` RBAC 与 `system.columns`） → Control（5 min 生成器与全局秒级推送） → Runtime（FL2 Rust 200 槽与 `.unwrap()` / FL1 静默零分） → Edge（核心代理与 KV/Access/Turnstile 扇出） → Observability（调试 CPU 溢出与状态页巧合误导） |
| 直接触发源 | 11:05 UTC 渐进授予 ClickHouse `r0` 显式权限，使未过滤 `database` 的 `system.columns` 查询返回重复列，特征文件翻倍突破 200 槽硬上限 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) |
| 核心放大器 | 5 min 周期生成遇上渐进更新制造锯齿震荡 + 内部配置无校验无灰度全球瞬发 + 未采样错误调试增强吞噬边缘 CPU [[1]](https://blog.cloudflare.com/18-november-2025-outage/) |
| 恢复瓶颈 | 间歇自愈叠加上游状态页巧合宕机与 Aisuru 先验导致 11:32–13:05 UTC 误判；需停发自动任务、手动注入旧版好文件并强重启代理，再扩容控制面消化 14:40–15:30 UTC 登录积压 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) |
| 一手复盘与后续工程 | Cloudflare 2025-11-18 官方复盘 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)；FL2 架构深潜 [[4]](https://blog.cloudflare.com/20-percent-internet-upgrade/)；Code Orange: Fail Small 计划 [[7]](https://blog.cloudflare.com/fail-small-resilience-plan/) 与 2026-05-01 完工报告 [[8]](https://blog.cloudflare.com/code-orange-fail-small-complete/)；12-05 对照复盘 [[9]](https://blog.cloudflare.com/5-december-2025-outage/) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

把这场事故简化为一行 `.unwrap()` 或少写一个 SQL 条件，会遗漏真正的系统性根源。ClickHouse 权限细化、5 分钟特征刷新、全球秒级配置分发、Rust 内存预分配与自动错误调试增强，单独看都是教科书级优化，却在跨层接缝处拼出了一条无校验、无灰度、无降级的刚性链条。

### 1.1 请求主干（HTTP/TLS → FL → Pingora）与 Bot 特征完整链路

依据 Cloudflare 2025 年 9 月 26 日的 FL2 架构深潜与 11 月 18 日复盘，每一笔进入边缘网络的请求都沿三段流水线穿行 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[4]](https://blog.cloudflare.com/20-percent-internet-upgrade/)：

1. **HTTP / TLS 终止层**：在全球数百座城市 Anycast 节点终止连接与加密握手，向核心策略层移交明文请求。
2. **核心策略代理层（FL，Frontline）**：按领域模块化加载客户专属策略，执行 WAF、DDoS 防护、Bot Management 机器学习评分及面向 Workers/KV/R2 的路由决策 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[4]](https://blog.cloudflare.com/20-percent-internet-upgrade/)。事发时正值新旧双代并跑期：运行 15 年的 NGINX/LuaJIT 旧引擎（FL1）正逐步迁往 2024 年 7 月起基于 Rust 与内部 Oxy 框架重写的新引擎 FL2，后者中位延迟降 10 ms、CPU 与内存消耗压至一半以下 [[4]](https://blog.cloudflare.com/20-percent-internet-upgrade/)。
3. **缓存与回源层（Pingora）**：位于 FL 下游的 Rust 代理，负责本地与分级缓存查询及连接复用回源 [[10]](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/)。

Bot Management 模块运行在线机器学习模型，从每笔请求提取特征并给出 `bot score` 供客户防火墙规则消费。为紧跟僵尸网络策略演变，后台每 5 分钟在 ClickHouse 上重新生成一份特征配置文件（feature file），经全局配置分发管道在秒级推送至全网每一台边缘机器 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[11]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/) [[12]](https://blog.cloudflare.com/quicksilver-v2-evolution-of-a-globally-distributed-key-value-store-part-1/)。

![特征生成、秒级推送与核心代理共链耦合，埋下跨五层全局异常配置隐患](assets/05-cloudflare-2025-bot-feature/fig-01.svg)

如上图所示，常态下这条完整链路响应迅捷，但四个接口之间已潜伏三条隐性耦合。

### 1.2 潜伏脆弱点一：ClickHouse 元数据权限演进与未限定库名的 SQL

在 Cloudflare 的分片 ClickHouse 集群中，各分片本地数据存放在 `r0` 数据库，而 `default` 数据库提供基于 `Distributed` 引擎的分布式表将查询扇出到各分片的 `r0` 底层表 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[13]](https://clickhouse.com/docs/reference/engines/table-engines/special/distributed)。事发前，分布式子查询统一借用共享系统账户执行，容易因单租户重查询互相干扰；数据团队遂推动改为在初始用户账户下运行子查询，以实现细粒度限额与授权评估 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。

在 ClickHouse RBAC 机制下，`system.tables`、`system.columns` 等系统元数据表会按当前用户的 `SHOW`/`SELECT` 权限做行过滤 [[3]](https://clickhouse.com/docs/reference/system-tables/columns) [[2]](https://clickhouse.com/docs/concepts/features/security/access-rights)。此前用户仅隐式经由共享账户访问 `r0`，查 `system.columns` 只看得见 `default` 库的列；而 Bot Management 特征生成逻辑恰恰写着一条未限定库名的查询 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)：

```sql
SELECT
  name,
  type
FROM system.columns
WHERE
  table = 'http_requests_features'
order by name;
```

只要 `r0` 元数据一直隐身在共享账户后方，这条遗漏 `database = 'default'` 的 SQL 就能常年静默运行。一旦 11:05 UTC 将 `r0` 访问改为显式授权，查询瞬间同时命中 `default` 与 `r0` 两份表结构，返回行数与下游特征条目翻倍有余 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。

### 1.3 潜伏脆弱点二：把内部生成配置当可信输入，秒级通道绕过灰度与校验

以 Quicksilver 为代表的全球配置底座是 Cloudflare 的核心能力——演进至 Quicksilver v2 后，它横跨 330 余座城市承载超 50 亿键值对、每秒服务超 30 亿次键读取，能借 root → intermediate → leaf 层级在数秒内完成全球复制 [[11]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/) [[12]](https://blog.cloudflare.com/quicksilver-v2-evolution-of-a-globally-distributed-key-value-store-part-1/)。但正如 2019 年 7 月 2 日一条正则在数秒内耗尽全球边缘 CPU（PM-02），极速传播本身就是零缓冲放大器 [[14]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

事发前，Cloudflare 已为软件二进制发布建成了健康介导部署（HMD），但高频自动生成的特征文件仍被视作可信内部数据：既无出库行数上限、去重或波动率熔断，也未纳入分阶段健康介导灰度 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[7]](https://blog.cloudflare.com/fail-small-resilience-plan/) [[15]](https://sre.google/workbook/configuration-design/)。当上游 ClickHouse 谨慎地按节点渐进滚动，而下游分发管道依旧全网秒级覆盖时，两套节奏的错配直接酿成了近两小时的周期性震荡。

### 1.4 潜伏脆弱点三：200 槽预分配遇上裸 `.unwrap()`，与内部平台的反向依赖

边缘运行时与平台依赖侧同时存在三处隐患：

1. **硬编码容量与无备用保护 panic**：FL2 Bot Management 为避免热路径动态分配与内存失控，硬编码了 200 项特征的预分配上限（常态活跃约 60 项） [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。超限时本应返回错误并保旧，代码却调用 `.unwrap()` 直接令工作线程崩溃返回 5xx [[5]](https://doc.rust-lang.org/std/result/enum.Result.html)。
2. **双代代理失效语义分裂**：面对同一份翻倍文件，FL2 显式 panic 返回 5xx，而旧版 FL1 不报错却把所有流量 `bot score` 置零——配了拦截低分规则的客户遭遇大面积误杀，未用 `bot score` 的客户则毫无察觉，增加了早期定位影响面的干扰 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
3. **控制面服务反向依赖核心代理**：Workers KV 前端网关、Cloudflare Access 与 Turnstile 均依赖核心代理；Dashboard 既在内部调用 Workers KV，又在登录页嵌入 Turnstile [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[16]](https://blog.cloudflare.com/cloudflare-service-outage-june-12-2025/) [[17]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。一旦核心代理全网 5xx，控制台可用性与客户登录便同步跌落。

---

## 第 2 章 · 逐分钟全栈时间线

以下时间线严格遵守一手取证口径：所有精确到分钟的 UTC 时刻均直接取自 Cloudflare 2025 年 11 月 18 日官方复盘正文及文末时间线表 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)；约 ~13:00 UTC 震荡转稳态平台、尖峰约 29M req/s、平台约 25M–26.5M req/s 与长尾约 2M req/s 等形态特征，直接对照官方复盘内嵌的 5xx 请求量图与内部 API 可用性图定位，不杜撰未公开的内部精确分钟。

![11:05 权限变更经 5 分钟周期震荡误导排障，核心流量至 14:30 方止血](assets/05-cloudflare-2025-bot-feature/fig-02.svg)

### 2.1 第一阶段：权限变更、特征翻倍与首次客户 5xx（2025-11-18 11:05–11:35 UTC）

- **11:05 UTC（一手官方记录）**：ClickHouse 集群开始渐进部署访问控制变更，将用户对底层库 `r0` 的隐式访问调整为显式授权 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **11:20 UTC（一手官方记录）**：Cloudflare 全球网络开始出现显著核心流量投递失败，向访问客户网站的终端用户展示网络内部错误 5xx 页面 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。此时 5 分钟周期任务首次在已更新权限的节点上查出 `default` + `r0` 重复列，翻倍文件突破 200 槽上限并扩散全网。
- **11:28 UTC（一手官方记录）**：官方时间线表标注影响正式触达广泛客户环境，观测到首批客户 HTTP 5xx 错误；官方 5xx 曲线自近零基线瞬间拔起冲破 20M req/s [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **11:30 UTC（一手官方记录）**：Cloudflare Dashboard 进入第一段可用性下降期（至 13:10 UTC）。Workers KV 前端受核心代理 5xx 连带受波及波及控制面功能，同时 Turnstile 加载失败使无活跃会话的用户无法登录 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **11:31–11:35 UTC（一手官方记录）**：11:31 UTC 首个自动化拨测告警触发；11:32 UTC 人工介入调查；11:35 UTC 建立应急事故通话室 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。

### 2.2 第二阶段：锯齿震荡、误判 DDoS 与稳态 5xx 平台（11:35–13:37 UTC）

- **11:32–13:05 UTC（一手官方记录与官方曲线对照）**：早期最显眼的症状是 Workers KV 出现异常高负载与报错并连带受波及下游服务 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。官方 5xx 曲线在 11:28 至约 13:00 UTC 间连续出现 5 轮剧烈锯齿：前两峰约 20M–21M req/s，12:00 UTC 前后冲至全天最高峰约 29M req/s，随后在 12:15–12:20 UTC 附近几乎归零，12:25 与 12:45 UTC 再分别冲上约 20M 与 26.5M req/s 后短暂回落；Dashboard 内部 API 可用性曲线同步倒置震荡，最低下探约 20%（~12:18）与 23%（~12:55），中间在 12:30 与 12:48 附近短暂弹回 100% [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **三重巧合诱发 DDoS 误判（11:35–13:00 UTC 相对窗口，一手官方事实）**：无人工干预却反复自愈的波形极不符合常规内部缺陷直觉；恰逢完全独立托管在自家网络之外的 Cloudflare 状态页在同一时段巧合宕机，叠加 2025 年秋季 Aisuru 僵尸网络屡创 29.7 Tbps / 14.1 Bpps 及 7.3 Tbps 超大容量攻击纪录 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[6]](https://blog.cloudflare.com/ddos-threat-report-2025-q3/) [[18]](https://blog.cloudflare.com/defending-the-internet-how-cloudflare-blocked-a-monumental-7-3-tbps-ddos/)。战情室一度怀疑遭遇针对核心网与状态页的协同 Aisuru 攻击，并在 Workers KV 侧尝试流量调控与账户限流，未能切中根因 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **~13:00 UTC（官方 5xx 曲线与复盘机制）**：全部 ClickHouse 节点完成权限更新，每一轮 5 分钟任务稳定产出坏文件，全网 5xx 曲线彻底停止自愈，锁死在约 25M–26.5M req/s 的持续平台直至 14:30 UTC [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **13:04–13:10 UTC（一手官方记录）**：13:04 UTC 上线补丁令 Workers KV 绕行当前核心代理；13:05 UTC Workers KV 与 Cloudflare Access 通过内部旁路回退至旧版核心代理（FL1），因 FL1 不触发 5xx panic，KV、Access 认证（原仅已有会话不受影响）及下游报错迅速缓解；13:10 UTC Dashboard 结束第一段降级、回弹至近 100% [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **13:37 UTC（一手官方记录）**：团队确信 Bot Management 特征配置文件为故障触发源，开启多轨并行修复，最快路径为回滚至旧版已知良好文件 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。

### 2.3 第三阶段：停发回滚、登录积压二次降级与长尾清理（14:24–17:06 UTC）

- **14:24 UTC（一手官方记录）**：团队确认 FL2 的 500 错误源于异常特征文件，立即停止新文件的自动生成与全局传播；同分钟完成旧版良好文件的恢复验证，转入加速全球部署 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **14:30 UTC（一手官方记录）**：手动向分发队列注入已知良好特征文件推向全球，并强制重启核心代理 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。官方 5xx 曲线垂直跌落至约 2M req/s，核心 CDN 与安全流量基本恢复正常。
- **14:40–15:30 UTC（一手官方记录）**：核心流量复常仅 10 分钟，Dashboard 突发第二段可用性下降（官方曲线谷底约 28%） [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。此前约 3 小时被 Turnstile 挡住的大量登录需求集中涌回，叠加高延迟触发的重试压垮登录控制面；经横向扩容控制面并发度，约 15:30 UTC 恢复至 100%。
- **14:30–17:06 UTC（一手官方记录）**：团队逐一重启在故障期进入异常状态的残余边缘与下游服务（含复核并补救 Email Security 受影响的 Auto Move 邮件），约 2M req/s 的长尾 5xx 线性衰减，至 17:06 UTC 全部系统完全复常，总历时 5 h 46 min（346 分钟） [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。

---

## 第 3 章 · 跨层级联放大与止血受阻机理

一条权限 SQL 为何能演变为近 6 小时全球事故？根源在于数据层、运行时与观测层三组放大器依次接力。下文所有算例均由独立复算脚本 `calc/05.py`（纯 Python 3 标准库）实跑得出，官方未公开的内部参数一律明标「示意」。

### 3.1 机理一：RBAC 显式授权触发列翻倍，超出 200 槽硬上限与 Rust `.unwrap()`

在 ClickHouse 架构中，`Distributed` 表只负责路由，真实数据存于各分片 `r0` 底层表 [[13]](https://clickhouse.com/docs/reference/engines/table-engines/special/distributed)。从「共享系统账户隐式代理」改为「初始用户显式获得 `r0` 权限」，从业务数据访问集合上看并未越权，却经由 `system.columns` 的权限行过滤规则改写了系统元数据查询的返回基数，使未过滤 `database` 的特征生成 SQL 同时拉回 `default` 与 `r0` 两份列结构 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[3]](https://clickhouse.com/docs/reference/system-tables/columns) [[2]](https://clickhouse.com/docs/concepts/features/security/access-rights)。

边缘侧的致命引信在官方复盘公布的 FL2 Rust 代码（第 71–82 行）里一览无余 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)：

```rust
/// Fetch edge features based on `input` struct into [`Features`] buffer.
pub fn fetch_features(
    &mut self,
    input: &dyn BotsInput,
    features: &mut Features,
) -> Result<(), (ErrorFlags, i32)> {
    // update features checksum (lower 32 bits) and copy edge feature names
    features.checksum &= 0xFFFF_FFFF_0000_0000;
    features.checksum |= u64::from(self.config.checksum);
    let (feature_values, _) = features
        .append_with_names(&self.config.feature_names)
        .unwrap();
```

这段源码暴露出两重反差：

1. **已有结构化错误通道却被裸 `.unwrap()` 旁路**：函数签名已经定义了 `Result<(), (ErrorFlags, i32)>`，完全有条件在 `append_with_names` 越过 200 槽返回 `Err` 时优雅上报错误或保旧，第 82 行的 `.unwrap()` 却将其直接升级为线程崩溃 `thread fl2_worker_thread panicked: called Result::unwrap() on an Err value` 与全局 5xx [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[5]](https://doc.rust-lang.org/std/result/enum.Result.html) [[19]](https://clippy.rust-lang.org/master/index.html)。
2. **与 12 月 5 日事故形成新旧代理双面镜**：三周后的 2025 年 12 月 5 日，Cloudflare 因全局配置禁用内部 WAF 测试工具触发旧版 FL1 的 Lua `nil` 值索引缺陷，导致 28% HTTP 流量中断 25 分钟，而强类型 Rust 代理 FL2 完全免疫 [[9]](https://blog.cloudflare.com/5-december-2025-outage/)。两起事故并列说明：强类型系统可消灭隐式空值解引用，却挡不住工程师在动态配置入口主动写下的 `.unwrap()`。

![未过滤库名的元数据查询在权限变更后行翻倍，击穿 200 槽预分配上限](assets/05-cloudflare-2025-bot-feature/fig-03.svg)

#### 定量复算 A：特征行数翻倍越界临界点与预分配内存权衡（`calc/05.py` 模型 1）

官方复盘锚定两个硬参数：硬上限 $`C_{\max} = 200`$，模型常态活跃特征约 60 项，而 `r0` 元数据涌入令最终特征文件行数「翻倍有余（more than doubling）」并越过 200 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。设变更前写入文件的基线条目数为 $`N_0`$（含活跃特征及表结构中的候选/衍生元数据列），跨库倍增因子为 $`k`$，越界触发 panic 的条件为：

$$N_{\text{after}} = k \cdot N_0 > 200 \iff N_0 \ge \left\lfloor \frac{200}{k} \right\rfloor + 1$$

`calc/05.py` 模型 1 扫描边界并测算预分配内存（示意参数：每槽 64 B、单边缘机 64 工作线程）：

| 场景（明标示意基线与倍率） | 变更前 $`N_0`$ | 倍率 $`k`$ | 名义余量 $`200/N_0`$ | 变更后 $`N_{\text{after}}`$ | 相对 200 差值 | 运行时结果 |
|---|---|---|---|---|---|---|
| 仅活跃特征、纯 $`2.0\times`$ | 60 | $`2.0\times`$ | $`3.33\times`$ | 120 | $`-80`$ | 未触发 |
| 仅活跃特征、多视图 $`3.5\times`$ | 60 | $`3.5\times`$ | $`3.33\times`$ | 210 | $`+10`$ | 触发 panic |
| 含候选元数据列、$`2.0\times`$ | 105 | $`2.0\times`$ | $`1.90\times`$ | 210 | $`+10`$ | 触发 panic |
| 含候选元数据列、$`2.2\times`$ | 110 | $`2.2\times`$ | $`1.82\times`$ | 242 | $`+42`$ | 触发 panic |
| 高基数候选表、$`2.0\times`$ | 130 | $`2.0\times`$ | $`1.54\times`$ | 260 | $`+60`$ | 触发 panic |

复算给出两条硬结论：第一，按活跃 60 项看名义余量高达 $`3.33\times`$，但对 $`k = 2`$ 翻倍而言，只要文件实际基线达到 101 行（$`k = 3`$ 仅需 67 行、$`k = 4`$ 仅需 51 行）就会瞬间击穿 200；第二，200 槽预分配每线程仅占 12.5 KiB、整机仅 800.0 KiB，扩至 512 槽也仅多用 1,248.0 KiB（约 1.22 MiB）。当然，根治之道并非盲目抬高静态上限，而是删掉 `.unwrap()` 并对超限配置执行 `fail stale`。

### 3.2 机理二：渐进滚动遇上 5 分钟周期生成器的锯齿共振与「误判 DDoS」陷阱

11:05 UTC 启动的 ClickHouse 权限变更是按节点渐进滚动的，而特征生成器每 5 分钟独立查询一次集群并将产物全网瞬发覆盖 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。在半新半旧的过渡窗口（约 11:20–13:00 UTC）里，每次 5 分钟调度相当于一次随机抽签：落到旧节点便产出好文件、全网秒级自愈；落到新节点便产出翻倍文件、全网瞬间 5xx。

这种「无人工干预却反复自愈」的锯齿波形打破了工程师对内部缺陷的常规直觉，并恰好与两大独立信号共振：第一，完全托管在自家基础设施之外的 Cloudflare 状态页在同一时段巧合报错，令人怀疑外部攻击者正在同步打击核心网与状态页；第二，2025 年 Q3 至秋末 Aisuru 僵尸网络刚连续制造 1,304 次超大容量攻击（峰值 29.7 Tbps 与 14.1 Bpps，以及 7.3 Tbps 等高调事件） [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[6]](https://blog.cloudflare.com/ddos-threat-report-2025-q3/) [[18]](https://blog.cloudflare.com/defending-the-internet-how-cloudflare-blocked-a-monumental-7-3-tbps-ddos/)。可得性先验把排障锁定在抗攻击与 Workers KV 限流方向，直到 13:00 UTC 全部节点更新完毕、震荡锁死为平稳 5xx 平台后才彻底扭转方向 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。

![渐进更新制造 5 分钟好坏交替震荡，叠加状态页巧合将排障引入 DDoS 误区](assets/05-cloudflare-2025-bot-feature/fig-04.svg)

#### 定量复算 B：5 分钟震荡翻转期望与 HMD 灰度爆炸半径缩减（`calc/05.py` 模型 2）

按官方复盘与 5xx 曲线，346 分钟总窗口（11:20–17:06 UTC）包含 11:20–11:28 的 8 min 起爆爬坡期及后续 338 min 显著客户错误期；后者拆为震荡期 92 min（11:28–13:00）、稳态平台期 90 min（13:00–14:30）与长尾清理期 156 min（14:30–17:06）。设权限变更自 11:05 UTC（$`t = 0`$）起在 $`\Delta T_{\text{roll}} = 115\text{ min}`$ 内按节点线性推进（示意），第 $`i`$ 个 5 分钟周期的更新比例为 $`p(t_i) = \min(1, t_i / 115)`$，相邻两轮发生好↔坏翻转的概率为：

$$P_{\text{flip}}(t_{i-1} \to t_i) = p(t_{i-1})\bigl(1 - p(t_i)\bigr) + \bigl(1 - p(t_{i-1})\bigr)p(t_i)$$

在 $`p = 50\%`$ 时单步翻转率达到峰值 50.0%，而连续 3 轮（15 分钟）均为坏文件的概率仅 12.5%，直到 $`p = 90\%`$ 才升至 72.9%。运行 `calc/05.py` 模型 2 对 11:25–13:00 UTC 共 20 个活跃 5 分钟周期复算如下：

| 指标项 | 计算公式 / 示意口径 | `calc/05.py` 实跑结果 |
|---|---|---|
| 期望命中坏文件周期数 $`\mathbb{E}[\text{bad}]`$ | $`\sum p(t_i)`$（20 轮，11:25–13:00） | 11.74 轮（占 58.7%） |
| 期望好↔坏状态翻转次数 $`\mathbb{E}[\text{flips}]`$ | $`\sum P_{\text{flip}}(t_{i-1}\to t_i)`$ | 7.08 次 |
| 期望「好→坏」上升沿尖峰数 | $`\sum (1 - p(t_{i-1}))p(t_i)`$ | 3.95 个（与官方曲线 5 个尖峰同量级） |
| 示意累积 5xx 请求量（对照官方曲线均值） | 震荡 10M/s(92m)+平台 25M/s(90m)+长尾 1M/s(156m) | 55.2B + 135.0B + 9.36B = 199.56B（示意） |
| 实际等效全网满载中断时长 | 折合平台期 25M/s 满载中断分钟数 | 133.04 fleet-min |
| HMD 1% 金丝雀 2 min 熔断等效中断 | 1% 队列 × 2 min 自动回滚（示意） | 0.02 fleet-min（爆炸半径缩小 6,652.0 倍） |

可见，无需任何外部攻击，单凭线性渐进滚动与 5 分钟随机抽样全网覆盖，数学上就必然在 92 分钟内产生约 7 次翻转与 4 轮独立尖峰；而引入类似 Snapstone 的 1% 首波健康介导灰度并在 2 分钟内自动止步回滚，可将等效全网停机从 133.04 fleet-min 压低 6,652 倍至 0.02 fleet-min。

### 3.3 机理三：未限流调试增强引发边缘 CPU 溢出，与恢复期登录积压雪崩

官方复盘同时记录了两项容易被忽视的二阶放大效应 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)：

1. **未捕获错误的调试增强反向压垮同机健康流量**：事故期间 CDN 响应延迟显著升高，原因是调试与可观测系统自动为每一次未捕获错误补充详细调试信息（栈展开与回溯上下文），吞噬了大量边缘 CPU。在低频异常下宝贵的诊断能力，在高频 panic 风暴中变成了与健康请求抢核的 CPU 黑洞，这也是官方整改清单专门要求消除 core dump 与错误报告压垮资源能力的原因 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。
2. **恢复期 Turnstile 解封触发 Dashboard 登录惊群**：Dashboard 在 11:30–13:10 UTC 因 Workers KV 受阻首次降级后，于 13:10 借 KV 旁路恢复；但 Turnstile 在 11:20–14:30 UTC 的 190 分钟里持续阻断新会话登录。14:30 UTC 主流量恢复后，积压的登录尝试叠加高延迟诱发的用户/客户端重试，在 14:40–15:30 UTC 把 Dashboard 再次压低至谷底约 28%，直至横向扩容控制面并发度方才排空 [[1]](https://blog.cloudflare.com/18-november-2025-outage/)。

#### 定量复算 C：未采样调试 CPU 溢出（M/M/16 排队）与登录积压排空（`calc/05.py` 模型 3）

在 `calc/05.py` 模型 3 中构建 16 核边缘工作池切片的 $`M/M/16`$ 示意排队模型：设常态 CPU 利用率 $`\rho_0 = 45\%`$，健康单请求 CPU 耗时 0.20 ms，未捕获 panic 叠加完整调试增强耗时 2.00 ms（放大系数 $`\alpha = 10\times`$，示意）。当 panic 请求占比为 $`e`$ 时，有效 CPU 利用率为：

$$\rho(e) = \rho_0\bigl(1 + e(\alpha - 1)\bigr), \qquad e_{\text{sat}} = \frac{1/\rho_0 - 1}{\alpha - 1} = 13.58\%$$

对比未采样（$`\alpha = 10\times`$）与 1/1000 采样限流（平均 $`\alpha_{\text{sampled}} = 1.05\times`$）下的 Erlang-C 排队概率 $`P_Q`$ 与平均延迟倍数：

| Panic 占比 $`e`$ | 未采样 CPU | 未采样 $`P_Q`$ | 未采样延迟倍数 | 采样后 CPU | 采样后延迟倍数 |
|---|---|---|---|---|---|
| 0.01%（基线） | 45.04% | 0.34% | $`1.00\times`$ | 45.00% | $`1.00\times`$ |
| 5.00% | 65.25% | 7.90% | $`1.01\times`$ | 45.11% | $`1.00\times`$ |
| 8.00% | 77.40% | 24.94% | $`1.07\times`$ | 45.18% | $`1.00\times`$ |
| 10.00% | 85.50% | 44.77% | $`1.19\times`$ | 45.23% | $`1.00\times`$ |
| 12.00% | 93.60% | 72.42% | $`1.71\times`$ | 45.27% | $`1.00\times`$ |
| 13.00% | 97.65% | 89.28% | $`3.37\times`$ | 45.29% | $`1.00\times`$ |

当同机仅 12%–13% 流量触发 panic，未采样调试增强即把 CPU 从 45% 推高至 93.60%–97.65%，令健康 CDN 请求的排队概率飙至 72.42%–89.28%、响应延迟暴涨 1.71–3.37 倍，越过 13.58% 彻底打满；而启用采样限流后，CPU 始终稳在 45.29%、延迟倍数保持 $`1.00\times`$。

对 14:40–15:30 UTC 的登录积压（示意参数：常态登录 $`\lambda_0 = 100\text{ rps}`$、控制面常规容量 $`\mu_0 = 160\text{ rps}`$、190 min 阻断期内 25% 用户回归叠加 $`2.5\times`$ 重试），瞬时积压尝试量达 712,500 次。若不扩容，仅靠 60 rps 富余吞吐需 197.9 min 才能排空；在发现拥塞 10 min 后将控制面并发扩容 $`2.5\times`$ 至 400 rps，总排空耗时压至 47.6 min，与官方观测的 50 min 二次降级窗口高度吻合。

---

## 第 4 章 · 反事实推演

选取四个关键时间锚点，逐一检验提前布设独立保护机制的截断层级、长期工程代价及可能引入的新失效模式，并对照 Cloudflare 在 2025 年 12 月启动、2026 年 5 月完工的「Code Orange: Fail Small」实际落地方向 [[7]](https://blog.cloudflare.com/fail-small-resilience-plan/) [[8]](https://blog.cloudflare.com/code-orange-fail-small-complete/)。

![四个时间锚点布防独立保护机制，可将近 6 小时全球 5xx 压至零中断或单波次熔断](assets/05-cloudflare-2025-bot-feature/fig-05.svg)

### 4.1 锚点一（T-7d 研发评审）：SQL 显式库名 + Clippy 禁 `unwrap` 与静态稳定 `fail stale`

- **改造与截断（推演）**：数据侧经静态 SQL 校验机制强制所有 `system.*` 查询写明 `database = '...'` [[3]](https://clickhouse.com/docs/reference/system-tables/columns)；运行时侧在 Rust 核心代理启用 `#[deny(clippy::unwrap_used, clippy::expect_used)]`，迫使 `fetch_features` 将越界错误交由 `Result` 处理，并按静态稳定性原则对异常配置执行 `fail stale`（拒收新文件、继续沿用内存旧版好文件）或受控 `fail open` [[5]](https://doc.rust-lang.org/std/result/enum.Result.html) [[19]](https://clippy.rust-lang.org/master/index.html) [[20]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。任一道生效即可在 Data 或 Runtime 层将全球 5xx 压至 0 笔。这与 2026 年 5 月 Cloudflare 完工交付的 `fail stale` / `fail open` 及自动化审查强制执行的内部 Codex 完全一致 [[8]](https://blog.cloudflare.com/code-orange-fail-small-complete/)。
- **代价与新失效模式**：清理百万行存量 Rust 代理中的历史 `.unwrap()` 耗时数周；若只做静默 `fail stale` 而漏配「配置最大陈旧时长告警」，特征文件可能长期停留在过期版本导致 Bot 识别率暗中退化。

### 4.2 锚点二（T+0 11:05 UTC 权限变更）：RBAC 影子比对 + 生成器出库约定闸口

- **改造与截断（推演）**：ClickHouse RBAC 变更前先对非交互服务账户的高频 `system.*` 查询做影子回放比对行数变化 [[2]](https://clickhouse.com/docs/concepts/features/security/access-rights)；特征生成器出口按不可信外部输入执行四道硬校验——模式合法性、列名唯一去重、绝对行数硬顶（如 160 告警、180 硬拦）与相邻版本行数波动低于 20% [[15]](https://sre.google/workbook/configuration-design/)。11:20 UTC 首份翻倍文件在 Control 层出库即被熔断，直接告警指向权限变更，彻底避免全球震荡与 DDoS 误判。
- **代价与新失效模式**：数据与代理团队需共享机器可读的容量约定；若波动阈值设得过死，面对新型僵尸网络急需一次性大改特征集时可能误拦紧急发布，须配套双人审批豁免令牌。

### 4.3 锚点三（T+15min 11:20 UTC 推送窗）：Snapstone / HMD 健康介导渐进发布

- **改造与截断（推演）**：将高危动态配置纳入与二进制发布同等的健康介导部署（HMD），打包为不可变版本按 1% → 10% → 50% → 100% 队列渐进推送，实时观测 5xx、panic 计数与旧代 `bot score = 0` 占比，异常即自动止步回滚 [[7]](https://blog.cloudflare.com/fail-small-resilience-plan/) [[8]](https://blog.cloudflare.com/code-orange-fail-small-complete/)。按 `calc/05.py` 模型 2，1% 首波 2 分钟熔断将等效全网停机从 133.04 fleet-min 压缩至 0.02 fleet-min（缩小 6,652 倍），99% 流量与控制台安然无恙。这正是 Cloudflare 2026 年 5 月交付的内部系统 Snapstone 所解决的核心问题 [[8]](https://blog.cloudflare.com/code-orange-fail-small-complete/)。
- **代价与新失效模式**：常态全球生效时间从秒级拉长至 15–20 分钟，面对类似 29.7 Tbps Aisuru 或 CVE-2025-55182 等紧急零日防护时存在时效张力，需要为应急规则开辟带严格语法/容量硬校验的加速波次 [[9]](https://blog.cloudflare.com/5-december-2025-outage/) [[6]](https://blog.cloudflare.com/ddos-threat-report-2025-q3/)。

### 4.4 锚点四（T+2h 13:05 UTC 止血与观测窗）：变更感知定界 + 调试限流 + 独立 Break-Glass

- **改造与截断（推演）**：战情室 5xx 大盘自动叠加近 60 分钟跨库 RBAC 与定时配置变更时间线，迅速证伪 DDoS 假设、将定界从超 2 小时压至 15–20 分钟；边缘调试增强按 panic 指纹实施首 5 帧必采 + 1/1000 采样限流，依 `calc/05.py` 模型 3 在 13% panic 时将边缘 CPU 从 97.65% 稳回 45.29%（延迟 3.37x → 1.00x）；Dashboard 与应急控制面彻底解耦主代理与 Turnstile 并在主流量恢复前预扩并发，消除 11:30–13:10 与 14:40–15:30 两段控制台失联 [[1]](https://blog.cloudflare.com/18-november-2025-outage/) [[8]](https://blog.cloudflare.com/code-orange-fail-small-complete/)。
- **代价与新失效模式**：打通跨部门变更事件总线与长期演练无循环依赖的 Break-Glass 入口治理成本高；调试采样若缺少「按错误签名首帧必采」，可能漏掉偶发并发缺陷的珍贵堆栈。

---

## 第 5 章 · 回归 SRE 正传的工程落点

本书专注还原跨层事故因果与量化机理，不展开具体值班命令；每一层对应的校验清单、灰度控制器参数、运行时热加载模板与变更定界算法，均可在 12 本 SRE 正传的对应章节直接查阅。

![面对全球边缘周期性 5xx 震荡，按变更关联与代理失效模式分流止血并回查正传](assets/05-cloudflare-2025-bot-feature/fig-06.svg)

### 5.1 控制面与变更层：异常配置拦截、健康介导灰度与全局熔断

- **配置秒级推送与异常配置防护**：[CTL-13｜配置秒级推送与异常配置防护](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/) 详述出库四道约定（模式、去重、硬顶、波动率）、消费端 LKG 本地持久化与防止定时任务覆盖回滚的冻结锁。
- **渐进发布控制器**：[CTL-14｜渐进发布控制器](https://zyaochen.github.io/sre-control/14-progressive-delivery-controllers/) 给出配置包健康介导发布（HMD / Snapstone 范式）的队列切片、观测窗口与自动回滚判据。
- **功能开关与熔断开关**：[CTL-16｜功能开关与熔断开关](https://zyaochen.github.io/sre-control/16-feature-flags-kill-switch/) 覆盖无需重启代理进程即可毫秒级旁路异常安全模块的独立 Kill Switch 设计。

### 5.2 运行时与边缘安全层：生产热路径防 panic、调试限流与双代失效治理

- **热配置加载与进程内故障半径**：[RT-18｜热配置加载、SDK 依赖与进程内故障半径](https://zyaochen.github.io/sre-runtime/18-runtime-config-reload-sdk-bloat/) 剖析热加载双缓冲原子切换、禁用裸 `unwrap` 保旧，以及防止错误回溯与 core dump 耗尽工作线程 CPU 的令牌桶采样公式。
- **边缘 L7 WAF、Bot 防护与 DDoS 清洗**：[EDGE-11｜边缘 L7 WAF、Bot 防护与 DDoS 清洗](https://zyaochen.github.io/sre-edge/11-edge-waf-bot-ddos-mitigation/) 讨论 Bot 评分模块 `fail stale` / `fail open` / `fail close` 误杀权衡，以及高强度 DDoS 背景下甄别内部自锁与真实清洗压力的方法。
- **应用边界防护与规则安全变更**：[SEC-17｜应用边界防护与规则安全变更](https://zyaochen.github.io/sre-security/17-waf-bot-edge-guardrails/) 串联 2019 年正则 ReDoS 与 2025 年特征越界两类边缘事故，提供离线沙箱回放与边界压测基线。

### 5.3 数据存储、可观测与应急平台层：元数据权限治理、变更定界与破环逃生

- **列式存储与元数据控制面**：[DATA-17｜列式分析与检索存储运维](https://zyaochen.github.io/sre-data/17-olap-search-engines/) 拆解 ClickHouse `Distributed`/分片本地表架构及 RBAC 改变 `system.*` 行可见性的排雷要点；广义元数据控制面容量与配额防线见 [DATA-08｜元数据控制面高可用](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/)。
- **变更感知定界与独立观测**：[OBS-16｜变更感知与自动定界工程](https://zyaochen.github.io/sre-observability/16-change-aware-triage/) 提供跨库变更事件时间窗对齐与固定周期锯齿频谱识别；外部独立状态页信号甄别见 [OBS-05｜观测系统自身的独立故障域](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/)。
- **无循环依赖 Break-Glass 应急通道**：[PLT-08｜应急变更通道与 Break-Glass 工程](https://zyaochen.github.io/sre-platform/08-break-glass-emergency-delivery/) 给出控制台登录解耦核心代理/Turnstile 的架构蓝图及灾后登录惊群预扩容策略。

| 暴露层级 | PM-05 关键病灶 | 对应 SRE 正传章节 | 重点查阅内容 |
|---|---|---|---|
| Control（推送） | 内部特征文件零校验、无灰度秒级推送全网 | [CTL-13](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/) / [CTL-14](https://zyaochen.github.io/sre-control/14-progressive-delivery-controllers/) | 出库约定、LKG 冻结锁、HMD 渐进发布 |
| Control（熔断） | 缺一键模块熔断，被迫强制重启代理与人工绕行 | [CTL-16](https://zyaochen.github.io/sre-control/16-feature-flags-kill-switch/) | 独立 Kill Switch 一致性与毫秒级旁路 |
| Runtime（代理） | 200 槽预分配遇裸 `.unwrap()` + 调试增强抢 CPU | [RT-18](https://zyaochen.github.io/sre-runtime/18-runtime-config-reload-sdk-bloat/) | 热配置 `fail stale`、错误栈采样限流 |
| Edge / Security | FL2 5xx 与 FL1 `bot score = 0` 失效语义分裂 | [EDGE-11](https://zyaochen.github.io/sre-edge/11-edge-waf-bot-ddos-mitigation/) / [SEC-17](https://zyaochen.github.io/sre-security/17-waf-bot-edge-guardrails/) | Bot 评分降级矩阵与规则离线沙箱回放 |
| Data（元数据） | ClickHouse `r0` 显式授权改写 `system.columns` | [DATA-17](https://zyaochen.github.io/sre-data/17-olap-search-engines/) / [DATA-08](https://zyaochen.github.io/sre-data/08-etcd-zk-controlplane/) | ClickHouse RBAC 坑点与元数据控制面解耦 |
| Observability | 5 min 锯齿 + 状态页巧合诱发近 2 小时 DDoS 误判 | [OBS-16](https://zyaochen.github.io/sre-observability/16-change-aware-triage/) / [OBS-05](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/) | 跨层变更对齐、周期检测与外部信号甄别 |
| Platform（逃生） | KV / Turnstile / Dashboard 反向依赖核心代理 | [PLT-08](https://zyaochen.github.io/sre-platform/08-break-glass-emergency-delivery/) | 无环 Break-Glass 入口与灾后登录预扩容 |

---

## 参考文献

[1] Matthew Prince, Cloudflare Blog. *Cloudflare outage on November 18, 2025* (2025-11-18). [https://blog.cloudflare.com/18-november-2025-outage/](https://blog.cloudflare.com/18-november-2025-outage/)

[2] ClickHouse Documentation. *Access Rights and Role-Based Access Control*. [https://clickhouse.com/docs/concepts/features/security/access-rights](https://clickhouse.com/docs/concepts/features/security/access-rights)

[3] ClickHouse Documentation. *System Table `system.columns`*. [https://clickhouse.com/docs/reference/system-tables/columns](https://clickhouse.com/docs/reference/system-tables/columns)

[4] Richard Boulton, Steve Goldsmith, Maurizio Abba, Matthew Bullock, Cloudflare Blog. *Cloudflare just got faster and more secure, powered by Rust* (2025-09-26). [https://blog.cloudflare.com/20-percent-internet-upgrade/](https://blog.cloudflare.com/20-percent-internet-upgrade/)

[5] The Rust Programming Language Standard Library Documentation. *Enum `std::result::Result` (`Result::unwrap`)*. [https://doc.rust-lang.org/std/result/enum.Result.html](https://doc.rust-lang.org/std/result/enum.Result.html)

[6] Omer Yoachimik, Jorge Pacheco, Cloudflare Blog. *Cloudflare's 2025 Q3 DDoS threat report — including Aisuru, the apex of botnets* (2025-12-03). [https://blog.cloudflare.com/ddos-threat-report-2025-q3/](https://blog.cloudflare.com/ddos-threat-report-2025-q3/)

[7] Dane Knecht, Cloudflare Blog. *Code Orange: Fail Small — our resilience plan following recent incidents* (2025-12-19). [https://blog.cloudflare.com/fail-small-resilience-plan/](https://blog.cloudflare.com/fail-small-resilience-plan/)

[8] Jeremy Hartman, Cloudflare Blog. *Code Orange: Fail Small is complete. The result is a stronger Cloudflare network* (2026-05-01). [https://blog.cloudflare.com/code-orange-fail-small-complete/](https://blog.cloudflare.com/code-orange-fail-small-complete/)

[9] Cloudflare Blog. *Cloudflare outage on December 5, 2025* (2025-12-05). [https://blog.cloudflare.com/5-december-2025-outage/](https://blog.cloudflare.com/5-december-2025-outage/)

[10] Yuchen Wu, Andrew Hauck, Cloudflare Blog. *How we built Pingora, the proxy that connects Cloudflare to the Internet* (2022-09-14). [https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/)

[11] Geoffrey Plouviez, Cloudflare Blog. *Introducing Quicksilver: Configuration Distribution at Internet Scale* (2020-03-30). [https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/)

[12] Cloudflare Blog. *Quicksilver v2: evolution of a globally distributed key-value store (Part 1)* (2025-07-10). [https://blog.cloudflare.com/quicksilver-v2-evolution-of-a-globally-distributed-key-value-store-part-1/](https://blog.cloudflare.com/quicksilver-v2-evolution-of-a-globally-distributed-key-value-store-part-1/)

[13] ClickHouse Documentation. *Distributed Table Engine*. [https://clickhouse.com/docs/reference/engines/table-engines/special/distributed](https://clickhouse.com/docs/reference/engines/table-engines/special/distributed)

[14] John Graham-Cumming, Cloudflare Blog. *Details of the Cloudflare outage on July 2, 2019* (2019-07-12). [https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)

[15] Google SRE Workbook. *Configuration Design and Best Practices*. [https://sre.google/workbook/configuration-design/](https://sre.google/workbook/configuration-design/)

[16] Cloudflare Blog. *Cloudflare service outage June 12, 2025* (2025-06-12). [https://blog.cloudflare.com/cloudflare-service-outage-june-12-2025/](https://blog.cloudflare.com/cloudflare-service-outage-june-12-2025/)

[17] Cloudflare Blog. *Post-mortem on Cloudflare Control Plane and Analytics Outage* (2023-11-04). [https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)

[18] Cloudflare Blog. *Defending the Internet: how Cloudflare blocked a monumental 7.3 Tbps DDoS attack* (2025-06-24). [https://blog.cloudflare.com/defending-the-internet-how-cloudflare-blocked-a-monumental-7-3-tbps-ddos/](https://blog.cloudflare.com/defending-the-internet-how-cloudflare-blocked-a-monumental-7-3-tbps-ddos/)

[19] Rust Clippy Documentation. *Clippy Lints (`unwrap_used` / `expect_used`)*. [https://clippy.rust-lang.org/master/index.html](https://clippy.rust-lang.org/master/index.html)

[20] Becky Weiss, Mike Furr, Amazon Builders' Library. *Static stability using Availability Zones*. [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

---

上一篇：[PM-04](./04-cloudflare-2022-spine-bgp.md) · 下一篇：[PM-06](./06-aws-s3-2017-typo-restart.md) · [目录](./README.md)
