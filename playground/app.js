/* ==========================================================================
   世界级生产事故解剖录 · 手绘交互游乐场 · Modules
   11 个 Tab、覆盖全书全部 22 起生产事故：
   - Tab 01–08（data-tab 0..7）：8 起独立反事实双曲线实验（向后兼容旧分享链接）
   - Tab 09（data-tab 8）：云与数据 6 案实验室（PM-08/09/10/12/14/15）
   - Tab 10（data-tab 9）：边缘·设施·AI 8 案实验室（PM-03/04/05/17/18/20/21/22）
   - Tab 11（data-tab 10）：22 起事故五阶段全景剧场（每起一键直跳对应实验）
   所有公式、曲线锚点与指标文案均严格取自 calc/01.py–calc/22.py 与对应正文。
   ========================================================================== */
(function () {
  "use strict";

  const PG = window.PG;
  const { awardBadge } = PG;
  const {
    $, esc, f1, toneVar,
    sketchLine, sketchArrow, sketchRect, sketchCircle,
    svgText, measureApprox, wrapSvg,
    renderStatusCard, renderExplainer,
    setCaption, setPlaybackUI, stopPlayback,
  } = PG;

  /* =========================================================================
     一、Tab 01–08：原 8 起独立事故反事实模型（?tab=0..7 完全兼容）
     ========================================================================= */

  const STANDALONE_OUTAGES = [
    {
      id: "meta",
      badgeId: "cut_meta",
      no: "PM-01",
      title: "Meta 2021-10-04 BGP 全局断联（5h45m）",
      short: "骨干命令触发全局 BGP 撤销与带外自锁",
      chapter: "01-meta-2021-bgp-lockout",
      guard: "独立带外 OOB + 5 波次阶梯恢复",
      cutLabel: "拔出独立 OOB（同网耦合自锁）",
      tone: "red",
      xMin: 1,
      paramMax: 360,
      defaultX: 120,
      xLabel: "故障发生后经过时间（min）",
      xFmt: (v) => `${v} min`,
      yLabel: "全球骨干与核心服务恢复进度（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: true,
      guardCurve: (t) => 100 / (1 + Math.exp(-(t - 38) / 5)),
      cutCurve: (t) => 100 / (1 + Math.exp(-(t - 330) / 9)),
      meta: { window: "345 min (5h45m)", drop: "1.21 万亿人分", oob: "独立 OOB 50 min (-85.5%)" },
      calcRef: "calc/01.py（Model 2 五波次恢复 / Model 3 OOB 解耦 MTTR）",
      explainerTitle: "独立带外 OOB 到底省下了哪 295 分钟？",
      chapterTitle: "PM-01 复盘",
      blurb: "审计命令误断骨干容量并触发 BGP 全局撤回后，远程管理面与门禁同时依赖内部骨干，工程师被迫物理赶赴机房手动切回（345 min）。独立 OOB 与 5 波次阶梯恢复（每波功耗爬坡 ≤2.25 MW/min）可把 MTTR 压至 50 min（-85.5%）。",
    },
    {
      id: "waf",
      badgeId: "cut_waf",
      no: "PM-02",
      title: "Cloudflare 2019-07-02 WAF 正则耗尽 CPU（27 min）",
      short: "合法语法回溯正则 + Quicksilver 全球直推",
      chapter: "02-cloudflare-2019-waf-regex",
      guard: "Canary 2% 灰度隔离 + 回溯上限",
      cutLabel: "拔出灰度与回溯上限直推 180+ PoP",
      tone: "amber",
      xMin: 1,
      paramMax: 60,
      defaultX: 48,
      xLabel: "触发回溯正则的请求占比（0.1%–6.0%）",
      xFmt: (v) => `${(v / 10).toFixed(1)}%`,
      yLabel: "全球边缘 502 丢包率（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (x) => {
        const p = x / 1000;
        const es = (1 - p) * 1.0 + p * 250.0;
        const cap = 32000 / es;
        const loss = cap >= 12800 ? 0 : (1 - cap / 12800) * 100;
        return loss * 0.02;
      },
      cutCurve: (x) => {
        const p = x / 1000;
        const es = (1 - p) * 1.0 + p * 250.0;
        const cap = 32000 / es;
        return cap >= 12800 ? 0 : (1 - cap / 12800) * 100;
      },
      meta: { window: "27 min (21.6 GTM)", drop: "p_crit=0.602% 撞 CPU 墙", push: "3 PoP Canary 降 192.9x" },
      calcRef: "calc/02.py（Model 2 M/M/32 饱和 / Model 3 Canary 压降）",
      explainerTitle: "为什么 0.6% 的请求就能打满全球 32 核？",
      chapterTitle: "PM-02 复盘",
      blurb: "无锚点正则 .*.*=.* 呈三次方回溯，单次慢请求从 1 ms 膨胀至 250 ms；在 M/M/32（12,800 RPS）下仅需 0.602% 触发率即可打满 CPU，4.8% 触发率即造成 80.7% 的 502 丢包。先经 3 个 Canary PoP（2% 流量）并加回溯上限，可把全球损失压缩 192.9 倍。",
    },
    {
      id: "aws_s3",
      badgeId: "cut_aws_s3",
      no: "PM-06",
      title: "AWS S3 2017-02-28 错字删节点与冷重启（4h17m）",
      short: "运维命令误输摘除量击穿最小存活水位",
      chapter: "06-aws-s3-2017-typo-restart",
      guard: "10 台/分限速 + 750 台存活地板",
      cutLabel: "拔出速率限制与水位地板直删",
      tone: "purple",
      xMin: 10,
      paramMax: 600,
      defaultX: 550,
      xLabel: "单次命令误输入待摘除节点数（台 / 共 1000 台）",
      xFmt: (v) => `${v} 台`,
      yLabel: "索引子系统有效可用容量（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: true,
      guardCurve: (x) => Math.max(75, 100 - Math.min(x, 250) / 10),
      cutCurve: (x) => {
        const raw = Math.max(0, 100 - x / 10);
        return raw >= 60 ? raw : raw * Math.exp(-(60 - raw) / 6);
      },
      meta: { window: "257 min (221m+36m)", trigger: "误输 550 台 (55x)", impact: "SHD 盲区 120 min" },
      calcRef: "calc/06.py（Model 1 冷重启 / Model 3 CLI 限速与水位地板）",
      explainerTitle: "为什么水位地板比人眼复核更可靠？",
      chapterTitle: "PM-06 复盘",
      blurb: "原计划摘除 10 台，误输导致摘除 550 台（55 倍），43.6 秒内即击穿 600 台崩溃地板并引发长达 221 分钟索引冷重启与 36 分钟放置子系统长尾（状态页同步失明 120 分钟）。单批上限 25 台 + 10 台/分限速 + 750 台硬地板可在零人工中止下守住 75% 容量不触发重启。",
    },
    {
      id: "knight",
      badgeId: "cut_knight",
      no: "PM-19",
      title: "Knight Capital 2012-08-01 45 分钟亏损 $4.6 亿",
      short: "8 台漏发 1 台 + 回滚反向放大 8 倍",
      chapter: "19-knight-capital-2012-deploy",
      guard: "盘前 $10M 硬熔断 + 不可变镜像校验",
      cutLabel: "拔出盘前熔断（人工漏发 + T+15m 反向回滚）",
      tone: "amber",
      xMin: 1,
      paramMax: 45,
      defaultX: 30,
      xLabel: "开盘后经过时间（min）",
      xFmt: (v) => `T+${v} min`,
      yLabel: "累计实现亏损（百万美元 $M）",
      yMax: 480,
      yUnit: " $M",
      higherIsBetter: false,
      guardCurve: (t) => Math.min(10, t * 1.804),
      cutCurve: (t) => (t <= 15 ? t * 1.804 : 15 * 1.804 + (t - 15) * 14.431),
      meta: { speed: "$10.22M/min ($170.4k/s)", window: "45 min · $460M", scope: "1/8 漏发 → 8/8 回滚" },
      calcRef: "calc/19.py（Model 1 T+15m 8x 回滚 / Model 3 $10M 盘前熔断）",
      explainerTitle: "为什么 T+15 min 的回滚反而把失血放大 8 倍？",
      chapterTitle: "PM-19 复盘",
      blurb: "8 台 SMARS 服务器手工拷包漏掉 1 台，新路由标志唤醒了旧代码里的休眠测试路径；T+15 min 紧急回滚其余 7 台反而让 8/8 全部进入失控发单（失血速率从 $1.80M/min 飙至 $14.43M/min，45 min 累计 $460M）。若配备 $10M 盘前硬熔断，可在 58.7 秒（按均速）内自动截停，保住 97.8% 资金。",
    },
    {
      id: "kinesis",
      badgeId: "cut_kinesis",
      no: "PM-07",
      title: "AWS Kinesis 2020-11-25 全连接线程撞墙（17h8m）",
      short: "全网状通信 O(N) 线程扩张撞穿 32,768 上限",
      chapter: "07-aws-kinesis-2020-threads",
      guard: "16 单元化隔离（爆炸半径 6.25%）",
      cutLabel: "拔出单元化（单体全网状共享一池）",
      tone: "teal",
      xMin: 10,
      paramMax: 90,
      defaultX: 81,
      xLabel: "前端集群规模（1,000–9,000 台）",
      xFmt: (v) => `${(v * 100).toLocaleString("en-US")} 台`,
      yLabel: "单机线程占 OS 上限比例（%，上限 32,768）",
      yMax: 120,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (x) => ((796 + 4 * ((x * 100) / 16)) / 32768) * 100,
      cutCurve: (x) => ((796 + 4 * (x * 100)) / 32768) * 100,
      meta: { window: "17h 8m (1028 min)", cliff: "N_crit=7,993 · 32,768 线程", cell: "16 单元降线程 91.5%" },
      calcRef: "calc/07.py（Model 1 全网状撞墙 / Model 2 16 单元化压降）",
      explainerTitle: "为什么扩容 3.2% 反而把整个区域打挂？",
      chapterTitle: "PM-07 复盘",
      blurb: "事发前 7,850 台前端已占满 32,196 线程（98.25% OS 上限）；小幅扩容至 8,100 台（+3.18%）跨越 N_crit=7,993，单机需 33,196 线程（101.3%）触发全集群 EAGAIN，并因冷重启限速拖出 17h8m 停机且连坐 CloudWatch。切分为 16 个独立单元后，单机仅用 2,824 线程（8.62%），爆炸半径压至 6.25%。",
    },
    {
      id: "slack",
      badgeId: "cut_slack",
      no: "PM-13",
      title: "Slack 2021-01-04 TGW 丢包与反向缩容亚稳态（3h43m）",
      short: "丢包打满 Worker → CPU 骤降触发反向缩容",
      chapter: "13-slack-2021-tgw-metastable",
      guard: "Worker 利用率扩缩 + 50% Panic 阈值",
      cutLabel: "拔出 Panic 护栏（CPU<30% 触发反向缩容）",
      tone: "red",
      xMin: 1,
      paramMax: 20,
      defaultX: 10,
      xLabel: "TGW 跨区链路丢包率（%）",
      xFmt: (v) => `${v}%`,
      yLabel: "集群有效吞吐 Goodput（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: true,
      guardCurve: (x) => Math.max(55, 100 - x * 1.6),
      cutCurve: (x) => 100 / (1 + Math.pow(x / 4.2, 2.1)),
      meta: { window: "3h 43m (223 min)", trigger: "14 min 扩 1,200 台撞 NOFILE", panic: "50% Panic 封顶 600 RPS" },
      calcRef: "calc/13.py（Model 1/1b 反向缩容 / Model 3 Panic Threshold）",
      explainerTitle: "为什么网络丢包会让自动扩缩反向减容？",
      chapterTitle: "PM-13 复盘",
      blurb: "TGW 丢包拉长 RPC 等待，256 个 Apache Worker 全部阻塞在 I/O 上，主机 CPU 反从 60% 跌至 14.3%（<30% 缩容线），触发每分钟 -8% 反向缩容；随后 14 分钟狂扩 1,200 台又打穿 provision-service NOFILE 与僵尸池。以 Worker 利用率替代 CPU 扩缩并加 50% LB Panic 阈值可阻止正反馈自锁。",
    },
    {
      id: "github",
      badgeId: "cut_github",
      no: "PM-11",
      title: "GitHub 2018-10-21 43 秒闪断演变为 24h11m 脑裂",
      short: "43s 跨洋抖动撞上 28s 自动切主",
      chapter: "11-github-2018-split-brain",
      guard: "中部 Witness 仲裁 + 60s Hold 门禁",
      cutLabel: "拔出 Witness 与 Hold（28s 盲目自动切主）",
      tone: "blue",
      xMin: 1,
      paramMax: 120,
      defaultX: 43,
      xLabel: "跨洋链路瞬时闪断时长（s）",
      xFmt: (v) => `${v} s`,
      yLabel: "误切主触发跨区数据分叉概率（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (s) => Math.min(10, (100 / (1 + Math.exp(-(s - 105) / 8))) * 0.12),
      cutCurve: (s) => 100 / (1 + Math.exp(-(s - 28) / 3.5)),
      meta: { outage: "43s 闪断 → 24h 11m", diverge: "2,600 孤儿事务 vs 120 万写入", gate: "60s Hold 误切降至 2.96%" },
      calcRef: "calc/11.py（Model 1 切主碰撞 / Model 3 三区 Witness 仲裁）",
      explainerTitle: "43 秒网络闪断为什么换来 24 小时恢复？",
      chapterTitle: "PM-11 复盘",
      blurb: "跨美东/美西光缆仅中断 43 秒，但 Orchestrator 默认 28 秒自动切主，在链路恢复前 15 秒把美西异步从库升为主库，造出 2,600 笔美东孤儿事务与 120 万笔美西新写入（461.5 倍不对称），被迫全量回灌 5 TB 备份。加入 60s Hold 退避与跨区人工/Witness 仲裁可彻底吸收 43 秒闪断。",
    },
    {
      id: "pdx04",
      badgeId: "cut_pdx04",
      no: "PM-16",
      title: "Cloudflare 2023-11-02 PDX-04 供电双链共因失效",
      short: "十台柴发共用保护母线 + Peukert UPS 缩水",
      chapter: "16-cloudflare-2023-pdx04-power",
      guard: "独立 2N 双链 + 满载放电校核（≥15m）",
      cutLabel: "拔出物理独立性（共母线 CCF + 满载老化电池）",
      tone: "green",
      xMin: 1,
      paramMax: 15,
      defaultX: 6,
      xLabel: "市电中断后经过时间（min，柴发切换窗 15 min）",
      xFmt: (v) => `${v} min`,
      yLabel: "UPS 剩余有效撑持电量（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: true,
      guardCurve: (t) => Math.max(0, 100 * (1 - Math.pow(t / 16.5, 1.25))),
      cutCurve: (t) => Math.max(0, 100 * (1 - Math.pow(t / 3.98, 1.25))),
      meta: { trigger: "10 台柴发共母线 CCF", detail: "名义 10m UPS 实持 3.98m", ccf: "控制面耦合劣化 667.9x" },
      calcRef: "calc/16.py（Model 1 Peukert 衰减 / Model 2/3 CCF 与控制面耦合）",
      explainerTitle: "名义 10 分钟 UPS 为什么 4 分钟就掉电？",
      chapterTitle: "PM-16 复盘",
      blurb: "10 台柴发共享同一接地保护母线（共因 β），市电跳闸后集体脱网；满载与电池老化（SoH=0.80, k=1.25）按 Peukert 定律把名义 10 min UPS 压缩至 3.98 min，距 15 min 切换窗短缺 11 min，且串联拖垮三机房控制面（可用性劣化 667.9 倍）。真 2N 物理隔离链与满载演练才能扛过切换窗。",
    },
  ];

  /* =========================================================================
     二、Tab 09：云与数据 6 案实验室（PM-08/09/10/12/14/15）
     ========================================================================= */

  const CLOUD_DATA_OUTAGES = [
    {
      id: "aws_2021_net",
      no: "PM-08",
      title: "AWS us-east-1 2021-12-07 内部网络拥塞与退避风暴",
      short: "桥接网 25x 重连风暴 + 同网探针失明误杀",
      chapter: "08-aws-useast1-2021-network-auto",
      guard: "Full Jitter 重试预算 + OOB 探针 + 洗牌分片",
      cutLabel: "拔出抖动与 OOB（同网探针 10 窗误摘除）",
      tone: "red",
      xMin: 1,
      paramMax: 50,
      defaultX: 30,
      xLabel: "内部桥接网络丢包率（%）",
      xFmt: (v) => `${v}%`,
      yLabel: "控制面探针误杀/失明节点比例（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (x) => Math.min(12, x * 0.18),
      cutCurve: (x) => 100 * (1 - Math.exp(-Math.pow(x / 26.0, 2.65))),
      meta: { window: "412 min (长尾 670m)", storm: "250k conn/s (25x 稳态)", guard: "OOB 55m · 洗牌分片 15m" },
      calcRef: "calc/08.py（Model 1 重连风暴 / Model 2 误杀率 / Model 3 洗牌分片）",
      explainerTitle: "为什么丢包 30% 会让 75.9% 的正常主机被误摘除？",
      chapterTitle: "PM-08 复盘",
      blurb: "失灵退避把桥接重连推至 250k conn/s（25x 稳态），打爆 NAT 表（3.75x 容量）；30% 丢包下同链路监控出现 19.3% 三周期盲区，10 窗误摘除高达 75.9%，触发 API Gateway 以 13.2 台/分自毁式回收。Full Jitter + 独立 OOB 监控 + B=16/k=2 洗牌分片可把 MTTR 从 412 min 压至 15–55 min。",
    },
    {
      id: "aws_2025_dns",
      no: "PM-09",
      title: "AWS us-east-1 2025-10-20 DynamoDB DNS 竞态雪崩",
      short: "3-AZ 异步 DNS Enactor 滞后 10 代误删空记录",
      chapter: "09-aws-useast1-2025-dynamodb-dns",
      guard: "单端点 CAS Fencing Token + 非空 RRset 门禁",
      cutLabel: "拔出 CAS 与非空门禁（异步 TOCTOU 竞态）",
      tone: "green",
      xMin: 1,
      paramMax: 10,
      defaultX: 5,
      xLabel: "3-AZ 异步 DNS Enactor 累计运行年限（年）",
      xFmt: (v) => `${v} 年`,
      yLabel: "累计触发空 RRset 删除竞态概率（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: () => 0,
      cutCurve: (y) => 100 * (1 - Math.exp(-0.15 * y)),
      meta: { window: "DDB 172m · 总计 872m", hazard: "λ=0.15/年 (5年 52.8%)", cascade: "DWFM 崩塌放大 5.07x" },
      calcRef: "calc/09.py（Model 1 TOCTOU 竞态 / Model 3 DWFM 5.07x 级联）",
      explainerTitle: "一次 10 分钟滞后如何引发 14 小时区域雪崩？",
      chapterTitle: "PM-09 复盘",
      blurb: "3-AZ 异步 Enactor 缺乏单调版本屏障，滞后 600s（10 代）即有 20% 条件概率把刚生效的新计划当旧记录清空，年化隐患 λ=0.15（5 年累计 52.8%）。DDB 失联 172 min 引爆 EC2 DWFM 租约队列崩溃与 Network Manager 积压，把总恢复拖长至 872 min（5.07x）。CAS Fencing Token + 非空 RRset 校验可将竞态清零。",
    },
    {
      id: "gcp_2025_sc",
      no: "PM-10",
      title: "Google Cloud 2025-06-12 空字段策略全局复制",
      short: "仅代码灰度但策略数据经 Spanner 5 秒击穿 40 区",
      chapter: "10-gcp-2025-service-control",
      guard: "策略分波次发布 + Schema 校验 + 熔断",
      cutLabel: "拔出数据灰度（全局 Spanner 同步复制）",
      tone: "amber",
      xMin: 1,
      paramMax: 60,
      defaultX: 15,
      xLabel: "空字段毒策略写入 Spanner 后经过时间（s）",
      xFmt: (v) => `${v} s`,
      yLabel: "全球受影响云区域占比（%，共 40 区域）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (t) => Math.min(2.5, 2.5 * (1 - Math.exp(-t / 1.5))),
      cutCurve: (t) => 100 * (1 - Math.exp(-t / 1.4)),
      meta: { window: "核心 180m · 长尾 449m", blast: "5s 击穿全球 40 区", guard: "策略分波熔断 ≤2.5% (40x)" },
      calcRef: "calc/10.py（Model 1 全局策略复制 / Model 2 惊群 +61m / Model 3 KV 90.2%）",
      explainerTitle: "代码做了区域灰度，为什么 5 秒仍打穿全球？",
      chapterTitle: "PM-10 复盘",
      blurb: "空字段策略绕过校验写入全局 Spanner，5 秒内同步至全球 40 个区域，直接击穿仅针对代码二进制的区域灰度（并发连坐 Cloudflare KV 报错 90.22%）；us-central1 无抖动惊群（4.2x 峰值）额外拖慢 61 分钟。将策略数据纳入分波发布与自动熔断，可把爆炸半径锁死在 1/40 区（2.5%，缩小 40 倍）。",
    },
    {
      id: "gitlab_2017",
      no: "PM-12",
      title: "GitLab.com 2017-01-31 误删主库与五道备份失灵",
      short: "300 GB 2 秒删空 · 五道未演练备份集体沉默",
      chapter: "12-gitlab-2017-db-backup-fail",
      guard: "月度自动恢复演练 + 死人开关 + 延迟从库",
      cutLabel: "拔出自动恢复演练（沉默腐烂 + 18% 共因）",
      tone: "purple",
      xMin: 1,
      paramMax: 24,
      defaultX: 12,
      xLabel: "距离上次真实恢复演练的间隔（月）",
      xFmt: (v) => `${v} 个月`,
      yLabel: "灾难发生时至少一道备份可用概率（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: true,
      guardCurve: () => 99.5,
      cutCurve: (m) => {
        const pSilent = 1 - Math.exp(-0.12 * m);
        const p4Ind = Math.pow(pSilent, 4);
        const pFail = 0.18 + (1 - 0.18) * p4Ind;
        return (1 - pFail) * 100;
      },
      meta: { window: "回灌 18h · RPO 6h", loss: "300 GB 删剩 4.5 GB", guard: "月度演练 99.5% · 延迟从库 33m" },
      calcRef: "calc/12.py（Model 1 五道备份腐烂 / Model 2 延迟从库 32.7x 提速）",
      explainerTitle: "宣称 99.999% 的五道备份为什么实战全哑火？",
      chapterTitle: "PM-12 复盘",
      blurb: "误删命令 1–2 秒清掉 98.5% 数据后，5 道备份因版本漂移、邮件静默与目录配置错误集体失效（仅靠 6 小时前手工快照硬扛 18 小时回灌）。模型显示无演练备份按 λ=0.12/月 沉默腐烂，12 个月后可用率跌至 54.2%、24 个月跌至 16.9%。周/月度自动还原演练 + 4h 延迟从库可守住 99.5% 恢复率并把 RTO 压至 33 min。",
    },
    {
      id: "roblox_2021",
      no: "PM-14",
      title: "Roblox 2021-10-28 73 小时大停机（BoltDB 写放大）",
      short: "88.6% 死页致 ~500x 写放大撞穿 Raft 1000ms 超时",
      chapter: "14-roblox-2021-consul-73h",
      guard: "BoltDB 在线压缩 + 16 单元分片隔离",
      cutLabel: "拔出压缩与分片（4.2 GiB 膨胀 + 7.8 MB freelist）",
      tone: "green",
      xMin: 50,
      paramMax: 99,
      defaultX: 96,
      xLabel: "Raft WAL 写入队列利用率 ρ（50%–99%）",
      xFmt: (v) => `ρ=${(v / 100).toFixed(2)}`,
      yLabel: "单次 Raft 提交排队延迟（ms，1000ms 触发选主）",
      yMax: 1500,
      yUnit: " ms",
      higherIsBetter: false,
      guardCurve: (x) => Math.min(1500, 0.433 / Math.max(0.01, 1 - x / 100)),
      cutCurve: (x) => Math.min(1500, 26.41 / Math.max(0.01, 1 - x / 100)),
      meta: { window: "72h 10m (诊断 47h+)", bloat: "4.2 GiB 88.6% 死页", guard: "压缩+16单元 延迟 22ms vs 1321ms" },
      calcRef: "calc/14.py（Model 1 BoltDB 写放大与 Raft 1000ms 撞墙 / Model 3 16 单元）",
      explainerTitle: "489 MiB 活数据为什么能把 18,000 台集群锁死 73 小时？",
      chapterTitle: "PM-14 复盘",
      blurb: "Consul 底层 BoltDB 膨胀至 4.2 GiB（88.6% 死页、97.6 万空闲页），每次提交重写 7.8 MB freelist 引发 478x–1909x 写放大，M/M/1 提交延迟在 ρ=0.98 处飙至 1,320.5 ms 撞穿 Raft 1000 ms 选主超时；跨 NUMA 升 128 核反而触发 USL 退化 -46.2%。在线压缩（正常 0.433 ms 同步写）叠加 16 单元隔离可把延迟压在 22 ms 内、爆炸半径压至 6.25%。",
    },
    {
      id: "unisuper_2024",
      no: "PM-15",
      title: "Google Cloud & UniSuper 2024-05-02 空白 TTL 删云",
      short: "空白参数落入 365 天隐式 TTL · 单控制面双区共毁",
      chapter: "15-gcp-unisuper-2024-deletion",
      guard: "3 次到期通知 + 软删除宽限期 + 跨云备份",
      cutLabel: "拔出提前通知（0 天硬删即 0% 拦截）",
      tone: "red",
      xMin: 0,
      paramMax: 30,
      defaultX: 2,
      xLabel: "软删除回收站宽限期长度（天，事发为 0 天硬删）",
      xFmt: (v) => `${v} 天`,
      yLabel: "隐式到期误删被及时拦截概率（%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: true,
      guardCurve: (d) => 100 * (1 - 0.042875 * Math.exp(-0.5 * d)),
      cutCurve: (d) => 100 * (1 - Math.exp(-0.5 * d)),
      meta: { window: "冷重建 8.97 天 (215.3h)", ccf: "单控制面共因 500x", backup: "跨云不可变备份降损 9,634x" },
      calcRef: "calc/15.py（Model 1 控制面共因 / Model 2 软删宽限拦截 / Model 3 120 TB 重建）",
      explainerTitle: "双区高可用为什么扛不住一条空白参数？",
      chapterTitle: "PM-15 复盘",
      blurb: "开通私有云时空白参数默选 365 天固定期限，单控制面共因失效率是物理双区同时损毁的 500 倍；事发 0 天硬删且无提前告警，拦截率为 0%，被迫耗时 215.3 小时（8.97 天）靠跨云独立备份回灌 120 TB。补齐 3 次提前通知（单独拦截 95.7%）与 7–14 天软删除宽限期，可将漏删率压至 10⁻⁶ 量级。",
    },
  ];

  /* =========================================================================
     三、Tab 10：边缘·设施·AI 8 案实验室（PM-03/04/05/17/18/20/21/22）
     ========================================================================= */

  const EDGE_FACILITY_AI_OUTAGES = [
    {
      id: "fastly_2021",
      no: "PM-03",
      title: "Fastly 2021-06-08 单客户配置触发 27 天潜伏缺陷",
      short: "全网 85% POP 503 · 高命中率站点回源放大 14–100x",
      chapter: "03-fastly-2021-edge-503",
      guard: "双活多 CDN + 预热 Shield + Stale 容错",
      cutLabel: "拔出多 CDN 与 Stale（单 CDN 失效裸切回源）",
      tone: "purple",
      xMin: 80,
      paramMax: 99,
      defaultX: 95,
      xLabel: "站点平日 CDN 缓存命中率 H₀（80%–99%）",
      xFmt: (v) => `${v}%`,
      yLabel: "CDN 失效瞬间源站流量放大倍数（×）",
      yMax: 100,
      yUnit: "x",
      higherIsBetter: false,
      guardCurve: (h) => 0.15 / (1 - h / 100),
      cutCurve: (h) => 1 / (1 - h / 100),
      meta: { window: "49 min (耗 99.99% 预算 79%)", latent: "潜伏 27 天触发率 74.1%", guard: "双活+Shield 压降 85% 回源" },
      calcRef: "calc/03.py（Model 1 潜伏与洗牌分片 / Model 2 多 CDN / Model 3 回源放大）",
      explainerTitle: "平时缓存命中率越高，单 CDN 断流为什么死得越惨？",
      chapterTitle: "PM-03 复盘",
      blurb: "潜伏 27 天的软件缺陷（触发率 74.1%）被单客户有效配置引爆，49 分钟消耗 99.99% 年预算的 79.2%。缓存命中率 H₀=93%（GOV.UK）裸切回源即放大 14.3 倍，H₀=95% 放大 20 倍，H₀=99% 直接放大 100 倍打穿源站。双活多 CDN + 预热 Shield + stale-if-error 可把回源冲击压降 85%，并将等效中断缩至 1.27 min。",
    },
    {
      id: "cf_2022_bgp",
      no: "PM-04",
      title: "Cloudflare 2022-06-21 19 机房 Spine BGP 断流",
      short: "4% MCP 载 50% 流量 · 无锁并行回滚冲突拖满 75m",
      chapter: "04-cloudflare-2022-spine-bgp",
      guard: "架构分层最小 MCP 灰度 + commit-confirmed 5m",
      cutLabel: "拔出自动回退与回滚锁（多人并行互相覆盖）",
      tone: "blue",
      xMin: 0,
      paramMax: 25,
      defaultX: 19,
      xLabel: "无锁多人并行手动回滚冲突率 w（0%–25%）",
      xFmt: (v) => `w=${v}%`,
      yLabel: "总恢复耗时 MTTR（min，含 31m 定位）",
      yMax: 100,
      yUnit: " min",
      higherIsBetter: false,
      guardCurve: () => 5.0,
      cutCurve: (x) => Math.min(100, 31 + 10 / Math.pow(Math.max(0.18, 1 - 3.18 * (x / 100)), 1.58)),
      meta: { window: "75 min (31m+44m)", skew: "4% MCP 载 50% 流量 (24x)", guard: "commit-confirmed 5m (-93.3%)" },
      calcRef: "calc/04.py（Model 1/2 流量偏斜与分层灰度 / Model 3 无锁回滚冲突）",
      explainerTitle: "人越多同时抢修，为什么回滚反而更慢？",
      chapterTitle: "PM-04 复盘",
      blurb: "19 个核心 MCP 机房（仅占站点数 4%）承载全球 50% 流量（密度 24x），按站点数灰度把 MCP 放到最后导致首波即命中 50%；恢复期无锁并行手动操作冲突率 w≈19%，引发约 34 次配置互相覆写把回滚拉长至 44 min（总 75 min）。架构分层从最小 MCP（0.78%）起步并配 commit-confirmed 5m，可把 MTTR 压至 5 min（-93.3%）。",
    },
    {
      id: "cf_2025_bot",
      no: "PM-05",
      title: "Cloudflare 2025-11-18 Bot 特征翻倍与未捕获 Panic",
      short: "权限变更致 200 行硬上限溢出 · 10x Debug CPU 放大",
      chapter: "05-cloudflare-2025-bot-feature",
      guard: "采样 Debug 限速 + 优雅降级 + 1% 金丝雀",
      cutLabel: "拔出 Debug 采样（未捕获 Panic 10x CPU 放大）",
      tone: "teal",
      xMin: 1,
      paramMax: 15,
      defaultX: 12,
      xLabel: "边缘代理触发未捕获 Panic 比例（1%–15%）",
      xFmt: (v) => `${v}%`,
      yLabel: "边缘宿主机 CPU 利用率（%，基线 45%）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (x) => 45.0 + 0.0225 * x,
      cutCurve: (x) => Math.min(100, 45.0 + 4.05 * x),
      meta: { window: "5h 46m (346 min)", cap: "200 行硬上限 · 2x→210 Panic", guard: "1% 金丝雀 2m 降半径 6,652x" },
      calcRef: "calc/05.py（Model 1 200 槽溢出 / Model 2 锯齿振荡 / Model 3 Debug CPU 溢出）",
      explainerTitle: "13.6% 的请求 Panic 为什么会把整台宿主机 CPU 打穿？",
      chapterTitle: "PM-05 复盘",
      blurb: "数据库权限变更让特征生成行数翻倍突破 200 预分配硬上限，引发 Rust 代理 unwrap() Panic 与 5 分钟周期锯齿振荡（总历时 5h46m）。未采样的 Panic Debug 堆栈采集耗费 10x CPU，仅 13.58% Panic 率就把 45% 基线 CPU 推上 100%。采样限速 + 1% 金丝雀 2 分钟熔断可把 CPU 稳在 45.3% 且将爆炸半径缩小 6,652 倍。",
    },
    {
      id: "gcp_paris_2023",
      no: "PM-17",
      title: "Google Cloud 2023-04-25 巴黎机房火灾与 Spanner 共因",
      short: "水冷漏水+电池起火 · (2,1,0) 错放与 40 区同步扇出",
      chapter: "17-gcp-paris-2023-water-fire",
      guard: "建筑反亲和 (1,1,1) + 控制台局部降级隔离",
      cutLabel: "拔出局部降级（全球 R 区同步全扇出）",
      tone: "blue",
      xMin: 1,
      paramMax: 40,
      defaultX: 40,
      xLabel: "全球控制台同步扇出依赖区域数 R（1–40 区）",
      xFmt: (v) => `${v} 区域`,
      yLabel: "全球控制台年均不可用时长（h/yr，单区 p=5e-4）",
      yMax: 200,
      yUnit: " h/yr",
      higherIsBetter: false,
      guardCurve: (r) => 8760 * (1 - Math.pow(1 - 3 * 5e-4 * 5e-4, r)),
      cutCurve: (r) => Math.min(200, 8760 * (1 - Math.pow(1 - 5e-4, r))),
      meta: { window: "Spanner 13h43m · 控制台 4h23m", misplace: "(2,1,0) 劣化 2,129x–3,334x", fanout: "40 区同步扇出放大 39.6x" },
      calcRef: "calc/17.py（Model 1 (1,1,1) vs (2,1,0) / Model 2 R=40 扇出放大）",
      explainerTitle: "一座巴黎机房失火，为什么能拖垮全球 40 个区的控制台？",
      chapterTitle: "PM-17 复盘",
      blurb: "水冷漏水引发电池起火与 716 分钟消防锁死；Spanner 三副本因错放 (2,1,0) 失去建筑级反亲和（失效率放大 2,129x–3,334x，失多数派 13h43m）；全球控制台对 40 个区域做无降级同步扇出 1-(1-p)^R，把单区故障放大 39.6 倍（1 秒耗尽 2,000 Worker 池）。强制 (1,1,1) 物理反亲和 + 局部降级可将连坐影响降至 0.26 h/yr。",
    },
    {
      id: "crowdstrike_2024",
      no: "PM-18",
      title: "CrowdStrike 2024-07-19 全球 850 万台 Windows 蓝屏",
      short: "Ring 0 通道文件越界 78 分钟全球直推 + 物理自锁",
      chapter: "18-crowdstrike-2024-kernel-bsod",
      guard: "五环灰度 Ring 0 (0.1%) 30m 烘焙 + 崩溃计数",
      cutLabel: "拔出五环灰度（78 分钟全球直推 850 万台）",
      tone: "purple",
      xMin: 1,
      paramMax: 78,
      defaultX: 30,
      xLabel: "问题通道文件发布后经过时间（min）",
      xFmt: (v) => `T+${v} min`,
      yLabel: "全球蓝屏自锁终端规模（万台）",
      yMax: 850,
      yUnit: " 万台",
      higherIsBetter: false,
      guardCurve: (t) => 0.85 * (1 - Math.exp(-0.2 * t)),
      cutCurve: (t) => Math.min(850, (850 / 78) * t),
      meta: { window: "78 min 全球直推", labor: "850 万台 · 212.5 万人时", guard: "Ring 0 (0.1%) 压缩 1,000x" },
      calcRef: "calc/18.py（Model 1 212.5 万人时 / Model 2 五环灰度 / Model 3 崩溃计数）",
      explainerTitle: "为什么 Ring 0 启动前崩溃会让远程修补彻底失效？",
      chapterTitle: "PM-18 复盘",
      blurb: "通道文件字段越界在 Ring 0 boot-start 阶段触发内核空指针，78 分钟直推以 10.9 万台/分锁死全球 850 万台主机（基准 15 min/台 需 212.5 万人时人工进安全模式输入 BitLocker 密钥）。五环灰度 Ring 0（0.1% = 8,500 台）5 分钟内即检出 5,373 台崩溃并自动熔断，把爆炸半径压缩 1,000 倍；叠加 3 次崩溃跳过可再缩 200 倍人工。",
    },
    {
      id: "datadog_2023",
      no: "PM-20",
      title: "Datadog 2023-03-08 systemd 自动更新致监控失明",
      short: "1 小时全球统一更新抹除 Cilium 路由 · 失联 62.6%",
      chapter: "20-datadog-2023-systemd-blind",
      guard: "24h 区域错峰 + 不可变蓝绿首波 1%–10% 熔断",
      cutLabel: "拔出错峰蓝绿（统一 1 小时全球就地自动更新）",
      tone: "teal",
      xMin: 1,
      paramMax: 60,
      defaultX: 30,
      xLabel: "全球统一自动更新窗启动后经过时间（min）",
      xFmt: (v) => `+${v} min`,
      yLabel: "全球失联节点占全网比例（%，示意 50,000 节点）",
      yMax: 70,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (t) => 0.90 * (1 - Math.exp(-t / 6)),
      cutCurve: (t) => (62.56 / 60) * t,
      meta: { window: "60m 失联 62.6% (31,280 台)", storm: "云 API 429 达 162 万次", guard: "错峰蓝绿缩半径 69.5x–695x" },
      calcRef: "calc/20.py（Model 1 错峰蓝绿 / Model 2 云 API 限流 / Model 3 实时优先）",
      explainerTitle: "一次安全补丁为什么能同时打穿 3 大云 5 个区域？",
      chapterTitle: "PM-20 复盘",
      blurb: "跨云 92% 节点共享同一 06:00–07:00 UTC 自动更新窗，systemd 升级抹除 Cilium 路由，60 分钟内失联 31,280 台（62.56%）；大规模重拉触发 162 万次云 API 429 限流（重建拉长至 167 min）。改为 24 小时区域错峰不可变蓝绿，10% 首波峰值半径仅 0.90%（缩小 69.5x），1% 金丝雀仅 0.09%（缩小 695x），再配实时遥测优先可在 5 min 内恢复可见性。",
    },
    {
      id: "openai_2024",
      no: "PM-21",
      title: "OpenAI 2024-12-11 K8s 遥测风暴与 DNS 遮蔽",
      short: "O(N²) LIST 风暴放大 10,000x · 20m DNS 缓存遮蔽告警",
      chapter: "21-openai-2024-k8s-telemetry",
      guard: "1% 金丝雀 + 控制面前置探针 (2m) + APF 隔离",
      cutLabel: "拔出金丝雀与前置探针（29m 直推 + 20m DNS 遮蔽）",
      tone: "green",
      xMin: 1,
      paramMax: 49,
      defaultX: 25,
      xLabel: "遥测配置开始全球推送后经过时间（min）",
      xFmt: (v) => `T+${v} min`,
      yLabel: "全球 K8s 集群被毒配置污染占比（%，共 200 集群）",
      yMax: 100,
      yUnit: "%",
      higherIsBetter: false,
      guardCurve: (t) => Math.min(1.0, (t / 2) * 1.0),
      cutCurve: (t) => Math.min(100, (t / 29) * 100),
      meta: { window: "29m 推满 · 20m DNS 遮蔽", amp: "50→5000 节点 O(N²) 10,000x", guard: "1% 金丝雀+APF 降 100x / 提速 40x" },
      calcRef: "calc/21.py（Model 1 O(N²) 放大 / Model 2 20m 遮蔽窗 / Model 3 APF 隔离）",
      explainerTitle: "测试环境好好的，为什么生产 29 分钟全部失联？",
      chapterTitle: "PM-21 复盘",
      blurb: "全量 LIST 遥测呈 O(N²) 膨胀，50 节点测试群到 5,000 节点生产群放大 10,000 倍（带宽需求 127.2 GiB/s，超载 7.06x）；20 分钟 NodeLocal DNS 缓存掩盖了数据面异常，首条告警响起时（T+22m）已有 75.9% 集群中毒，T+29m 100% 污染且管理员被风暴锁死。1% 金丝雀 + 控制面前置探针（2 min 熔断）+ APF 留座可将半径锁在 1% 并提速恢复 20x–40x。",
    },
    {
      id: "anthropic_2025",
      no: "PM-22",
      title: "Anthropic 2025-08/09 HTTP 200 静默语义劣化",
      short: "硬件/编译/路由三缺陷齐发 · 全局稀释淹没 5xx 告警",
      chapter: "22-anthropic-2025-silent-degrade",
      guard: "池级分层隔离金丝雀 + Wald SPRT 连续评测",
      cutLabel: "拔出分层隔离（全局混跑被 1/p² 稀释）",
      tone: "red",
      xMin: 8,
      paramMax: 100,
      defaultX: 16,
      xLabel: "受损推理池占全局流量比例 p（8%–100%，峰值 16%）",
      xFmt: (v) => `${v}%`,
      yLabel: "连续评测检出静默语义劣化耗时（min，500 eval/h）",
      yMax: 300,
      yUnit: " min",
      higherIsBetter: false,
      guardCurve: () => 2.52,
      cutCurve: (pct) => {
        const p = pct / 100;
        const q1 = 0.85 - 0.25 * p;
        const varRatio = (0.85 * 0.15 + q1 * (1 - q1)) / (0.85 * 0.15 + 0.60 * 0.40);
        return Math.min(300, (2.52 * varRatio) / (p * p));
      },
      meta: { detect: "池级 SPRT 仅 2.52 min", dilution: "0.8% 全局稀释放大 10,301x", attr: "分层探针归因 92.4% vs 53.8%" },
      calcRef: "calc/22.py（Model 1 粘性放大 12.3x / Model 2 SPRT 稀释 / Model 3 分层归因）",
      explainerTitle: "返回全是 HTTP 200，为什么静默劣化能藏住数周？",
      chapterTitle: "PM-22 复盘",
      blurb: "上下文误路由、TPU 异常与 XLA 编译缺陷全部返回 HTTP 200，直接绕过 5xx 告警；在全局混跑统计下所需样本按 1/p² 爆炸（16% 峰值需 78 min、0.8% 初期需 29,334 min，样本量膨胀 10,301 倍），而 10 轮粘性会话更把用户半数以上轮次受损率放大 12.3 倍。池级隔离金丝雀 + Wald SPRT 仅需 21 样本（2.52 min）即可锁定坏池，算力开销仅 3.3%。",
    },
  ];

  /* =========================================================================
     四、通用双曲线反事实 SVG 绘制引擎（严禁使用 sketchZigzag）
     ========================================================================= */

  function formatVal(val, unit) {
    const abs = Math.abs(val);
    const num = abs >= 100 ? val.toFixed(0) : abs >= 10 ? val.toFixed(1) : val.toFixed(2);
    return `${num}${unit || ""}`;
  }

  function renderDualCurveStage(cfg, state) {
    const xMin = cfg.xMin != null ? cfg.xMin : 1;
    const xMax = cfg.paramMax;
    const yMax = cfg.yMax || 100;
    const yUnit = cfg.yUnit || "";
    const higherIsBetter = cfg.higherIsBetter !== false;
    state.x = Math.max(xMin, Math.min(xMax, state.x));

    const W = 780, H = 450;
    const x0 = 92, x1 = W - 56, y0 = 68, y1 = 324;
    const xSpan = Math.max(1, xMax - xMin);
    const px = (v) => x0 + ((v - xMin) / xSpan) * (x1 - x0);
    const clampY = (v) => Math.max(0, Math.min(yMax, Number.isFinite(v) ? v : 0));
    const pv = (v) => y1 - (clampY(v) / yMax) * (y1 - y0);

    let svg = "";

    // top title banner (left-aligned, never colliding with top-right pill)
    svg += svgText(x0, 24, cfg.short, { size: 12.5, weight: 800, anchor: "start", fill: "var(--ink)" });

    // top-right guard status pill
    const pillW = 148, pillX = x1 - pillW;

    // legend row (left side above plot, dynamically spaced to avoid overlap)
    const gLegRaw = `原护栏：${cfg.guard}`;
    const gLegTxt = gLegRaw.length > 26 ? gLegRaw.slice(0, 25) + "…" : gLegRaw;
    svg += sketchLine(x0, 44, x0 + 22, 44, { seed: `leg-g-${cfg.id}`, stroke: "var(--green-stroke)", width: 3.2, single: true });
    svg += svgText(x0 + 28, 48, gLegTxt, { size: 10.5, weight: 700, anchor: "start", fill: "var(--green-text)" });
    const gLegW = measureApprox(gLegTxt, 10.5, false);
    const leg2X = Math.min(pillX - 78, Math.max(x0 + 180, x0 + 28 + gLegW + 18));
    svg += sketchLine(leg2X, 44, leg2X + 22, 44, { seed: `leg-r-${cfg.id}`, stroke: "var(--red-stroke)", width: 3.2, single: true });
    svg += svgText(leg2X + 28, 48, `拔护栏`, { size: 10.5, weight: 700, anchor: "start", fill: "var(--red-text)" });

    svg += sketchRect(pillX, 10, pillW, 42, {
      seed: `o-pill-${cfg.id}`,
      fill: state.guardOn ? "var(--green-fill)" : "var(--red-fill)",
      stroke: state.guardOn ? "var(--green-stroke)" : "var(--red-stroke)",
      shadow: true,
      rx: 8,
    });
    svg += svgText(pillX + pillW / 2, 27, state.guardOn ? "✓ 护栏在位" : "✗ 护栏已拔", {
      size: 11.5, weight: 800, fill: state.guardOn ? "var(--green-text)" : "var(--red-text)",
    });
    svg += svgText(pillX + pillW / 2, 43, cfg.no, {
      size: 10, mono: true, fill: state.guardOn ? "var(--green-text)" : "var(--red-text)",
    });

    // horizontal reference grid + Y-axis ticks (0%, 25%, 50%, 75%, 100% of yMax)
    for (let k = 0; k <= 4; k++) {
      const frac = k / 4;
      const yy = y1 - frac * (y1 - y0);
      const tickVal = yMax * frac;
      if (k > 0) {
        svg += sketchLine(x0, yy, x1, yy, {
          seed: `grid-y-${cfg.id}-${k}`,
          stroke: "var(--paper-border)",
          width: 1,
          dashed: "3 5",
          single: true,
        });
      }
      const tickTxt = tickVal >= 10 || tickVal === 0 ? Math.round(tickVal) : tickVal.toFixed(1);
      svg += svgText(x0 - 10, yy + 4, `${tickTxt}${yUnit === "%" ? "%" : ""}`, {
        size: 10, mono: true, anchor: "end", fill: "var(--ink-muted)",
      });
    }

    // axes
    svg += sketchLine(x0, y1, x1, y1, { seed: "oax-x", stroke: "var(--ink)", width: 2, single: true });
    svg += sketchLine(x0, y1, x0, y0, { seed: "oax-y", stroke: "var(--ink)", width: 2, single: true });
    svg += svgText(x0 - 4, y0 - 8, cfg.yLabel, { size: 10.5, mono: true, anchor: "start", fill: "var(--ink-muted)" });

    // X-axis ticks (xMin, mid, xMax)
    const xFmt = cfg.xFmt || ((v) => String(v));
    const xMid = Math.round((xMin + xMax) / 2);
    [xMin, xMid, xMax].forEach((xv) => {
      const xx = px(xv);
      svg += sketchLine(xx, y1, xx, y1 + 5, { seed: `xt-${cfg.id}-${xv}`, stroke: "var(--ink)", width: 1.4, single: true });
      svg += svgText(xx, y1 + 17, xFmt(xv), { size: 10, mono: true, fill: "var(--ink-muted)" });
    });
    svg += svgText((x0 + x1) / 2, y1 + 34, cfg.xLabel, { size: 11, mono: true, fill: "var(--ink-muted)" });

    // smooth curves sampled evenly (60 segments)
    const steps = 60;
    for (let i = 0; i < steps; i++) {
      const xa = xMin + (xSpan * i) / steps;
      const xb = xMin + (xSpan * (i + 1)) / steps;
      const gX1 = px(xa), gX2 = px(xb);
      const gY1 = pv(cfg.guardCurve(xa)), gY2 = pv(cfg.guardCurve(xb));
      const cY1 = pv(cfg.cutCurve(xa)), cY2 = pv(cfg.cutCurve(xb));
      svg += sketchLine(gX1, gY1, gX2, gY2, {
        seed: `o-g-${cfg.id}-${i}`,
        stroke: "var(--green-stroke)",
        width: state.guardOn ? 3.2 : 1.5,
        single: !state.guardOn,
      });
      svg += sketchLine(gX1, cY1, gX2, cY2, {
        seed: `o-c-${cfg.id}-${i}`,
        stroke: "var(--red-stroke)",
        width: state.guardOn ? 1.5 : 3.2,
        single: state.guardOn,
      });
    }

    // vertical dashed reference line at current x (plain dashed sketchLine + sketchCircle, never sketchZigzag)
    const gx = px(state.x);
    const gVal = clampY(cfg.guardCurve(state.x));
    const cVal = clampY(cfg.cutCurve(state.x));
    const gy = pv(gVal);
    const cy = pv(cVal);
    svg += sketchLine(gx, y0, gx, y1, {
      seed: `o-ref-${cfg.id}`,
      stroke: "var(--ink-muted)",
      width: 1.3,
      dashed: "5 4",
      single: true,
    });

    // current point markers
    svg += `<circle cx="${f1(gx)}" cy="${f1(gy)}" r="5" fill="var(--green-fill)"/>`;
    svg += sketchCircle(gx, gy, 7.5, {
      seed: `o-mg-${cfg.id}`,
      fill: "var(--green-fill)",
      stroke: "var(--green-stroke)",
      width: state.guardOn ? 2.6 : 1.8,
      shadow: state.guardOn,
    });
    svg += `<circle cx="${f1(gx)}" cy="${f1(cy)}" r="5" fill="var(--red-fill)"/>`;
    svg += sketchCircle(gx, cy, 7.5, {
      seed: `o-mc-${cfg.id}`,
      fill: "var(--red-fill)",
      stroke: "var(--red-stroke)",
      width: !state.guardOn ? 2.6 : 1.8,
      shadow: !state.guardOn,
    });

    // callout value labels near dots (auto-flip left near right edge & prevent vertical collision)
    const nearRight = gx > x1 - 115;
    const lblX = nearRight ? gx - 13 : gx + 13;
    const lblAnchor = nearRight ? "end" : "start";
    let gLblY = gy + 4;
    let cLblY = cy + 4;
    if (Math.abs(gLblY - cLblY) < 18) {
      if (gy <= cy) { gLblY = Math.max(y0 + 12, gy - 8); cLblY = Math.min(y1 - 4, cy + 14); }
      else { cLblY = Math.max(y0 + 12, cy - 8); gLblY = Math.min(y1 - 4, gy + 14); }
    }
    svg += svgText(lblX, gLblY, `护栏 ${formatVal(gVal, yUnit)}`, {
      size: 10.5, weight: 800, mono: true, anchor: lblAnchor, fill: "var(--green-text)",
    });
    svg += svgText(lblX, cLblY, `拔掉 ${formatVal(cVal, yUnit)}`, {
      size: 10.5, weight: 800, mono: true, anchor: lblAnchor, fill: "var(--red-text)",
    });

    // bottom verdict banner
    const diff = Math.abs(gVal - cVal);
    const guardWins = higherIsBetter ? gVal >= cVal : gVal <= cVal;
    const gTxt = formatVal(gVal, yUnit);
    const cTxt = formatVal(cVal, yUnit);
    const dTxt = formatVal(diff, yUnit);
    let verdict;
    if (diff < yMax * 0.015) {
      verdict = `在 ${xFmt(state.x)} 处两条曲线接近（${gTxt} vs ${cTxt}），继续向右拖动查看级联拐点`;
    } else if (state.guardOn) {
      verdict = guardWins
        ? `原护栏在位：指标稳在 ${gTxt}，较拔除后（${cTxt}）改善 ${dTxt}`
        : `原护栏在位：当前值 ${gTxt} vs 拔除 ${cTxt}`;
    } else {
      verdict = guardWins
        ? `护栏已拔除：指标恶化至 ${cTxt}，较在位（${gTxt}）多承受 ${dTxt} 冲击`
        : `护栏已拔除：当前值 ${cTxt} vs 在位 ${gTxt}`;
    }

    svg += sketchRect(x0, y1 + 48, x1 - x0, 40, {
      seed: `o-verd-${cfg.id}`,
      fill: state.guardOn ? "var(--green-fill)" : "var(--red-fill)",
      stroke: state.guardOn ? "var(--green-stroke)" : "var(--red-stroke)",
      shadow: true,
      rx: 8,
    });
    svg += svgText((x0 + x1) / 2, y1 + 73, verdict, {
      size: 11.8, weight: 800, fill: state.guardOn ? "var(--green-text)" : "var(--red-text)",
    });

    $("stage-host").innerHTML = wrapSvg(W, H, svg);
    setCaption(`${cfg.no} · ${cfg.title} —— ${cfg.blurb}`, !state.guardOn);
    setPlaybackUI(0, 0, false);
    $("stage-title").textContent = `${cfg.no} · ${cfg.title}`;
    $("stage-subtitle").textContent = `拖动下方参数轴 · 双曲线对照「原护栏在位」与「拔除护栏」`;
    $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${state.guardOn ? "var(--green-stroke)" : "var(--red-stroke)"}">${state.guardOn ? "✓ 护栏在位" : "✗ 护栏已拔"}</span>`;

    const metaVals = Object.entries(cfg.meta);
    $("invariant-panel").innerHTML = renderStatusCard(
      state.guardOn ? "ok" : "violated",
      state.guardOn ? `护栏在位：${cfg.guard}` : `反事实：${cfg.cutLabel}`,
      cfg.no,
      [
        { label: "护栏在位值", val: gTxt, cls: "green" },
        { label: "拔护栏后果值", val: cTxt, cls: "red" },
        { label: "关键窗口", val: metaVals[0] ? metaVals[0][1] : "-", cls: "" },
        { label: "定量锚点", val: metaVals[1] ? metaVals[1][1] : "-", cls: "blue" },
      ]
    );

    $("explainer-panel").innerHTML = renderExplainer(
      cfg.explainerTitle,
      `<p>${esc(cfg.blurb)}</p>
       <p>本图双曲线依据 <code>${esc(cfg.calcRef)}</code> 参数化绘制，横轴对应事故关键压力或时间变量，用于定量对照护栏保留与摘除后的系统拐点。</p>`,
      `../${cfg.chapter}/`,
      `${cfg.chapterTitle}（正文与复算）`
    );
  }

  /* =========================================================================
     五、构造 Tab 01–08（独立事故 Tab）与 Tab 09–10（分组实验室 Tab）
     ========================================================================= */

  function standaloneOutageTab(cfg) {
    return {
      guardOn: true,
      x: cfg.defaultX,

      render() {
        renderDualCurveStage(cfg, this);
        if (!this.guardOn && cfg.badgeId) awardBadge(cfg.badgeId);

        const xMin = cfg.xMin != null ? cfg.xMin : 1;
        const xFmt = cfg.xFmt || ((v) => String(v));
        $("controls-panel").innerHTML = `
          <div class="panel-heading"><span>护栏开关与压力参数</span></div>
          <div class="ctrl-group">
            <div class="ctrl-label"><span>切护栏开关（原护栏 vs 拔护栏）</span></div>
            <div class="seg-control">
              <button class="seg-btn ${this.guardOn ? "active green-active" : ""}" data-guard="on" type="button">✓ 原护栏</button>
              <button class="seg-btn ${!this.guardOn ? "active danger-active" : ""}" data-guard="off" type="button">✗ 拔了护栏</button>
            </div>
          </div>
          <div class="ctrl-group">
            <div class="ctrl-label">
              <span>${esc(cfg.xLabel)}</span>
              <span class="val-pill">${esc(xFmt(this.x))}</span>
            </div>
            <input class="range-input" type="range" id="og-x" min="${xMin}" max="${cfg.paramMax}" step="1" value="${this.x}" />
          </div>
          <div class="ctrl-group">
            <div class="ctrl-label"><span>快切其他事故实验</span></div>
            <div class="seg-control">
              ${STANDALONE_OUTAGES.map((o, i) => `<button class="seg-btn ${o.id === cfg.id ? "active" : ""}" data-jump-tab="${i}" type="button">${o.no}</button>`).join("")}
              <button class="seg-btn" data-jump-tab="8" type="button">云与数据 6 案</button>
              <button class="seg-btn" data-jump-tab="9" type="button">边缘·设施·AI 8 案</button>
              <button class="seg-btn" data-jump-tab="10" type="button">22 起剧场</button>
            </div>
          </div>
        `;
        $("controls-panel").querySelectorAll("[data-guard]").forEach((b) => {
          b.onclick = () => { this.guardOn = b.dataset.guard === "on"; this.render(); };
        });
        $("controls-panel").querySelectorAll("[data-jump-tab]").forEach((b) => {
          b.onclick = () => { PG.switchTab(Number(b.dataset.jumpTab)); };
        });
        const slider = $("og-x");
        if (slider) slider.oninput = () => { this.x = Number(slider.value); this.render(); };
      },
      next() { stopPlayback(); },
      prev() { stopPlayback(); },
      seek() {},
      reset() { this.guardOn = true; this.x = cfg.defaultX; this.render(); },
    };
  }

  function groupedOutageTab(groupTitle, groupBadgeId, outages) {
    return {
      idx: 0,
      guardOn: true,
      x: outages[0].defaultX,
      _lastIdx: 0,
      _queryXConsumed: false,

      selectCase(newIdx) {
        const clamped = Math.max(0, Math.min(outages.length - 1, Number(newIdx) || 0));
        this.idx = clamped;
        this._lastIdx = clamped;
        this.guardOn = true;
        this.x = outages[clamped].defaultX;
      },

      render() {
        const clampedIdx = Math.max(0, Math.min(outages.length - 1, Number(this.idx) || 0));
        this.idx = clampedIdx;
        const cfg = outages[clampedIdx];
        if (this._lastIdx !== clampedIdx) {
          this._lastIdx = clampedIdx;
          const q = window.__pgQuery;
          const hasExplicitX = q && q.has("x") && !this._queryXConsumed;
          if (hasExplicitX) {
            this._queryXConsumed = true;
          } else {
            this.x = cfg.defaultX;
          }
        }

        renderDualCurveStage(cfg, this);
        if (!this.guardOn && groupBadgeId) awardBadge(groupBadgeId);

        const xMin = cfg.xMin != null ? cfg.xMin : 1;
        const xFmt = cfg.xFmt || ((v) => String(v));
        $("controls-panel").innerHTML = `
          <div class="panel-heading"><span>${esc(groupTitle)}（${clampedIdx + 1}/${outages.length}）</span></div>
          <div class="ctrl-group">
            <div class="ctrl-label"><span>选择本组事故（支持 ?tab &amp; ?idx 深链）</span></div>
            <select id="grp-select" class="select-input" aria-label="选择事故">
              ${outages.map((o, i) => `<option value="${i}" ${i === clampedIdx ? "selected" : ""}>${esc(o.no)} · ${esc(o.title)}</option>`).join("")}
            </select>
            <div class="seg-control" style="margin-top:7px">
              ${outages.map((o, i) => `<button class="seg-btn ${i === clampedIdx ? "active" : ""}" data-case="${i}" type="button">${o.no}</button>`).join("")}
            </div>
          </div>
          <div class="ctrl-group">
            <div class="ctrl-label"><span>切护栏开关（原护栏 vs 拔护栏）</span></div>
            <div class="seg-control">
              <button class="seg-btn ${this.guardOn ? "active green-active" : ""}" data-guard="on" type="button">✓ 原护栏</button>
              <button class="seg-btn ${!this.guardOn ? "active danger-active" : ""}" data-guard="off" type="button">✗ 拔了护栏</button>
            </div>
          </div>
          <div class="ctrl-group">
            <div class="ctrl-label">
              <span>${esc(cfg.xLabel)}</span>
              <span class="val-pill">${esc(xFmt(this.x))}</span>
            </div>
            <input class="range-input" type="range" id="og-x" min="${xMin}" max="${cfg.paramMax}" step="1" value="${this.x}" />
          </div>
          <div class="ctrl-group">
            <div class="btn-row">
              <button class="action-btn" data-grp-prev type="button">← 上一案</button>
              <button class="action-btn" data-grp-next type="button">下一案 →</button>
              <button class="action-btn" data-jump-theater type="button">22 起剧场</button>
            </div>
          </div>
        `;

        const selEl = $("grp-select");
        if (selEl) {
          selEl.onchange = () => { this.selectCase(Number(selEl.value)); this.render(); };
        }
        $("controls-panel").querySelectorAll("[data-case]").forEach((b) => {
          b.onclick = () => { this.selectCase(Number(b.dataset.case)); this.render(); };
        });
        $("controls-panel").querySelectorAll("[data-guard]").forEach((b) => {
          b.onclick = () => { this.guardOn = b.dataset.guard === "on"; this.render(); };
        });
        const slider = $("og-x");
        if (slider) slider.oninput = () => { this.x = Number(slider.value); this.render(); };
        const pv = $("controls-panel").querySelector("[data-grp-prev]");
        const nx = $("controls-panel").querySelector("[data-grp-next]");
        const th = $("controls-panel").querySelector("[data-jump-theater]");
        if (pv) pv.onclick = () => { this.selectCase((this.idx - 1 + outages.length) % outages.length); this.render(); };
        if (nx) nx.onclick = () => { this.selectCase((this.idx + 1) % outages.length); this.render(); };
        if (th) th.onclick = () => { PG.switchTab(10); };
      },
      next() { stopPlayback(); },
      prev() { stopPlayback(); },
      seek() {},
      reset() { this.guardOn = true; this.x = outages[this.idx].defaultX; this.render(); },
    };
  }

  const TAB_STANDALONE = STANDALONE_OUTAGES.map((cfg) => standaloneOutageTab(cfg));
  const TAB_CLOUD_DATA = groupedOutageTab("云与数据 6 案实验室", "cut_cloud_data", CLOUD_DATA_OUTAGES);
  const TAB_EDGE_FACILITY_AI = groupedOutageTab("边缘·设施·AI 8 案实验室", "cut_edge_ai", EDGE_FACILITY_AI_OUTAGES);

  function jumpToOutage(tabIdx, caseIdx) {
    if (tabIdx === 8 && caseIdx != null) TAB_CLOUD_DATA.selectCase(caseIdx);
    if (tabIdx === 9 && caseIdx != null) TAB_EDGE_FACILITY_AI.selectCase(caseIdx);
    PG.switchTab(tabIdx);
  }

  /* =========================================================================
     六、Tab 11：22 起事故五阶段全景剧场（全部 22 起一键直跳反事实实验）
     ========================================================================= */

  const THEATER_ITEMS = [
    // 阶段 1：控制面与全球路由（0..4）
    { icon: "🌐", name: "PM-01", tab: 0, idx: null, tone: "red", stage: "控制面与全球路由", line: "Meta 2021 · BGP 全局撤销与 OOB 自锁（345m vs 50m）" },
    { icon: "🔥", name: "PM-02", tab: 1, idx: null, tone: "amber", stage: "控制面与全球路由", line: "Cloudflare 2019 · 回溯正则 0.6% 打满 CPU（27m）" },
    { icon: "⚡", name: "PM-03", tab: 9, idx: 0, tone: "purple", stage: "控制面与全球路由", line: "Fastly 2021 · 潜伏 27 天配置缺陷与 14–100x 回源放大" },
    { icon: "🧭", name: "PM-04", tab: 9, idx: 1, tone: "blue", stage: "控制面与全球路由", line: "Cloudflare 2022 · 4% MCP 载 50% 流量与无锁回滚 75m" },
    { icon: "🧬", name: "PM-05", tab: 9, idx: 2, tone: "teal", stage: "控制面与全球路由", line: "Cloudflare 2025 · 200 行上限溢出与 10x Debug CPU 放大" },
    // 阶段 2：云底座与区域雪崩（5..9）
    { icon: "🗄", name: "PM-06", tab: 2, idx: null, tone: "purple", stage: "云底座与区域雪崩", line: "AWS S3 2017 · 误输 550 台触发 257m 冷重启与状态页失明" },
    { icon: "🧵", name: "PM-07", tab: 4, idx: null, tone: "teal", stage: "云底座与区域雪崩", line: "AWS Kinesis 2020 · 全网状扩容 +3.2% 撞穿 32,768 线程" },
    { icon: "🌪", name: "PM-08", tab: 8, idx: 0, tone: "red", stage: "云底座与区域雪崩", line: "AWS 2021 · 25x 重连风暴与同网监控 75.9% 误杀节点" },
    { icon: "🪐", name: "PM-09", tab: 8, idx: 1, tone: "green", stage: "云底座与区域雪崩", line: "AWS 2025 · 3-AZ DNS 竞态清空记录拖出 872m 雪崩" },
    { icon: "🔒", name: "PM-10", tab: 8, idx: 2, tone: "amber", stage: "云底座与区域雪崩", line: "GCP 2025 · 空字段策略经 Spanner 5 秒击穿全球 40 区" },
    // 阶段 3：数据面与亚稳态（10..14）
    { icon: "🧠", name: "PM-11", tab: 6, idx: null, tone: "blue", stage: "数据面与亚稳态", line: "GitHub 2018 · 43s 跨洋闪断撞上 28s 自动切主脑裂 24h" },
    { icon: "🗑", name: "PM-12", tab: 8, idx: 3, tone: "purple", stage: "数据面与亚稳态", line: "GitLab 2017 · 误删 300 GB 与五道未演练备份集体失灵" },
    { icon: "🌊", name: "PM-13", tab: 5, idx: null, tone: "red", stage: "数据面与亚稳态", line: "Slack 2021 · TGW 丢包压低 CPU 引发反向缩容亚稳态" },
    { icon: "🧱", name: "PM-14", tab: 8, idx: 4, tone: "green", stage: "数据面与亚稳态", line: "Roblox 2021 · BoltDB 88.6% 死页写放大锁死集群 73h" },
    { icon: "🪦", name: "PM-15", tab: 8, idx: 5, tone: "red", stage: "数据面与亚稳态", line: "GCP & UniSuper 2024 · 空白 TTL 隐式 365 天双区共毁" },
    // 阶段 4：设施内核与变更（15..18）
    { icon: "🔋", name: "PM-16", tab: 7, idx: null, tone: "green", stage: "设施内核与变更", line: "Cloudflare PDX-04 · 10 柴发共母线 CCF 与 3.98m UPS" },
    { icon: "🚿", name: "PM-17", tab: 9, idx: 3, tone: "blue", stage: "设施内核与变更", line: "GCP 巴黎 2023 · 水冷火灾、(2,1,0) 错放与 40 区扇出" },
    { icon: "🛡", name: "PM-18", tab: 9, idx: 4, tone: "purple", stage: "设施内核与变更", line: "CrowdStrike 2024 · Ring 0 78m 直推蓝屏 850 万终端" },
    { icon: "💸", name: "PM-19", tab: 3, idx: null, tone: "amber", stage: "设施内核与变更", line: "Knight Capital 2012 · 1/8 漏发与回滚放大 45m 亏 $4.6 亿" },
    // 阶段 5：云原生与 AI 时代（19..21）
    { icon: "🛰", name: "PM-20", tab: 9, idx: 5, tone: "teal", stage: "云原生与 AI 时代", line: "Datadog 2023 · 1h 统一 systemd 更新致 62.6% 失联" },
    { icon: "📡", name: "PM-21", tab: 9, idx: 6, tone: "green", stage: "云原生与 AI 时代", line: "OpenAI 2024 · O(N²) 遥测 10,000x 放大与 20m DNS 遮蔽" },
    { icon: "🤖", name: "PM-22", tab: 9, idx: 7, tone: "red", stage: "云原生与 AI 时代", line: "Anthropic 2025 · HTTP 200 静默劣化与 10,301x 稀释" },
  ];

  const STAGE_SPANS = [
    { s: 0, e: 4, label: "控制面与全球路由", tone: "red" },
    { s: 5, e: 9, label: "云底座与区域雪崩", tone: "purple" },
    { s: 10, e: 14, label: "数据面与亚稳态", tone: "amber" },
    { s: 15, e: 18, label: "设施内核与变更", tone: "green" },
    { s: 19, e: 21, label: "云原生与 AI 时代", tone: "blue" },
  ];

  function tabLocationLabel(it) {
    if (it.tab < 8) return `Tab 0${it.tab + 1} 独立实验`;
    if (it.tab === 8) return `Tab 09 · 云与数据 #${it.idx + 1}`;
    return `Tab 10 · 边缘/设施/AI #${it.idx + 1}`;
  }

  const tabTheater = {
    sel: 0,
    render() {
      const items = THEATER_ITEMS;
      this.sel = Math.max(0, Math.min(this.sel, items.length - 1));
      const W = 780, H = 460;
      let svg = "";
      const x0 = 54, x1 = W - 46, y = 126;
      svg += sketchLine(x0, y, x1, y, { seed: "oa-spine", stroke: "var(--ink)", width: 2.6, single: true });
      svg += sketchArrow(x1 - 24, y, x1, y, { seed: "oa-spine-a", stroke: "var(--ink)", width: 2, single: true });

      STAGE_SPANS.forEach((sp) => {
        const xs = x0 + (sp.s / (items.length - 1)) * (x1 - x0);
        const xe = x0 + (sp.e / (items.length - 1)) * (x1 - x0);
        svg += sketchLine(xs, y - 92, xe, y - 92, { seed: `oa-sp-${sp.s}`, stroke: toneVar(sp.tone, "stroke"), width: 2.2 });
        svg += svgText((xs + xe) / 2, y - 103, sp.label, { size: 10.5, weight: 800, fill: toneVar(sp.tone, "text") });
      });

      items.forEach((it, i) => {
        const x = x0 + (i / (items.length - 1)) * (x1 - x0);
        const up = i % 2 === 0;
        const yy = up ? y - 46 : y + 46;
        const active = i === this.sel;
        svg += sketchLine(x, y, x, yy + (up ? 10 : -10), {
          seed: `oa-l-${i}`,
          stroke: active ? toneVar(it.tone, "stroke") : "var(--paper-border)",
          width: active ? 2.6 : 1.3,
          single: !active,
        });
        svg += `<circle cx="${f1(x)}" cy="${f1(yy)}" r="${active ? 14 : 9}" fill="${active ? toneVar(it.tone, "fill") : "var(--paper-card)"}"/>`;
        svg += sketchCircle(x, yy, active ? 15 : 10, {
          seed: `oa-c-${i}`,
          fill: active ? toneVar(it.tone, "fill") : "var(--paper-card)",
          stroke: toneVar(it.tone, "stroke"),
          width: active ? 2.6 : 1.7,
          shadow: active,
        });
        svg += svgText(x, yy + 3.5, it.icon, { size: active ? 13 : 9.5 });
        svg += `<g class="svg-clickable" data-oa="${i}"><circle cx="${f1(x)}" cy="${f1(yy)}" r="18" fill="transparent"/></g>`;
        svg += svgText(x, yy + (up ? -20 : 24), it.name, {
          size: 8.8, weight: 700, mono: true, fill: active ? toneVar(it.tone, "text") : "var(--ink-muted)",
        });
      });

      const m = items[this.sel];
      svg += sketchRect(54, 248, W - 108, 152, {
        seed: "oa-card",
        fill: toneVar(m.tone, "fill"),
        stroke: toneVar(m.tone, "stroke"),
        width: 2.4,
        shadow: true,
      });
      svg += svgText(W / 2, 282, `${m.icon} ${m.name} · ${m.stage}`, {
        size: 20, hand: true, weight: 800, fill: toneVar(m.tone, "text"),
      });
      svg += svgText(W / 2, 316, m.line, { size: 13, weight: 700, fill: "var(--ink)" });
      svg += svgText(W / 2, 348, `已接入双曲线反事实实验室（${tabLocationLabel(m)}）· 点右侧按钮直跳实验`, {
        size: 11, mono: true, fill: toneVar(m.tone, "stroke"),
      });
      svg += svgText(W / 2, 382, `${this.sel + 1} / ${items.length} · 全部 22 起 100% 可交互复算`, {
        size: 10, mono: true, fill: "var(--ink-muted)",
      });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(`22 起事故五阶段全景 —— ${m.name}：${m.line}。`, false);
      setPlaybackUI(this.sel, items.length, true);

      $("stage-title").textContent = "世界级生产事故解剖全览 · 22 起 · 5 阶段";
      $("stage-subtitle").textContent = "全部 22 起均已装入「原护栏 vs 拔护栏」反事实实验，点击任意节点直跳";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${toneVar(m.tone, "stroke")}">${m.name}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok",
        "全部 22 起均已接入可拖参双曲线实验",
        `${this.sel + 1}/${items.length}`,
        [
          { label: "当前事故", val: m.name, cls: "" },
          { label: "所属阶段", val: m.stage, cls: "" },
          { label: "实验入口", val: tabLocationLabel(m), cls: "green" },
          { label: "覆盖进度", val: "22/22 (100%)", cls: "blue" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>剧场漫游与直跳实验</span></div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span>直达当前事故双曲线实验</span></div>
          <div class="btn-row" style="margin-top:6px">
            <button class="action-btn primary" data-oa-go type="button">打开「${esc(m.name)}」反事实实验 →</button>
          </div>
        </div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span>前 / 后切换事故</span></div>
          <div class="btn-row">
            <button class="action-btn" data-oa-prev type="button">← 上一起</button>
            <button class="action-btn" data-oa-next type="button">下一起 →</button>
          </div>
        </div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span>按阶段快选</span></div>
          <div class="seg-control">
            ${STAGE_SPANS.map((sp) => `<button class="seg-btn ${this.sel >= sp.s && this.sel <= sp.e ? "active" : ""}" data-stage-start="${sp.s}" type="button">${esc(sp.label.slice(0, 4))} (${sp.e - sp.s + 1})</button>`).join("")}
          </div>
        </div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么用「原护栏 vs 拔护栏」串联全部 22 起事故？",
        `<p>全书 22 起生产中断跨越路由、云底座、存储、机房供电、操作系统内核与大模型推理栈，但共性都在同一结构：正向护栏缺失或被全域共因旁路后，系统会在某个压力拐点上发生非线性级联放大。</p>
         <p>现在全部 22 起均已按 <code>calc/01.py–22.py</code> 建出双曲线反事实模型：Tab 01–08 保留 8 起独立实验，Tab 09 收录云与数据 6 案，Tab 10 收录边缘/设施/AI 8 案。</p>`,
        "../23-cascade-taxonomy-index/",
        "PM-23 跨事故级联分类学"
      );

      $("stage-host").querySelectorAll("[data-oa]").forEach((g) => {
        g.onclick = () => { this.sel = Number(g.dataset.oa); this.render(); };
      });
      const goBtn = $("controls-panel").querySelector("[data-oa-go]");
      if (goBtn) goBtn.onclick = () => { jumpToOutage(m.tab, m.idx); };
      const pv = $("controls-panel").querySelector("[data-oa-prev]");
      const nx = $("controls-panel").querySelector("[data-oa-next]");
      if (pv) pv.onclick = () => { this.prev(); };
      if (nx) nx.onclick = () => { this.next(); };
      $("controls-panel").querySelectorAll("[data-stage-start]").forEach((b) => {
        b.onclick = () => { this.sel = Number(b.dataset.stageStart); this.render(); };
      });
      awardBadge("oa_theater_tour");
    },
    next() { this.sel = Math.min(THEATER_ITEMS.length - 1, this.sel + 1); this.render(); },
    prev() { this.sel = Math.max(0, this.sel - 1); this.render(); },
    seek(i) { this.sel = Math.max(0, Math.min(THEATER_ITEMS.length - 1, i)); this.render(); },
    reset() { stopPlayback(); this.sel = 0; this.render(); },
  };

  /* =========================================================================
     七、11 枚徽章与 PG.boot 装配
     ========================================================================= */

  const BADGES = {
    cut_meta: { icon: "🌐", name: "OOB 自锁", desc: "PM-01 拔出独立 OOB 对比 50m 与 345m MTTR" },
    cut_waf: { icon: "🔥", name: "回溯撞墙", desc: "PM-02 拔出 Canary 观察 0.6% 请求打满 32 核" },
    cut_aws_s3: { icon: "🗄", name: "错字击穿", desc: "PM-06 拔出限速与地板触发 257m 冷重启" },
    cut_knight: { icon: "💸", name: "$170k/秒", desc: "PM-19 拔出盘前熔断对照 8x 回滚放大" },
    cut_kinesis: { icon: "🧵", name: "线程撞墙", desc: "PM-07 拔出 16 单元化撞穿 32,768 OS 上限" },
    cut_slack: { icon: "🌊", name: "反向缩容", desc: "PM-13 拔出 Panic 阈值落入 TGW 亚稳态" },
    cut_github: { icon: "🧠", name: "43s 脑裂", desc: "PM-11 拔出 Witness 与 Hold 引发 24h 恢复" },
    cut_pdx04: { icon: "🔋", name: "共母线 CCF", desc: "PM-16 拔出 2N 隔离验证 Peukert 3.98m 衰减" },
    cut_cloud_data: { icon: "☁", name: "云数 6 案", desc: "在云与数据 6 案实验室拆过反事实护栏" },
    cut_edge_ai: { icon: "🤖", name: "边设 AI 8 案", desc: "在边缘·设施·AI 8 案实验室拆过反事实护栏" },
    oa_theater_tour: { icon: "🗺", name: "22 起全览", desc: "打开 22 起生产事故五阶段全景剧场" },
  };

  const TABS = [
    ...TAB_STANDALONE,     // 0..7: 原 8 起独立反事实实验
    TAB_CLOUD_DATA,        // 8: 云与数据 6 案实验室 (PM-08/09/10/12/14/15)
    TAB_EDGE_FACILITY_AI,  // 9: 边缘·设施·AI 8 案实验室 (PM-03/04/05/17/18/20/21/22)
    tabTheater,            // 10: 22 起五阶段全景剧场
  ];

  const TAB_STATE_FIELDS = {
    0: ["guardOn", "x"],
    1: ["guardOn", "x"],
    2: ["guardOn", "x"],
    3: ["guardOn", "x"],
    4: ["guardOn", "x"],
    5: ["guardOn", "x"],
    6: ["guardOn", "x"],
    7: ["guardOn", "x"],
    8: ["idx", "guardOn", "x"],
    9: ["idx", "guardOn", "x"],
    10: ["sel"],
  };

  PG.boot({
    book: {
      slug: "outage-anatomy",
      title: "世界级生产事故解剖录",
      siteTitle: "世界级生产事故解剖录 · 手绘交互游乐场",
      home: "../",
    },
    tabs: TABS,
    badges: BADGES,
    stateFields: TAB_STATE_FIELDS,
  });
})();
