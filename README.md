# 世界级生产事故解剖录

- 在线阅读：<https://zyaochen.github.io/outage-anatomy/>
- 目录入口：[`book/README.md`](./book/README.md)（`PM-00`）
- 交互游乐场：<https://zyaochen.github.io/outage-anatomy/playground/>，全书 **22 起真实事故 100% 覆盖**「原护栏 vs 拔护栏」双曲线反事实实验（Tab 01–08 保留 8 起独立实验并兼容 `?tab=0..7` 链接；Tab 09 收录云与数据 6 案；Tab 10 收录边缘·设施·AI 8 案；Tab 11 为 22 起五阶段全景剧场，支持任意节点一键直跳与 `?tab=X&idx=Y` 深链），全部定量公式与指标取自 `calc/01.py`–`calc/22.py`，配 11 枚挑战徽章，纯浏览器零依赖运行

一本面向大规模基础设施工程师的公开生产事故跨层解剖笔记。全书收录 2012–2025 年间的 **22 起世界级公开生产事故** 与 **1 篇全景分类学总索引**（`PM-01` 至 `PM-23`，另加总览 `PM-00`，合计约 **72.2 万字**），配套 **138 张** 纯标准库生成的 Excalidraw 手绘风矢量图、**22 份** 可直接运行复算的纯 Python 定量模型（`calc/01.py`–`calc/22.py`）、**400 条次** 公开一手与经典文献引用，以及覆盖 12 本 SRE 正传 93 个唯一章节的 **184 条双向回链**。

## 这本书写什么、不写什么

- **写什么**：
  - 逐分钟还原 22 起跨越网络、边缘、控制面、存储、机房供电消防、操作系统内核与大模型推理栈的真实中断，讲清每一层原本用于救火的正向护栏如何在全域共因下发生负面放大。
  - 每篇固定走完五段式解剖：事发前架构与潜伏脆弱点 → 逐分钟全栈 UTC 时间线 → 跨层级联放大与止血受阻机理（配 `calc/NN.py` 定量复算）→ 多时间锚点反事实推演（含工程代价与新失效模式）→ 回归 12 本 SRE 正传的工程落点。
  - 在索引卷 [PM-23](./book/23-cascade-taxonomy-index.md) 提炼横跨 14 年的 12 类系统性放大器与自锁模式、12 本 SRE 正传双向反查总表，以及 60 分钟团队桌面演练规程。
- **不写什么**：
  - 不重复编写冗长的值班排障 Runbook、Prometheus 告警规则或内核参数手册；具体工程防线直接回链至十二卷 SRE 正传对应章节。
  - 不展开分布式协议的纯数学证明与开源源码逐行对比；这类内容归在姊妹编外卷 [分布式算法演进录](https://zyaochen.github.io/distributed-algorithms/)。

## 全书 23 篇目录总表

| 阶段 | 篇号 | 标题 | 复算脚本 |
|---|---|---|---|
| 总览 | PM-00 | [世界级生产事故解剖录：地图、篇目与阅读路径](./book/README.md) | — |
| 控制面与全球路由 | PM-01 | [Meta 2021 全球断联：骨干命令、BGP 撤回与物理自锁](./book/01-meta-2021-bgp-lockout.md) | `calc/01.py` |
| 控制面与全球路由 | PM-02 | [Cloudflare 2019 WAF 事故：一条正则如何耗尽全球边缘 CPU](./book/02-cloudflare-2019-waf-regex.md) | `calc/02.py` |
| 控制面与全球路由 | PM-03 | [Fastly 2021 全球 503：单客户有效配置如何引爆潜伏缺陷](./book/03-fastly-2021-edge-503.md) | `calc/03.py` |
| 控制面与全球路由 | PM-04 | [Cloudflare 2022 19 机房断流：Spine BGP 策略顺序与灰度盲区](./book/04-cloudflare-2022-spine-bgp.md) | `calc/04.py` |
| 控制面与全球路由 | PM-05 | [Cloudflare 2025 特征文件翻倍：权限变更、代理恐慌与误判 DDoS](./book/05-cloudflare-2025-bot-feature.md) | `calc/05.py` |
| 云底座与区域雪崩 | PM-06 | [AWS S3 2017 区域中断：运维笔误、超长冷重启与状态页自依赖](./book/06-aws-s3-2017-typo-restart.md) | `calc/06.py` |
| 云底座与区域雪崩 | PM-07 | [AWS Kinesis 2020 扩容崩塌：全连接线程撞墙与跨服务连坐](./book/07-aws-kinesis-2020-threads.md) | `calc/07.py` |
| 云底座与区域雪崩 | PM-08 | [AWS us-east-1 2021 内部网络拥塞：自动扩缩风暴与监控失明](./book/08-aws-useast1-2021-network-auto.md) | `calc/08.py` |
| 云底座与区域雪崩 | PM-09 | [AWS us-east-1 2025 DNS 竞态：DynamoDB 空解析与 EC2 控制面雪崩](./book/09-aws-useast1-2025-dynamodb-dns.md) | `calc/09.py` |
| 云底座与区域雪崩 | PM-10 | [Google Cloud 2025 全球崩溃：空字段策略复制与跨云边缘连坐](./book/10-gcp-2025-service-control.md) | `calc/10.py` |
| 数据面与亚稳态 | PM-11 | [GitHub 2018 43 秒闪断：跨洋光缆抖动如何演变为 24 小时 MySQL 脑裂](./book/11-github-2018-split-brain.md) | `calc/11.py` |
| 数据面与亚稳态 | PM-12 | [GitLab.com 2017 误删主库：五道备份防线为何在关键时刻集体失灵](./book/12-gitlab-2017-db-backup-fail.md) | `calc/12.py` |
| 数据面与亚稳态 | PM-13 | [Slack 2021 复工瘫痪：TGW 丢包、反向缩容与资源供给亚稳态](./book/13-slack-2021-tgw-metastable.md) | `calc/13.py` |
| 数据面与亚稳态 | PM-14 | [Roblox 2021 73 小时大停机：Consul 流式竞争、BoltDB 膨胀与遥测死锁](./book/14-roblox-2021-consul-73h.md) | `calc/14.py` |
| 数据面与亚稳态 | PM-15 | [Google Cloud 与 UniSuper 2024 删云：空白参数隐式 TTL 与双区共毁](./book/15-gcp-unisuper-2024-deletion.md) | `calc/15.py` |
| 设施内核与变更 | PM-16 | [Cloudflare 2023 PDX-04 断电：十台柴发齐跳下的控制面与数据面解耦考验](./book/16-cloudflare-2023-pdx04-power.md) | `calc/16.py` |
| 设施内核与变更 | PM-17 | [Google Cloud 2023 巴黎机房火灾：水冷漏水、电池起火与 Spanner 跨区共因](./book/17-gcp-paris-2023-water-fire.md) | `calc/17.py` |
| 设施内核与变更 | PM-18 | [CrowdStrike 2024 全球蓝屏：内核态通道文件越界与 850 万终端自锁](./book/18-crowdstrike-2024-kernel-bsod.md) | `calc/18.py` |
| 设施内核与变更 | PM-19 | [Knight Capital 2012 45 分钟崩盘：单机漏发、休眠标志复活与回滚放大](./book/19-knight-capital-2012-deploy.md) | `calc/19.py` |
| 云原生与 AI 时代 | PM-20 | [Datadog 2023 监控失明：systemd 自动更新抹除 Cilium 路由与云 API 耗尽](./book/20-datadog-2023-systemd-blind.md) | `calc/20.py` |
| 云原生与 AI 时代 | PM-21 | [OpenAI 2024 集群瘫痪：遥测配置压垮 K8s 控制面与集群 DNS 失联](./book/21-openai-2024-k8s-telemetry.md) | `calc/21.py` |
| 云原生与 AI 时代 | PM-22 | [Anthropic 2025 静默劣化：上下文误路由、硬件异常与编译错误绕过 5xx 告警](./book/22-anthropic-2025-silent-degrade.md) | `calc/22.py` |
| 索引与分类学 | PM-23 | [跨事故级联图谱、12 类系统性放大器与 SRE 正传反查总表](./book/23-cascade-taxonomy-index.md) | — |

## 怎么复算与本地校验

仓库内所有工具与复算脚本均只依赖 Python 3 标准库，无需安装第三方包即可运行。

```bash
# 1. 运行跨事故通用算术汇总 CLI（12 个跨层放大器模型，支持 --json）
python3 tools/arith.py --all

# 2. 运行任意一篇事故的独立定量复算模型（支持 --json 输出）
python3 calc/01.py
python3 calc/09.py
python3 calc/22.py

# 3. 批量执行全部 22 份复算脚本自检
for f in calc/[0-9][0-9].py; do python3 "$f" >/dev/null || exit 1; done

# 4. 校验全部 138 张手绘 SVG 与 figures/*.json 字节一致且无几何碰撞
python3 tools/sketch_svg.py --check

# 5. 运行全书结构、引用 1:1 对账、图题与文风门禁
python3 tools/check_book.py --all

# 6. 运行工具与站点钩子单元测试
python3 -m unittest discover -s tools
python3 -m unittest discover -s docs-site

# 7. 本地预览在线阅读版
pip install -r docs-site/requirements.txt
mkdocs serve
```

## SRE 正传十二书与编外体系

本仓与《分布式算法演进录》共同构成十二卷 SRE 正传之外的编外深度阅读体系：

- **SRE 正传十二书**：
  [SRE-RunBook](https://zyaochen.github.io/sre-runbook/) ·
  [SRE-Network](https://zyaochen.github.io/sre-network/) ·
  [SRE-System](https://zyaochen.github.io/sre-system/) ·
  [SRE-Data](https://zyaochen.github.io/sre-data/) ·
  [SRE-Security](https://zyaochen.github.io/sre-security/) ·
  [SRE-Observability](https://zyaochen.github.io/sre-observability/) ·
  [SRE-Control](https://zyaochen.github.io/sre-control/) ·
  [SRE-Facility](https://zyaochen.github.io/sre-facility/) ·
  [SRE-AI Infra](https://zyaochen.github.io/sre-ai-infra/) ·
  [SRE-Runtime](https://zyaochen.github.io/sre-runtime/) ·
  [SRE-Platform](https://zyaochen.github.io/sre-platform/) ·
  [SRE-Edge](https://zyaochen.github.io/sre-edge/)
- **编外体系**：
  [分布式算法演进录](https://zyaochen.github.io/distributed-algorithms/)（算法演进与企业源码分叉） ·
  **世界级生产事故解剖录**（本仓：跨层生产事故解剖与正传反查） ·
  [SRE 架构评审与故障推演](https://zyaochen.github.io/sre-review-drills/)（50 题开放推演与标尺） ·
  [可靠性形式化验证与故障仿真](https://zyaochen.github.io/reliability-verification/)（9 套 TLA+ × 10 个 DES 仿真） ·
  [生产故障现场取证与排障实录](https://zyaochen.github.io/sre-debugging-labs/)（18 案现场取证与 `tools/forensics.py`）

## 限制

- **公开资料边界**：书中所有事故时间线、影响面与根因均只采用公开官方复盘、执法文件与权威第三方观测；未公开的内部拓扑、精确容量余量或故障率参数不作臆测，用于定量推演的假设参数在正文与 `calc/NN.py` 中一律标明「示意」。
- **模型而非压测**：`calc/01.py` 至 `calc/22.py` 是帮助理解级联拐点与量级差异的离散算术模型，不替代真实集群的混沌演练与压力测试。
- **时效与版本演进**：涉事云平台与开源组件的默认行为在事后大多已做架构加固，正文均保留事发当时的基线版本与一手来源，落地改造前请对照目标系统当前文档复核。
- **本地渲染预览**：`tools/sketch_svg.py --preview` 导出本地 PNG 依赖本机 Chrome/Chromium；日常生成 SVG、运行 `--check` 与 CI 检查均零外部依赖。

## 许可

[MIT](./LICENSE)。正文引用的公开事故报告、学术论文与标准文档版权归原作者所有。
