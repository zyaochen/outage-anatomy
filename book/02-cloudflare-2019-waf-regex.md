# PM-02｜控制面与全球路由｜Cloudflare 2019 WAF 事故：一条正则如何耗尽全球边缘 CPU

> 2019 年 7 月 2 日 13:42 UTC，一条处于仅记录不拦截（simulate）模式的跨站脚本（XSS）检测规则，经由全球配置分发系统在数秒内抵达 Cloudflare 遍布 180 余座城市的边缘节点。随后的 27 分钟里，全球承载 HTTP 与 HTTPS 业务的全部 CPU 核心被钉死在接近 100%，全网流量最高暴跌 82%，访问者普遍遭遇 `502 Bad Gateway`；而把一次秒级可断的规则误发拖成半小时全球中断的，是重构误删的 CPU 保护、跳过灰度的直推流程，以及与边缘数据面共域自锁的认证和控制台。

## 核心结论

这起持续 27 分钟的全球中断，把安全规则、正则运行时、边缘代理、控制面分发与可观测性五层系统之间的隐性耦合暴露无遗。跨层审视，五条核心判断值得沉淀进架构评审基线：

- **「不拦截」绝不等于「零成本」：`simulate` 模式只跳过阻断动作，仍会在同步热路径上完整执行正则匹配**：涉事规则意在监测内联 JavaScript 相关的 XSS 攻击，团队特意以 `simulate` 模式上线收集误报率 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。但在 LuaJIT 嵌入 NGINX 的同步执行模型里，每条进入规则链的 HTTP 请求都必须跑完正则匹配；一旦规则包含 `.*(?:.*=.*)` 式的相邻贪婪通配符，回溯引擎在非匹配载荷上的计算量呈立方级暴涨，直接吃光全部计算核心 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[3]](https://blog.cloudflare.com/cloudflares-new-waf-compiling-to-lua/) [[4]](https://github.com/openresty/lua-nginx-module)。
- **在非抢占事件循环与排队论拐点叠加下，不到 1% 的触发请求即可压垮边缘主机并制造 80% 以上的 502 跌落**：由 `calc/02.py` 示意排队模型核算，在常态利用率 40% 的 32 核主机上，若病态回溯均值耗时 250 ms，仅需 0.602% 的请求命中就会把 CPU 推至 100%；命中比例升至 4.62%–5.18% 时，可持续吞吐塌陷至供给流量的 18%–20%，尚有余力的前端 Web 服务器因连不上 HTTP 处理进程而集中返回 `502 Bad Gateway`，复现 Cloudflare 实测的 80%–82% 流量损失 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[5]](https://datatracker.ietf.org/doc/html/rfc9110)。
- **事故根源于 11 项防线同日收敛失守，而非孤立的正则笔误**：Cloudflare 首席技术官 John Graham-Cumming 在复盘中列出 11 项叠加缺陷——数周前一次降耗重构误删了正则 CPU 保护；旧版 PCRE 引擎缺乏线性时间保证；CI 只测检出率与误报率而无 CPU 性能剖析；标准操作规程（SOP）允许日常规则绕过动物机房灰度直推全球；回滚流程需完整跑两遍构建耗时过长；加上告警与状态页滞后及工具自锁，才酿成全球停机 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **为抵御中心失联设计的秒级 KV（Quicksilver），在缺灰度校验时会反向充当异常配置加速器**：Quicksilver 以平均每秒 350 次变更、p99 仅 2.29 秒的速度同步全球 180 多座城市，赋予节点断联静态自治能力 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[6]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/)。当 60 天多达 476 次的日常规则变更（每 3 小时一次）与零日应急共享同一条直推通道时，异常配置在 3 秒内同步毒化全网，局部自治对全域共因毫无招架之力。
- **控制面「内部系统复用生产环境」叠加安全凭据静默过期，在止血关头亲手锁死逃生门**：工程师 14:00 UTC 锁定 WAF、14:02 UTC 拍板触发全球停用开关（global terminate），却因 Cloudflare Access、内部控制台、Jira 与构建系统本身走自家边缘而无法认证，且部分 SRE 因久未登录控制台被安全策略自动禁用凭据，启用冷门旁路多耗 5 分钟至 14:07 UTC 才止血 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。事后从 PCRE 迁向受 RE2 启发的 DFA 引擎并最终以 Rust 与 WireFilter 重写 WAF，才把运行时风险降维为算法不变量 [[7]](https://blog.cloudflare.com/making-the-waf-40-faster/) [[8]](https://blog.cloudflare.com/new-cloudflare-waf/) [[9]](https://github.com/cloudflare/wirefilter)。

| 档案维度 | 核心事实与一手口径 |
|---|---|
| 发生日期与 UTC 窗口 | 2019-07-02 13:42 UTC 推送触发，14:07 UTC 执行 WAF 全球停用，14:09 UTC 全球 CPU 与流量复常（核心中断 27 min）；14:52 UTC 完成单城双测后全网重开 WAF（WAF 停用 45 min） [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 影响范围 | Cloudflare 全球 180+ 城市核心反向代理、CDN、WAF，以及经由边缘的客户 Dashboard、API 与内部 Access、Jira、构建系统；流量最高跌落 82%（事中通报 80%），广泛返回 `502 Bad Gateway` [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 跨越基础设施层 | Security（WAF 规则与 Access 认证） → Runtime（NGINX / LuaJIT / PCRE 回溯引擎） → Edge（180+ 城市边缘代理与 502 前端） → Control（Quicksilver 秒级分发、灰度 SOP 与 Global Terminate 开关） → Observability（合成拨测、全局流量告警与 `strace`/CPU 实机剖析） |
| 直接触发源 | 一条 `simulate` 模式 XSS 托管规则含回溯子式 `.*(?:.*=.*)`，通过 CI 功能测试后经 Quicksilver 一步推送全球 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 核心放大器 | 重构误删正则 CPU 保护 + 非抢占事件循环遇立方级回溯致全核 ~100% 饱和 + Quicksilver p99 2.29 s 同步放大至全网 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[6]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/) [[4]](https://github.com/openresty/lua-nginx-module) |
| 恢复瓶颈 | 初期 15 min 怀疑新型全网攻击；常规回滚需双次完整构建过慢；Access 随边缘宕机且部分 SRE 凭据过期，启用冷门旁路多耗 5 min [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 一手复盘与后续披露 | Cloudflare 2019-07-02 初步通报 [[1]](https://blog.cloudflare.com/cloudflare-outage/) 与 2019-07-12 完整复盘 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)；2020-07-01 PCRE→DFA 迁移复盘 [[7]](https://blog.cloudflare.com/making-the-waf-40-faster/)；2021-03-29 Rust/WireFilter 新 WAF [[8]](https://blog.cloudflare.com/new-cloudflare-waf/) |

---

## 第 1 章 · 事发前架构与潜伏脆弱点

Cloudflare 上一次全球性大中断还要追溯到 2013 年 3 月 3 日——当时一条异常 BGP Flowspec 规则同步下发至 23 座数据中心的边缘路由器，导致全网在 09:47 UTC 掉线 [[10]](https://blog.cloudflare.com/todays-outage-post-mortem-82515/)。此后六年，节点从 23 座扩展到 180 余座城市，峰值 HTTP 流量攀升至每秒 1,400 万次以上，全网再未发生全局停机 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[6]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/)。

六年平稳运转掩盖了边缘运行时、配置分发与运维控制面之间悄然累积的三条隐性耦合。拆开事发前的系统拓扑，才能看清一条百余字符的正则为何能在三分钟内把全球核心网络压进 502。

### 1.1 边缘代理、Lua WAF 与 Quicksilver 全球分发底座

2019 年 7 月事发时，Cloudflare 边缘节点上承载 L7 HTTP/HTTPS 代理、缓存与安全过滤的基石是定制化 NGINX 与 OpenResty 栈 [[3]](https://blog.cloudflare.com/cloudflares-new-waf-compiling-to-lua/) [[4]](https://github.com/openresty/lua-nginx-module)。早在 2013 年，John Graham-Cumming 便主导将原本运行在 Apache `mod_security` 中的旧 WAF 重写为嵌入 NGINX 的 Lua WAF：在请求处理的 `access` 阶段经 `access_by_lua` 调用编译后的 Lua 规则模块，逐项解析方法、路径、请求头与请求体变量，最终由 `ngx.exit()` 决定放行（200）或拦截（403） [[3]](https://blog.cloudflare.com/cloudflares-new-waf-compiling-to-lua/) [[7]](https://blog.cloudflare.com/making-the-waf-40-faster/)。

为同时兼容 ModSecurity 语法（如 OWASP 核心规则集）与自研规则语言，编译流水线把数千条托管规则（事后全量排查共 3,868 条）先转译为统一 JSON 中间表示，再编译成 LuaJIT 字节码；执行前对变量做 `urlDecode`、`lowercase` 等转换，并借助字节/子串预过滤（pre-filtering）尽可能跳过明显不命中的规则 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[3]](https://blog.cloudflare.com/cloudflares-new-waf-compiling-to-lua/) [[7]](https://blog.cloudflare.com/making-the-waf-40-faster/)。但一旦进入模式匹配阶段，底层依赖的是传统回溯型 PCRE 正则引擎 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[11]](https://www.pcre.org/original/doc/html/pcreapi.html)。

在主机进程分层上，最外层的前端 Web 服务器负责终结公网连接并转发给后端的 HTTP/HTTPS 业务与 WAF 处理进程。当处理 HTTP/HTTPS 的全部 CPU 核心被钉死在 100% 时，外层前端服务器仍有空闲核，却迟迟拿不到上游响应，于是按 RFC 9110 第 15.6.3 节语义向全球访问者持续吐出 `502 Bad Gateway` 页面 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[5]](https://datatracker.ietf.org/doc/html/rfc9110)。

把 180 多座城市织成一张实时可编程网络的中枢，是自研分布式键值存储 Quicksilver。2015 年起 Cloudflare 用 Quicksilver 替代了难以支撑百城规模的 Kyoto Tycoon，统一分发客户配置、WAF 托管规则与 Workers 代码：每个边缘节点本地保留完整副本，即便与中心断联仍可独立服务；中心写入落盘后平均以每秒 350 次变更向全球复制，p99 仅需 2.29 秒即可触达世界各地的每一台主机 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[6]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/)。

![三条隐性耦合叠加：重构删保护机制、无界正则与秒级全局推送构成共因雷管](assets/02-cloudflare-2019-waf-regex/fig-01.svg)

如上图所示，三层组件各自高效，但叠加在一起时，三条潜伏脆弱点已连成一条直通全网停机的导火索。

### 1.2 潜伏脆弱点一：PCRE 无界回溯与降耗重构误删 CPU 保护

PCRE 采用基于递归或显式栈的回溯型 NFA 求值模型，为换取反向引用与环视等高级语法，放弃了最坏情况下的线性时间保证 [[12]](https://swtch.com/~rsc/regexp/regexp1.html) [[13]](https://swtch.com/~rsc/regexp/regexp2.html)。只要模式中出现重叠或嵌套的重复量词，引擎在匹配失败时会穷举所有子串切分方式，计算量随输入长度呈立方级（$`O(n^3)`$）乃至指数级（$`O(2^n)`$）暴涨。

Cloudflare 原本在 WAF 代码中设有防止正则过度占用 CPU 的保护机制（类似 PCRE 的 `match_limit` 步数上限） [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[11]](https://www.pcre.org/original/doc/html/pcreapi.html)。极具讽刺意味的是，就在事发数周前，团队为了压低 WAF 常态 CPU 消耗发起一次代码重构，过程中不慎删掉了这条 CPU 保护逻辑；由于测试套件没有专门验证「保护保护机制仍在生效」的回归用例，这次误删悄无声息地滑入了生产环境 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

同样缺位的是 CI 性能校验机制。规则仓库托管在内部 BitBucket，由 TeamCity 构建并跑完单元测试与海量 HTTP 请求样本，严格校验漏报率与误报率，却完全没有规则级 CPU 剖析与静态回溯检查；事后翻看构建日志，涉事规则在测试套件里甚至未引起总耗时波动 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

### 1.3 潜伏脆弱点二：日常规则借道零日快轨，绕过动物机房灰度

Cloudflare 对普通边缘软件建立了一套严谨的四级「动物机房（animal PoPs）」发布流水线 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)：

1. **DOG 机房（Dogfooding）**：仅承载 Cloudflare 员工自身流量的同构站点，零客户暴露前置排雷。
2. **PIG 机房（Guinea Pig）**：切入极小比例免费客户流量，检验真实公网载荷的多样性。
3. **Canary 机房（三座金丝雀站点）**：分布在全球不同区域的 3 座节点，混跑付费与免费客户流量。
4. **Global（全球全量）**：前三级全部验证通过后，按小时至天级节奏推向全球 180 多座城市。

但 WAF 托管规则刻意绕过了整套动物机房流程。背后的攻防现实非常紧迫：模糊测试工具普及后，漏洞 PoC 常在披露数小时内出现在 GitHub，2019 年 5 月 Cloudflare 正是靠 WAF 秒级全球推送抢在客户打补丁前拦下了 SharePoint 高危漏洞的在野利用；事发前 60 天内团队高频交付了 476 次规则变更（每 3 小时一次） [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。缺陷在于，SOP 把「抢救零日攻击的紧急快道」设成了「所有常规规则变更的默认车道」——哪怕 7 月 2 日这条规则仅处于收集误报率的 `simulate` 模式，也获准一步直推 Quicksilver；且当时的回滚预案要求把完整 WAF 构建重跑两遍，远追不上 2.29 秒扩散完成的异常配置 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

### 1.4 潜伏脆弱点三：内部复用生产环境式边缘自依赖与控制面凭据静默过期

第三条隐患藏在止血通道上。Cloudflare 把自家零信任认证服务 Access、内部管理控制台、Jira、构建系统以及面向外部客户的 Dashboard 和 API 全部架设在自家边缘代理之后 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。当边缘 HTTP/HTTPS 代理全线返回 502 时，Access 随之瘫痪，SRE 既登不进内部控制台去按「全球停用 WAF」开关，也查不到 Jira 变更记录。雪上加霜的是，内部控制台启用了一项防闲置安全特性——久未登录的成员凭据会被自动禁用；平时这看似符合最小权限原则，在 P0 应急关头却叠加极少演练的旁路流程，把本应数秒完成的开关动作生生卡住了 5 分钟 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

---

## 第 2 章 · 逐分钟全栈时间线

本章严格依据 Cloudflare 2019 年 7 月 2 日初步说明 [[1]](https://blog.cloudflare.com/cloudflare-outage/) 与 7 月 12 日详细复盘 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) 还原全栈时间线。精确到分钟的 UTC 时刻均直接取自一手官方记载；未公开到精确秒级的内部过程一律以区间或「机制推演」标明，绝不杜撰假时间戳。

![13:42 秒级推送 3 分钟内击穿全球边缘，Access 自锁将止血拉长至 27 分钟](assets/02-cloudflare-2019-waf-regex/fig-02.svg)

### 2.1 第一阶段：合规合入、绿灯构建与 2.29 秒全球毒化（2019-07-02 13:31–13:45 UTC）

这起事故最刺痛工程团队的事实是：在 13:42 UTC 之前，流程里的每一步都「完全正确」，没有任何人违规绕过审批 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

- **13:31 UTC（一手记录：Cloudflare）**：防火墙团队一名工程师将通过评审获批的 Pull Request 合并进 BitBucket，为 WAF 托管规则新增一条针对内联 JavaScript 跨站脚本（XSS）的 `simulate` 模式规则（只记日志不拦截），内嵌正则表达式 `(?:(?:\"|'|\]|\}|\\|\d|(?:nan|infinity|true|false|null|undefined|symbol|math)|\`|\-|\+)+[)]*;?((?:\s|-|~|!|{}|\|\||\+)*.*(?:.*=.*)))` [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **13:37 UTC（一手记录：Cloudflare）**：TeamCity 完成规则构建，跑完单元测试及海量 HTTP 请求的检出率与误报率校验，未见构建耗时异常，给出绿灯 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **13:42 UTC（一手记录：Cloudflare）**：自动化流程生成含发布/回滚计划与直推 SOP 链接的 Jira CR 单，TeamCity 经 Quicksilver 自动推向全球 180 多座城市 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。按 Quicksilver 常态 p99 2.29 秒延迟（机制推演），数秒内全球边缘主机便已加载该规则。
- **13:42–13:45 UTC（一手事实 + 相对窗口）**：真实公网流量中含引号、数字或常见字面量前缀但缺失 `=` 的长载荷瞬间触发立方级回溯，承载 HTTP/HTTPS 处理的全部 CPU 核心逼近 100%；尚有余力的前端 Web 服务器连不上处理进程，开始向全球客户端集中返回 `502 Bad Gateway`，全网流量骤降 80%（最差时跌落 82%） [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **13:45 UTC（一手记录：Cloudflare）**：部署三分钟后，首条 PagerDuty 寻呼触发——来自数百项外部 WAF 合成功能拨测之一；随后大量端到端失败告警、全局流量下跌告警、广泛 502 报告与全球 PoP CPU 耗尽告警接踵而至 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

### 2.2 第二阶段：全员应急、三路锁责与 Access 自锁（13:45–14:07 UTC）

告警响起后的 22 分钟清晰拆成「15 分钟辨真伪」「2 分钟拍板」与「5 分钟破自锁」三段。

- **13:45–14:00 UTC（一手记录：Cloudflare）**：24×7 全球值班 SRE 团队立刻定级 P0 并拉通工程管理层与系统工程团队；伦敦办公室正在主会场举行的内部技术分享被当场打断，工程师悉数涌入大会议室并接入全球连线 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。CTO John Graham-Cumming 手表收到告警后冲回工位，途中获解决方案工程负责人告知已丢失 80% 流量。因公司此前从未经历全球齐步 CPU 耗尽，初期团队一度怀疑遭遇新型全网攻击；同时全局流量告警触发偏慢、状态页更新滞后，加上客户 Dashboard 和 API 同走边缘而失效，外部客户一度完全失明 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **14:00 UTC（一手记录：Cloudflare）**：三路独立现场证据同时锁定 WAF 为罪魁祸首并排除外部攻击——性能团队从线上主机拉出实时 CPU 数据直指 WAF；另一名工程师用 `strace` 交叉确认；第三支团队在错误日志中发现 WAF 异常报错 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **14:02 UTC（一手记录：Cloudflare）**：鉴于常规回滚需完整跑两遍 WAF 构建过慢，应急组提议动用内建的「全球停用（global terminate）」一键摘除 WAF 托管规则集，全员看向 CTO，方案随即拍板 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **14:02–14:07 UTC（一手记录：Cloudflare）**：止血在此被自家系统反锁整整 5 分钟——Cloudflare Access 随边缘宕机导致无法登录内部控制台、Jira 与构建系统，且部分 SRE 久未登录控制台触发凭据自动禁用。团队被迫翻出平时疏于演练的旁路通道，直至 14:07 UTC 才成功执行全球 WAF 停用 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

### 2.3 第三阶段：2 分钟全网复常与 43 分钟单城双测重开（14:07–14:52 UTC）

- **14:09 UTC（一手记录：Cloudflare）**：全球停用发出仅 2 分钟，全球边缘 CPU 与流量即回落至预期常态，持续 27 分钟的核心中断结束；期间其余防护机制保持运行 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **14:09–14:52 UTC（一手记录：Cloudflare）**：团队审阅涉事 PR 并回滚规则，随后在单一城市摘除付费客户流量，仅留小股流量先后做「反面测试（确认确为该变更致障）」与「正面测试（验证回滚后 CPU 稳定）」 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **14:52 UTC（一手记录：Cloudflare）**：达到 100% 把握后全球重开 WAF 托管规则集，WAF 停用空窗总计 45 分钟（14:07–14:52 UTC） [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

| UTC 时刻（2019-07-02） | 观测层 | 事实记录 | 证据类型与来源 |
|---|---|---|---|
| 13:31 | Control / Security | 合并获批 XSS 规则 PR（`simulate` 模式），含 `.*(?:.*=.*)` | 一手官方记录 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 13:37 | Control / CI | TeamCity 构建并通过单元测试与 HTTP 功能集，无耗时异常 | 一手官方记录 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 13:42 | Control / Edge | TeamCity 经 Quicksilver（p99 2.29 s）一步推送全球 180+ 城市 | 一手官方记录 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 13:42–13:45 | Runtime / Edge | 全球 HTTP/HTTPS 核心 CPU 逼近 100%，前端返 502，流量跌 80%–82% | 一手事实 + 相对窗口 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 13:45 | Observability | 首条 PagerDuty 寻呼触发（外部 WAF 合成拨测），随即全局告警暴发 | 一手官方记录 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 13:45–14:00 | Observability / Ops | 定级 P0、中断伦敦分享、初期怀疑新型攻击，客户控制台与 API 失联 | 一手官方记录 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 14:00 | Runtime / Obs | 实机 CPU 数据 + `strace` + WAF 错误日志三路锁定 WAF，排除攻击 | 一手官方记录 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 14:02 | Control / Ops | 因常规回滚需双次完整构建过慢，拍板触发 `global terminate` | 一手官方记录 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 14:02–14:07 | Security / Control | Access 随边缘失效且部分 SRE 凭据过期，启用冷门旁路耗时 5 min | 一手官方记录 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 14:07–14:09 | Control / Edge | 14:07 执行全球停用；14:09 全球 CPU 与流量复常（核心中断 27 min） | 一手官方记录 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |
| 14:09–14:52 | Control / Security | 回滚 PR 并在单城摘除付费流量做正反双测；14:52 全球重开 WAF | 一手官方记录 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) |

---

## 第 3 章 · 跨层级联放大与止血受阻机理

把一条规则的局部计算缺陷放大为全球 180 多座城市同时跌落 80% 流量的，是三组跨层耦合的物理与控制机理。本章结合独立复算脚本 `calc/02.py` 做定量拆解，一手官方口径与示意微观参数严格区隔。

![PCRE 贪婪回溯把单核事件循环钉死在 100%，同步锁死前端代理与止血入口](assets/02-cloudflare-2019-waf-regex/fig-03.svg)

### 3.1 机理一：从 `.*(?:.*=.*)` 的立方级回溯到 Thompson NFA 线性时间

涉事规则的完整正则表达式如下 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)：

```text
(?:(?:\"|'|\]|\}|\\|\d|(?:nan|infinity|true|false|null|undefined|symbol|math)|\`|\-|\+)+[)]*;?((?:\s|-|~|!|{}|\|\||\+)*.*(?:.*=.*)))
```

前半段匹配常见 JavaScript 字面量、数字、引号与标点，在普通 HTTP 表单、Cookie、JSON 与查询串中极易命中；真正的计算黑洞藏在末尾 `.*(?:.*=.*)`——去掉非捕获分组 `(?:...)` 后即等价于相邻双重贪婪通配符 `.*.*=.*`，且前面紧邻另一组无界量词 `(?:\s|-|~|!|{}|\|\||\+)*` [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

在 PCRE 回溯求值模型下，遇到 `x=x` 时第一个 `.*` 先贪婪吞尽整串，第二个 `.*` 匹配空串，试图匹配 `=` 失败后逐格回退，让两个 `.*` 轮流瓜分字符。Cloudflare 用 Perl `Regexp::Debugger` 实测：`x=x` 耗费 23 步，`x=xx` 增至 33 步，`x=xxx` 升至 45 步，`x=` 后接 20 个 `x` 飙升至 555 步；若输入根本不含 `=`（例如 20 个纯 `x`），引擎必须从每个起始偏移穷举两段 `.*` 的全部切分组合才肯认输，步数暴涨到 4,067 步 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。若末尾再多一个分号成为 `.*.*=.*;`，哪怕改成惰性量词 `.*?.*?=.*?;`，在 `x=` 加 20 个 `x` 上依然消耗 5,353 步 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

对非锚定 `.*.*=.*` 在不含 `=` 的 $`n`$ 字节字符串上的切分状态对做精确计数：在起始偏移 $`s \in [0, n]`$（剩余长度 $`m = n - s`$）处，两段 `.*` 探索 $`\sum_{i=0}^{m}(m-i+1) = \frac{(m+1)(m+2)}{2}`$ 组切分；对所有偏移求和即得立方级闭式：

$$T_{\text{BT}}(n) = \sum_{m=0}^{n} \frac{(m+1)(m+2)}{2} = \binom{n+3}{3} = \frac{(n+1)(n+2)(n+3)}{6} = \Theta(n^3)$$

当 $`n=20`$ 时，$`\binom{23}{3} = 1,771`$ 组状态对，乘以每次尝试约 2.3 条引擎指令恰好落入 Perl 实测的 4,067 步量级。

与之对立的是 Ken Thompson 于 1968 年提出、并由 Russ Cox 在 2007–2010 年系统化并工程落地为 Google RE2 与 Rust `regex` 的有限自动机路线 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[12]](https://swtch.com/~rsc/regexp/regexp1.html) [[14]](https://swtch.com/~rsc/regexp/regexp3.html) [[15]](https://github.com/google/re2) [[16]](https://docs.rs/regex/latest/regex/)。Thompson NFA 为 `.*.*=.*` 构造 5 个状态，每读入一个字节便同步推进当前全部活跃状态集合——无论两段 `.*` 存在多少等价切分，全部折叠进同一状态集合 `{1, 2}`，把最坏时间锁死在 $`O(m \cdot n)`$；叠加 RE2 与 Rust `regex` 的惰性 DFA 状态缓存后，每个字节只需一次查表，稳定在 $`O(n)`$ [[14]](https://swtch.com/~rsc/regexp/regexp3.html) [[17]](https://github.com/rust-lang/regex)。而在 Russ Cox 经典的指数级反例 $`a?^n a^n`$ 匹配 $`a^n`$ 中，回溯路径高达 $`2^n`$（$`n=29`$ 为 536,870,912 条路径，Perl 耗时超 60 秒；$`n=30`$ 破 10.74 亿条），Thompson NFA 仍仅需微秒级 [[12]](https://swtch.com/~rsc/regexp/regexp1.html)。

下表为 `calc/02.py` Model 1 的精确状态计数与示意耗时对照（示意假设：回溯单状态评估 10 ns，缓存命中 DFA 单字节查表 2 ns）：

| 输入长度 $`n`$（Bytes） | 回溯切分状态数 $`\binom{n+3}{3}`$ | Thompson NFA 状态转移次 | 回溯 / NFA 步数倍率 | 示意回溯耗时（10 ns/步） | 示意 DFA 耗时（2 ns/B） |
|---|---|---|---|---|---|
| 20 | 1,771 | 40 | 44.3× | 0.0177 ms | 0.000040 ms |
| 100 | 176,851 | 200 | 884.3× | 1.7685 ms | 0.000200 ms |
| 250 | 2,667,126 | 500 | 5,334.3× | 26.6713 ms | 0.000500 ms |
| 500 | 21,084,251 | 1,000 | 21,084.3× | 210.8425 ms | 0.001000 ms |
| 1,000 | 167,668,501 | 2,000 | 83,834.3× | 1,676.6850 ms | 0.002000 ms |
| 2,000 | 1,337,337,001 | 4,000 | 334,334.3× | 13,373.3700 ms | 0.004000 ms |

在 20 字节短单元测试里，回溯只花 0.0177 ms，CI 日志自然风平浪静；但真实 HTTP 请求头或表单一旦拉长到 500–1,000 字节，单次匹配耗时便跃升至 0.21–1.68 秒，比缓存 DFA 慢出十万倍以上。而若数周前的重构未误删 PCRE 保护（如设置示意 `match_limit = 10,000`），1,000 字节最坏耗时也会在 0.1 ms 被截断，比放任自旋低 16,766.9 倍 [[11]](https://www.pcre.org/original/doc/html/pcreapi.html) [[18]](https://www.pcre.org/current/doc/html/pcre2api.html)。

### 3.2 机理二：非抢占事件循环、排队论拐点与 80%–82% 的 502 雪崩

为什么少数包含特定字符模式的请求变慢，就能把同机绝大多数无辜请求拖入 `502 Bad Gateway`？答案在于运行时调度模型与多核排队论的叠加放大。

在运行时侧，Lua WAF 经 OpenResty `lua-nginx-module` 跑在 NGINX 单线程事件循环 Worker 内 [[3]](https://blog.cloudflare.com/cloudflares-new-waf-compiling-to-lua/) [[4]](https://github.com/openresty/lua-nginx-module)。协程让出依赖异步 I/O，而进入 C 层 PCRE 正则求值后完全不可抢占；只要单条请求占用某颗核心自旋 250 ms 以上，该核心上复用的成百上千条正常连接便全部冻结在事件队列里。

用 `calc/02.py` Model 2 构建一台示意 32 核 HTTP/WAF 主机（微观参数均明标「示意」，目标对齐 ~100% CPU 与 80%–82% 流量跌落）：设供给流量 $`\lambda = 12,800\text{ RPS}`$（400 RPS/核），常态单请求服务时间 $`s_0 = 1.0\text{ ms}`$，稳态 CPU 利用率 $`\rho_0 = 0.40`$（留有 60% 余量）。当比例 $`p`$ 的请求触发病态回溯且示意均值耗时 $`s_{\text{bad}} = 250\text{ ms}`$ 时，混合服务时间与利用率满足：

$$E[S] = (1 - p)\,s_0 + p\,s_{\text{bad}}, \qquad \rho(p) = \frac{\lambda\,E[S]}{c}$$

在 $`\rho(p) < 1`$ 区间内，多服务台 Erlang-C 公式给出等待概率 $`P_W`$ 与均值排队延迟：

$$W_q = \frac{P_W \cdot E[S]}{c\,(1 - \rho)}$$

一旦 $`E[S]`$ 跨过饱和线 $`s_{\text{sat}} = c / \lambda = 2.50\text{ ms}`$ 令 $`\rho(p) \ge 1`$，可持续吞吐塌缩至 $`\mu_{\max} = c / E[S]`$，超出部分在前端 Web 服务器超时后化为 `502 Bad Gateway`，理论丢弃率为 $`L(p) = 1 - 1/\rho(p)`$ [[5]](https://datatracker.ietf.org/doc/html/rfc9110)。

| 触发回溯流量占比 $`p`$ | 混合均值服务时间 $`E[S]`$ | CPU 利用率 $`\rho`$ | 单机最大可持续吞吐 | $`M/M/32`$ 均值排队延迟 $`W_q`$ | 理论 502 流量跌落比例 |
|---|---|---|---|---|---|
| 0.00%（基线） | 1.000 ms | 0.400 | 32,000.0 RPS | 0.000 ms | 0.00% |
| 0.20% | 1.498 ms | 0.599 | 21,361.8 RPS | 0.001 ms | 0.00% |
| 0.40% | 1.996 ms | 0.798 | 16,032.1 RPS | 0.049 ms | 0.00% |
| 0.50% | 2.245 ms | 0.898 | 14,253.9 RPS | 0.310 ms | 0.00% |
| 0.55% | 2.370 ms | 0.948 | 13,505.0 RPS | 0.970 ms | 0.00% |
| 0.58% | 2.444 ms | 0.978 | 13,092.2 RPS | 2.928 ms | 0.00% |
| 0.60% | 2.494 ms | 0.998 | 12,830.8 RPS | 31.949 ms | 0.00% |
| 1.00% | 3.490 ms | 1.396 | 9,169.1 RPS | 无穷大（积压超时） | 28.37% |
| 2.00% | 5.980 ms | 2.392 | 5,351.2 RPS | 无穷大（积压超时） | 58.19% |
| 4.00% | 10.960 ms | 4.384 | 2,919.7 RPS | 无穷大（积压超时） | 77.19% |
| 4.80% | 12.952 ms | 5.181 | 2,470.7 RPS | 无穷大（积压超时） | 80.70% |

两个反直觉的相变结论跃然纸上：第一，尽管常态冗余高达 60%，只需 $`p_{\text{crit}} = 0.602\%`$ 的流量命中回溯即可把整机打满 100%，且 $`p`$ 从 0.50% 微增到 0.60% 时排队延迟暴涨 103 倍（0.310 ms → 31.949 ms）；第二，命中比例仅需达到 4.62%–5.18%，即便其余约 95% 的请求完全正常，前端依然被迫丢弃 80%–82% 的流量返回 502 [[1]](https://blog.cloudflare.com/cloudflare-outage/) [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。参照 Quicksilver 架构文给出的 1,400 万 HTTP RPS 峰值口径 [[6]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/)，按示意均值 1,000 万 RPS 折算，27 分钟（1,620 秒）内 80% 流量损失对应约 129.6 亿次失败请求（示意估算），客户端重试与用户刷新则把饱和状态死死锁在高原上。

### 3.3 机理三：高速一致性分发击穿静态自治，控制面自锁拉长止血尾巴

把单机饱和同步复制到 180 多座城市的，是 Quicksilver 与直推 SOP 构成的「零隔离同步异常配置」机制。

![Quicksilver 2.29 秒同步半径覆盖 180+ 城市，令边缘静态自治在规则异常配置下失效](assets/02-cloudflare-2019-waf-regex/fig-04.svg)

边缘本地保存配置副本以实现断联静态自治（static autonomy），能完美抵御中心宕机或链路闪断，却对合法签发、秒级同步的异常配置毫无防御力 [[6]](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/) [[19]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。Quicksilver p99 2.29 秒的同步速度比首条外部拨测告警（13:45 UTC，距发布 180 秒）快出近两个数量级 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

放到年化运维频次下看，这种暴露近乎必然。按 `calc/02.py` Model 3 对 60 天 476 次 WAF CR 的折算，平均每 3.03 小时即上线一次变更，年化约 2,895.7 次 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。哪怕每次变更的示意漏网概率只有 $`q_{\text{CR}} = 0.05\%`$，无灰度全球直推下一年内至少爆发一次全局故障的概率仍高达：

$$P_{\text{year}} = 1 - (1 - 0.0005)^{2895.7} \approx 76.5\%$$

而只要串联两道各具 99% 拦截力的独立校验机制（例如 CI CPU 性能剖析 + 线性引擎或分层灰度），年化事故概率就会从 76.5% 骤降到 0.0145%（降低超 5,000 倍）。

再拆解实际 27 分钟恢复耗时（`calc/02.py` Model 3）：13:42→13:45 告警延迟 3 min（11.1%），13:45→14:00 辨别攻击与 WAF 归因 15 min（55.6%），14:00→14:02 拍板停用 2 min（7.4%），14:02→14:07 Access 自锁与凭据过期翻找旁路 5 min（18.5%），14:07→14:09 开关生效恢复仅 2 min（7.4%） [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。真正止血只用 2 分钟，其余 25 分钟全部消耗在发现滞后、归因盲区与自我锁门之上。

---

## 第 4 章 · 反事实推演

通过五个关键时间锚点的反事实推演，可以精确标定每一道独立保护机制能把级联链条截断在哪一层、将爆炸半径压缩多少，以及引入的真实代价与新失效模式。

![五个反事实锚点对照：从架构评审到止血旁路，每一道独立保护机制都能截断 80% 跌落](assets/02-cloudflare-2019-waf-regex/fig-05.svg)

### 4.1 锚点一（T-1 年 · 引擎底座）：提前迁至 RE2 / Rust DFA 线性自动机

若在事发前就已完成从 PCRE 到 Google RE2 或 Rust `regex` 线性引擎的迁移 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[15]](https://github.com/google/re2) [[16]](https://docs.rs/regex/latest/regex/)，同一条 `.*(?:.*=.*)` 即使一步推向全网也会在 Runtime 层被直接消音——1,000 字节非匹配载荷耗时压至微秒级，爆炸半径归零。但算法降维伴随两类实打实的工程代价：一是舍弃反向引用和环视语法，须重写不兼容的历史规则（Cloudflare 事后人工审查了全部 3,868 条规则） [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)；二是 DFA 状态缓存会显著放大内存占用——Cloudflare 在 2020 年 7 月公开证实，初版多线程未共享正则缓存的 DFA 实现耗用了惊人内存，直到落地跨线程共享缓存才解决隐患，最终在均值 CPU 持平下压低了 p95/p99 尾延迟 [[7]](https://blog.cloudflare.com/making-the-waf-40-faster/)。

### 4.2 锚点二（T-数周 · 重构评审）：保留 PCRE `match_limit` 并加回归单测

若数周前的降耗重构配有专门回归单测——注入已知立方/指数回溯正则并断言必须在步数上限（如示意 `match_limit = 10,000` [[11]](https://www.pcre.org/original/doc/html/pcreapi.html)）内中止——误删保护会在代码评审即被拦截，7 月 2 日单次最坏匹配被截断在 0.1 ms，全网零 502。但运行时步数截断自带 `fail-open` 与 `fail-close` 两难：选择放行会给攻击者留下靠超长载荷逃逸检测的绕过面（漏报），选择拦截则会在误匹配正常流量时把「全网 502」变成「全网误杀 403」，因此只宜作过渡期备用保护。

### 4.3 锚点三（T-5 min · 13:37 UTC CI 校验机制）：增加规则级 CPU 剖析与静态回溯检测

若 TeamCity 在 13:37 UTC 不仅跑攻防功能测试，还对当次新增规则运行静态重叠量词检测及 1–4 KiB 非匹配载荷 CPU 剖析（Cloudflare 事后将其定为 7 月 19 日前落地的整改项 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)），涉事 PR 会当场红灯拒发，零生产暴露。其边界在于长载荷全量压测会拉长构建周期（须改为增量重点剖析以免拖慢零日应急），且合成语料无法穷尽真实互联网的全部畸形载荷，不能替代下游灰度。

### 4.4 锚点四（T+0 · 13:42 UTC 发布编排）：日常规则强制走 DOG → PIG → Canary 灰度

若 SOP 严格区隔日常迭代与零日热修，要求这条 `simulate` 模式规则走完动物机房灰度并配 CPU/502 自动中止回滚 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) [[20]](https://sre.google/workbook/canarying-releases/)，以「全球流量分钟损失（GTM = 暴露客户流量占比 × 错误率 × 持续分钟数）」度量，`calc/02.py` Model 3 对照如下：

| 发布与止血情景 | 拦截所在层级 | 暴露客户流量占比 | 预计暴露时长 | 全球流量分钟损失（GTM） | 爆炸半径缩减比例（倍数） |
|---|---|---|---|---|---|
| 实际 2019-07-02 全球直推 | Global（180+ PoP） | 100.0% | 27.0 min | 21.6000 | 0.000%（1.0× 基线） |
| 全球直推 + 快告警 + 带外开关 | Global（4 min 止血） | 100.0% | 4.0 min | 3.2000 | 85.185%（6.8×） |
| 分层灰度止步 Canary（示意） | Canary（3 座 PoP） | 2.0% | 7.0 min | 0.1120 | 99.481%（192.9×） |
| 分层灰度止步 PIG（示意） | PIG（1 座免费 PoP） | 0.2% | 7.0 min | 0.0112 | 99.948%（1,928.6×） |
| 分层灰度止步 DOG（示意） | DOG（仅员工 PoP） | 0.0% | 5.0 min | 0.0000 | 100.000%（零客户影响） |

即便 DOG 员工流量未触发 XSS 载荷、故障漏至 PIG（0.2%）或三座 Canary（2%），5 分钟检出加 2 分钟自动回滚仍能把爆炸半径压低 192.9 倍至 1,928.6 倍。代价是日常规则全球生效从数秒拉长至数十分钟，须为真实零日攻击保留经双人审批且带自动 CPU 熔断的紧急快道。

### 4.5 锚点五（T+20 min · 14:02 UTC 止血通道）：带外开关、快速告警与指针回滚

若前四道防线全失，但平时已落实：60 秒内把全局流量跌落自动关联最近 Quicksilver 变更告警、`global terminate` 与鉴权完全脱离自家边缘 [[19]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)、应急硬件凭据免静默过期且定期演练、规则回滚改用不可变版本指针秒级切换而非双次完整重构建 [[21]](https://sre.google/sre-book/release-engineering/)，则 27 分钟可压缩 85.2% 至约 4 分钟（GTM 降至 3.2）。其代价是需要独立维护一套跨云带外控制面与高审计等级的应急身份体系。

---

## 第 5 章 · 回归 SRE 正传的工程落点

事故后的 20 个月内，Cloudflare 兑现了从底层引擎到发布编排的彻底重构：先恢复 CPU 保护、审计全部 3,868 条规则并补齐 CI 性能剖析 [[2]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)；随后于 2019 年 7 月底将正则内核从 PCRE 迁至受 RE2 启发的 DFA 引擎并调优跨线程共享缓存 [[7]](https://blog.cloudflare.com/making-the-waf-40-faster/)；2021 年 3 月正式发布基于 Rust 与开源 WireFilter 的新一代 WAF，以原生规则集版本控制、秒级回滚与线性复杂度承载日均 570 亿次（每秒 65 万次）攻击拦截 [[8]](https://blog.cloudflare.com/new-cloudflare-waf/) [[9]](https://github.com/cloudflare/wirefilter)。下图汇总通用选型决策流，并把每一层问题精确映射回 SRE 正传对应章节。

![边缘规则引擎与秒级推送防线选型：何时用线性自动机、何时强制分层灰度与带外开关](assets/02-cloudflare-2019-waf-regex/fig-06.svg)

### 5.1 安全、运行时与边缘层：用线性复杂度不变量根治 ReDoS

- **应用边界 WAF 规则安全变更与灰度熔断**：参见 `SEC-17` [应用边界防护与规则安全变更：WAF 正则回溯（ReDoS）打满 CPU、令牌桶限流、机器人对抗与规则灰度熔断](https://zyaochen.github.io/sre-security/17-waf-bot-edge-guardrails/)，系统梳理规则静态复杂度校验机制、`fail-open`/`fail-close` 权衡与规则级 CPU 熔断器。
- **正则回溯与解析器 CPU 耗尽机理及运行时保护机制**：参见 `RT-12` [正则回溯、模板与解析器 CPU 耗尽：ReDoS 机制、深嵌套载荷与安全解析保护机制](https://zyaochen.github.io/sre-runtime/12-regex-parsers-cpu-dos/)，对照 PCRE 回溯栈与 RE2/Rust `regex` 惰性 DFA，给出跨语言选型清单、共享缓存内存上限核算与 `match_limit`/`depth_limit` 回归单测范式。
- **边缘 L7 WAF、Bot 防护与 DDoS 清洗自锁防护**：参见 `EDGE-11` [边缘 L7 WAF、Bot 防护与 DDoS 清洗：规则误杀、ReDoS 自锁与清洗容量过载](https://zyaochen.github.io/sre-edge/11-edge-waf-bot-ddos-mitigation/)，覆盖 `simulate` 与 `block` 模式统一的资源配额隔离、预过滤降耗及前端代理与 WAF 进程间背压保护。

### 5.2 控制面与变更编排层：封顶秒级推送半径并解耦止血开关

- **配置秒级推送与异常配置防护**：参见 `CTL-13` [配置秒级推送与异常配置防护：分阶段推送、配置校验、最后已知良好版本与全局开关](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/)，针对 Quicksilver 型秒级 KV 落地不可变版本指针秒级回滚、最后已知良好版本（LKG）备用保护及应急通道与日常通道物理隔离。
- **功能开关与熔断开关反自锁架构**：参见 `CTL-16` [功能开关与熔断开关：评估一致性、开关依赖、过期开关清理与开关系统自身故障](https://zyaochen.github.io/sre-control/16-feature-flags-kill-switch/)，直击 14:02–14:07 UTC Access 与凭据自锁痛点，给出脱离边缘数据面的独立带外 Kill Switch 拓扑、应急硬件凭据防闲置策略与常态切换演练。
- **渐进发布、排队论拐点与变更治理**：参见 `CTL-14` [渐进发布控制器：Argo Rollouts 与 Flagger 分析阶段、自动回滚判据与回滚本身的风险](https://zyaochen.github.io/sre-control/14-progressive-delivery-controllers/)、`CTL-02` [排队论给控制器的约束：利特尔定律、利用率拐点、尾延迟放大与滞后信号](https://zyaochen.github.io/sre-control/02-queueing-for-controllers/) 与 `SRE-09` [变更是头号故障源：发布、灰度、回滚与冻结](https://zyaochen.github.io/sre-runbook/09-change-management/)，落实动物机房分波权重、$`M/M/c`$ 饱和拐点自动止损阈值与零日快道双人审批。

### 5.3 观测与排障层：消除 15 分钟归因盲区与独立状态面

- **观测系统自身的独立故障域与带外告警**：参见 `OBS-05` [观测系统自身的独立故障域：Dead Man's Switch 心跳、带外控制面解耦、断网逃生通道与公开监控失明复盘](https://zyaochen.github.io/sre-observability/05-meta-monitoring-plane/)，消除全局流量下跌告警迟滞、状态页人工延迟与客户 Dashboard/API 同域失明。
- **全集群持续性能剖析**：参见 `OBS-14` [全集群持续性能剖析：PMU 硬件采样、Frame Pointer vs DWARF/ORC/eBPF 栈回溯、JIT 符号化与低开销证明](https://zyaochen.github.io/sre-observability/14-continuous-profiling-ebpf/)，把 14:00 UTC 人工登机抓 CPU 数据和 `strace` 升级为常驻低开销 eBPF/PMU 连续火焰图，将归因从 15 分钟压进秒级。

| 事故暴露的脆弱环节 | 所属基础设施层 | 精确回链 SRE 正传章节 | 核心工程手段 |
|---|---|---|---|
| `.*(?:.*=.*)` 引发 PCRE 立方回溯且 `simulate` 照跑全量 | Security / Runtime | `RT-12` / `SEC-17` / `EDGE-11` | 迁至 RE2/Rust DFA、跨线程共享缓存、过渡期强绑 `match_limit` 单测 |
| 0.6%–5% 触发流量经非抢占事件循环钉死全核并致 80% 502 | Runtime / Edge / Ctrl | `EDGE-11` / `CTL-02` / `RT-12` | Worker 级 CPU 预算熔断、前缀预过滤、排队利用率拐点自动降级 |
| 非紧急规则借 Quicksilver p99 2.29 s 跳过动物机房直推全球 | Control / Security | `CTL-13` / `CTL-14` / `SRE-09` | CI CPU 剖析、强制 DOG→PIG→Canary、版本指针秒级回滚、零日快道审批 |
| Access/Jira/API 随边缘自锁 + SRE 凭据静默过期 | Security / Control | `CTL-16` / `OBS-05` | 脱离边缘的带外 Kill Switch 与鉴权、应急硬件凭据、旁路常态演练 |
| 15 min 怀疑攻击、靠人工实机 CPU 数据与 `strace` 锁责 | Observability | `OBS-14` / `OBS-05` | 全集群常驻持续火焰图、变更流与流量陡降自动关联、自动化状态页 |

---

## 参考文献

[1] John Graham-Cumming, "Cloudflare outage caused by bad software deploy (updated)", Cloudflare Blog, 2019-07-02 [https://blog.cloudflare.com/cloudflare-outage/](https://blog.cloudflare.com/cloudflare-outage/)

[2] John Graham-Cumming, "Details of the Cloudflare outage on July 2, 2019", Cloudflare Blog, 2019-07-12 [https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)

[3] John Graham-Cumming, "CloudFlare's new WAF: compiling to Lua", Cloudflare Blog, 2013-08-23 [https://blog.cloudflare.com/cloudflares-new-waf-compiling-to-lua/](https://blog.cloudflare.com/cloudflares-new-waf-compiling-to-lua/)

[4] OpenResty, "lua-nginx-module: Embed the Power of Lua into NGINX HTTP Servers", GitHub [https://github.com/openresty/lua-nginx-module](https://github.com/openresty/lua-nginx-module)

[5] R. Fielding, M. Nottingham, and J. Reschke, "RFC 9110: HTTP Semantics (Section 15.6.3: 502 Bad Gateway)", IETF, 2022-06 [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[6] Geoffrey Plouviez, "Introducing Quicksilver: Configuration Distribution at Internet Scale", Cloudflare Blog, 2020-03-30 [https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/](https://blog.cloudflare.com/introducing-quicksilver-configuration-distribution-at-internet-scale/)

[7] Miguel de Moura, "Making the WAF 40% faster", Cloudflare Blog, 2020-07-01 [https://blog.cloudflare.com/making-the-waf-40-faster/](https://blog.cloudflare.com/making-the-waf-40-faster/)

[8] Michael Tremante, "A new Cloudflare Web Application Firewall", Cloudflare Blog, 2021-03-29 [https://blog.cloudflare.com/new-cloudflare-waf/](https://blog.cloudflare.com/new-cloudflare-waf/)

[9] Cloudflare, "wirefilter: An execution engine for Wireshark-like filters written in Rust", GitHub [https://github.com/cloudflare/wirefilter](https://github.com/cloudflare/wirefilter)

[10] Matthew Prince, "Today's Outage Post Mortem", Cloudflare Blog, 2013-03-03 [https://blog.cloudflare.com/todays-outage-post-mortem-82515/](https://blog.cloudflare.com/todays-outage-post-mortem-82515/)

[11] Philip Hazel, "PCRE Native API Specification (`pcre_extra` and `match_limit`)", PCRE Documentation [https://www.pcre.org/original/doc/html/pcreapi.html](https://www.pcre.org/original/doc/html/pcreapi.html)

[12] Russ Cox, "Regular Expression Matching Can Be Simple And Fast (but is slow in Java, Perl, PHP, Python, Ruby, ...)", swtch.com, 2007-01 [https://swtch.com/~rsc/regexp/regexp1.html](https://swtch.com/~rsc/regexp/regexp1.html)

[13] Russ Cox, "Regular Expression Matching: the Virtual Machine Approach", swtch.com, 2009-12 [https://swtch.com/~rsc/regexp/regexp2.html](https://swtch.com/~rsc/regexp/regexp2.html)

[14] Russ Cox, "Regular Expression Matching in the Wild", swtch.com, 2010-03 [https://swtch.com/~rsc/regexp/regexp3.html](https://swtch.com/~rsc/regexp/regexp3.html)

[15] Google, "RE2: A fast, safe, thread-friendly alternative to backtracking regular expression engines", GitHub [https://github.com/google/re2](https://github.com/google/re2)

[16] Andrew Gallant et al., "Crate `regex` Documentation", docs.rs [https://docs.rs/regex/latest/regex/](https://docs.rs/regex/latest/regex/)

[17] Rust Project Developers, "rust-lang/regex: Linear-time Regular Expression Engine in Rust", GitHub [https://github.com/rust-lang/regex](https://github.com/rust-lang/regex)

[18] Philip Hazel, "PCRE2 Native API Specification (`pcre2_set_match_limit` and `pcre2_set_depth_limit`)", PCRE2 Documentation [https://www.pcre.org/current/doc/html/pcre2api.html](https://www.pcre.org/current/doc/html/pcre2api.html)

[19] Becky Weiss and Mike Furr, "Static stability using Availability Zones", AWS Builders' Library, 2019-12-05 [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[20] Betsy Beyer, Niall Richard Murphy, David K. Rensin, Kent Kawahara, and Stephen Thorne, "Canarying Releases", The Site Reliability Workbook, Google SRE [https://sre.google/workbook/canarying-releases/](https://sre.google/workbook/canarying-releases/)

[21] Dinah McNutt, "Release Engineering", Site Reliability Engineering, Google SRE [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

---

上一篇：[PM-01](./01-meta-2021-bgp-lockout.md) · 下一篇：[PM-03](./03-fastly-2021-edge-503.md) · [目录](./README.md)
