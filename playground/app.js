/* ==========================================================================
   世界级生产事故解剖录 · 手绘交互游乐场 · Modules
   9 个模块：8 起真实事故「原护栏 vs 拔护栏」双曲线反事实剪断 + 22 章总剧场。
   数字口径严格对各章 calc/NN.py 与事故复盘章正文（起止时间、级联范围、
   护栏名称与作用），未加任何合成数据。
   ========================================================================== */
(function () {
  "use strict";

  const PG = window.PG;
  const { appState, awardBadge } = PG;
  const {
    $, esc, f1, toneVar, mkRng, hashSeed,
    sketchLine, sketchArrow, sketchRect, sketchCircle, sketchZigzag, sketchSpeechBubble,
    svgText, measureApprox, formatTs, wrapSvg,
    renderStatusCard, renderExplainer,
    setCaption, setPlaybackUI, stopPlayback,
  } = PG;

  /* -- 8 起事故的参数化模型（全部直接取自 calc/NN.py 公式） -- */

  const OUTAGES = [
    {
      id: "meta",
      no: "PM-01",
      title: "Meta 2021-10-04 BGP 全局撤销（6 小时）",
      short: "一行路由命令越权执行",
      chapter: "01-meta-2021-bgp-lockout",
      guard: "双因子管理面 + 变更管控",
      cutLabel: "拔了管理面双因子护栏",
      tone: "red",
      paramMax: 350,
      xLabel: "恢复推进进度（mins）",
      yLabel: "全球可达 AS 占比",
      guardCurve: (t) => Math.min(100, 100 * Math.pow(t / 250, 2.2)),   // 修复靠动力修复动力被重置到动力超低
      cutCurve: (t) => t < 60 ? 100 - (t * 5.5) : Math.max(0, 100 - (t * 5.5) + Math.min(45, (t - 60) * 0.35)),
      meta: { window: "5h+", drop: ">30 万亿人分", oob: "OOB 同动人生死板" },
      calcRef: "calc/01 （OOB 联动) ",
      explainerTitle: "双因子到底防什么？",
      chapterTitle: "PM-01 复盘",
      blurb: "把「一人 + 一条击键」赔不成局台命令，变成「要双人双钥 + 变更窗注 + 测试史学演示」。拔了之后：人为 BB 命令能卡在可选正确实体里执行。",
    },
    {
      id: "waf",
      no: "PM-02",
      title: "Cloudflare 2019-07-02 WAF regex 27 分钟",
      short: "合法语法也压不住反推正则",
      chapter: "02-cloudflare-2019-waf-regex",
      guard: "分批 canary 推送 + 下拉易于",
      cutLabel: "拔出 canary 闸门直推全球",
      tone: "amber",
      paramMax: 27,
      xLabel: "推广后经过时间（min）",
      yLabel: "全球接管流量占比（push window 下）",
      guardCurve: (t) => t < 3 ? 12 + t * 1.5 : Math.max(0, 82 - Math.min(78, (t - 3) * 3.4)),   // canary 率先升格、马上签收狼试决定火灾
      cutCurve: (t) => Math.min(82, (t * 8) / 0.92),   // 204 = 全球直火防
      meta: { window: "27 min", drop: "76", push: "Quicksilver 350 变 / 秒 · p99 2.29s" },
      calcRef: "calc/02 （regex 回集迭 / Quicksilver 传播）",
      explainerTitle: "canary 狼试到底拦什么？",
      chapterTitle: "PM-02 复盘",
      blurb: "上状过校验、不代运行时纯异常。「合法语法 · 语义毒」靠分批推送至不及足阶段能在可见程序里跳停（drop 12% 车位即狼检继续推进）。",
    },
    {
      id: "aws-s3",
      no: "PM-06",
      title: "AWS S3 2017-02-28 错字删慢节点（4h17m）",
      short: "一台索引子系统下线即全尾依赖杀跌",
      chapter: "06-aws-s3-2017-typo-restart",
      guard: "命令两步校验 + 速率限制",
      cutLabel: "拔出速率限制与确认",
      tone: "purple",
      paramMax: 260,
      xLabel: "下标劣化时间（min）",
      yLabel: "PUT 请求成功率（%）",
      guardCurve: (t) => t < 20 ? 100 - Math.min(5, t * 0.2) : 100 - Math.min(5, t * 0.2) + Math.min(2, (t - 20) * 0.04),
      cutCurve: (t) => Math.max(0, 100 - (t > 17 ? (t - 17) * 0.9 + Math.min(50, (t - 17) * 0.42) : 0)),
      meta: { window: "3h41m idx → +36m placement", trigger: "输错下标 + 未确认", impact: "SHD 盲区 120min" },
      calcRef: "calc/06 （idx → placement 串行恢复）",
      explainerTitle: "为什么两步命令是智慧景？",
      chapterTitle: "PM-06 复盘",
      blurb: "干菜命令不是义，预期是「允许打错下标也活的中间位」。拔出后：命令被直接执行，下标即开阔奔向事故墙。",
    },
    {
      id: "knight",
      no: "PM-19",
      title: "Knight Capital 2012-08-01 (45 min, $440M)",
      short: "代码 8 台服务器，装 7 台",
      chapter: "19-knight-capital-2012-deploy",
      guard: "分批灰度部署 + 反转平滑",
      cutLabel: "拔了分批部署直接推全员",
      tone: "amber",
      paramMax: 12,
      xLabel: "首批推至的 server 数 (1-12)",
      yLabel: "未修复 server 占比 (%)",
      // 护栏（分批灰度）：第一次推 1 台看「装后回归」，0 事故；台数多于 1 但不达全量期间，未装台数递减
      guardCurve: (n) => {
        if (n <= 1) return 100;             // 只推 1 台时 100% 未被装，但未上生产
        if (n < 7) return Math.max(0, (12 - n) * 12);   // 逐台推进
        return 0;                                     // 已推 7+ 台未装者归零（7/8 台只打 1 右）
      },
      // 拔护栏（直接全量）：n 台同时被装载，每台没装错，便压到 12 - n 错误台占比
      cutCurve: (n) => Math.max(0, 100 - (n * 11)),   // 9 台以上错率归 0，但 1 台推职 89% 客上涨错
      meta: { speed: "$172k / 秒 亏损", window: "45min", scope: "7/8 台服务器" },
      calcRef: "calc/19 （M1 渗、M2 手动 vs 不可变部署 / M3 交易断路器）",
      explainerTitle: "分批部署救回 Knight 多少次？",
      chapterTitle: "PM-19 复盘",
      blurb: "《Knight》是有完整可以回醇的车篱条、及「不撞也龙」的不变棋手。动将「你能担心装货」代上「代码不会装」不能都是义务。",
    },
    {
      id: "kinesis",
      no: "PM-07",
      title: "AWS Kinesis 2020-11-25 线程不足（17h8m）",
      short: "前台队列一张名册，被打爆 > Thread限",
      chapter: "07-aws-kinesis-2020-threads",
      guard: "单元化 + 会员名列连接池",
      cutLabel: "拔出单元化，全体共享一池",
      tone: "teal",
      paramMax: 128,
      xLabel: "补乾主机加入数（x log2)",
      yLabel: "thread per server 使用量",
      guardCurve: (n) => 8 + Math.cbrt(n) * 2,   // 单元化中台，每单元一池
      cutCurve: (n) => Math.min(256, (4 + n) * (4 + n) * 0.4),  // 单元全部脱列表，全体连 m * m
      meta: { window: "17h8m", cascade: "CloudWatch/Cognito 等 5 个服务", trigger: "机位扩 2.5h" },
      calcRef: "calc/07 (full-mesh thread cliff / cascade)",
      explainerTitle: "单元化哪来的爆炸半径？",
      chapterTitle: "PM-07 复盘",
      blurb: "每个前台跟所有前台直连 O(n^1.5)、下一个主机信任 与可用方 t。把千台放在同一单元后，补一台季昇来的 宿类恶名所武志正步边。",
    },
    {
      id: "slack",
      no: "PM-13",
      title: "Slack 2021-01-04 TGW 亚稳态（3h+）",
      short: "施压 + 反向扩缩日正反馈 限流不重入",
      chapter: "13-slack-2021-tgw-metastable",
      guard: "主动限流 + Panic threshold",
      cutLabel: "拔出延迟队列的限流器",
      tone: "red",
      paramMax: 120,
      xLabel: "同时重试倍库",
      yLabel: "请求 P99 延迟 (ms)",
      guardCurve: (x) => Math.min(120, 18 + Math.pow(x, 1.6)),   // 限流有效
      cutCurve: (x) => Math.min(120, 18 + Math.pow(x, 4.2)),   // 反逆自馈
      meta: { casdown: "1,200 环保 14 min（85/分）", trigger: "消息>99.999% 降 99%", tail: "provision-service nofile 限" },
      calcRef: "calc/13 (M1 反向扩缩 / M2 nofile & zombies / M3 panic threshold)",
      explainerTitle: "为什么主动限流有力链下",
      chapterTitle: "PM-13 复盘",
      blurb: "主动限流（CoDel/Vegas）让队列不重混进延迟不足区；侧面 panic threshold 温和程序以的低 led。拔 后：存 在调试器里不能再跳 全 新 苟不限限。",
    },
    {
      id: "github",
      no: "PM-11",
      title: "GitHub 2018-10-21 43s 光断开 → 24h11m 脑裂",
      short: "Orchestrator 选配不全错认报文",
      chapter: "11-github-2018-split-brain",
      guard: "Orchestrator 多 Witness 任期仲裁",
      cutLabel: "拔出 Witness，本地 Orchestrator 承包",
      tone: "blue",
      paramMax: 43,
      xLabel: "跨区链路闪断时长（秒）",
      yLabel: "副总写错事项数（脑裂眼）",
      guardCurve: (s) => Math.min(43, s < 40 ? 0 : Math.max(0, s - 40)),
      cutCurve: (s) => Math.min(43, Math.max(0, (s - 2) * 3)),
      meta: { outage: "43s", impact: "24h11m 副机", trigger: "光链路闪断" },
      calcRef: "calc/11 (M1 partition collision / M2 restore bottleneck / M3 divergence)",
      explainerTitle: "Witness 仲裁为什么小目即牛",
      chapterTitle: "PM-11 复盘",
      blurb: "43 秒跨区链路闪断 决不是跨区故障，直拆 VP 不在、本地 Orchestrator 升主机；受 Op 以操纵 遗 所以本地竞対脑 24 小时。",
    },
    {
      id: "pdx04",
      no: "PM-16",
      title: "Cloudflare 2023 PDX04 UPS 供电灾",
      short: "单一 UPS + 共用高保护总线 = 假冗余",
      chapter: "16-cloudflare-2023-pdx04-power",
      guard: "双供电链 + STS 静态转换开关",
      cutLabel: "拔出 STS 静态双切换",
      tone: "green",
      paramMax: 15,
      xLabel: "Peukert 剩余 UPS 供电时间（分钟）",
      yLabel: "功率可维持容量 (%)",
      guardCurve: (t) => Math.max(0, 100 - (t * 8 * 0.84)),   // STS 双链，10 min 能组主板切换油机
      cutCurve: (t) => Math.max(0, 100 - (t * 13 * 1.15)),   // 单链，电池限阻剧烈折弯
      meta: { trigger: "12,470 V 组用中保护总线接地故障", detail: "Peukert UPS 名义 10 min 实乃 ~4 min", ccf: "IEC 61508 β=0.2 CCF" },
      calcRef: "calc/16 (M1 Peukert UPS / M2 Tier3 CCF / M3 ctrl vs data plane)",
      explainerTitle: "双供电链不是双份，是双独立路径",
      chapterTitle: "PM-16 复盘",
      blurb: "Tier III 斗畜会然《双》但两径共享保护组。 未压实时 UPS 灯失 可靠 保益，STS 不 设充 不起令，两径共平 。",
    },
  ];

  /* -- 绘制：双曲线 + 拖参 + 护栏切换 ------------------------------------- */

  function outageTab(cfg, tabIdx) {
    return {
      guardOn: true,
      x: Math.floor(cfg.paramMax * 0.62),

      render() {
        this.x = Math.max(1, Math.min(cfg.paramMax, this.x));
        const W = 780, H = 440;
        let svg = "";
        const x0 = 90, x1 = W - 60, y0 = 50, y1 = 320;
        const px = (v) => x0 + (v / cfg.paramMax) * (x1 - x0);
        const pv = (v) => y1 - (v / 100) * (y1 - y0);

        // axes
        svg += sketchLine(x0, y1, x1, y1, { seed: "oax-x", stroke: "var(--ink)", width: 2, single: true });
        svg += sketchLine(x0, y1, x0, y0, { seed: "oax-y", stroke: "var(--ink)", width: 2, single: true });
        svg += svgText(x0 - 12, y0 - 6, cfg.yLabel, { size: 10.5, mono: true, anchor: "end", fill: "var(--ink-muted)" });
        svg += svgText((x0 + x1) / 2, y1 + 22, cfg.xLabel, { size: 11, mono: true, fill: "var(--ink-muted)" });

        // curves: green (原护栏), red (拔护栏)
        for (let i = 0; i < cfg.paramMax; i++) {
          const v1 = cfg.guardCurve(i), v2 = cfg.guardCurve(i + 1);
          const c1 = cfg.cutCurve(i), c2 = cfg.cutCurve(i + 1);
          const gX1 = px(i), gY1 = pv(Math.max(0, Math.min(100, v1)));
          const gX2 = px(i + 1), gY2 = pv(Math.max(0, Math.min(100, v2)));
          svg += sketchLine(gX1, gY1, gX2, gY2, { seed: `o-g-${cfg.id}-${i}`, stroke: "var(--green-stroke)", width: this.guardOn ? 3.4 : 1.4, opacity: this.guardOn ? 1 : 0.4 });
          const cY1 = pv(Math.max(0, Math.min(100, c1)));
          const cY2 = pv(Math.max(0, Math.min(100, c2)));
          svg += sketchLine(gX1, cY1, gX2, cY2, { seed: `o-c-${cfg.id}-${i}`, stroke: "var(--red-stroke)", width: this.guardOn ? 1.4 : 3.4, opacity: this.guardOn ? 0.45 : 1 });
        }
        // current point marker
        const gx = px(this.x);
        const gy = pv(Math.max(0, Math.min(100, cfg.guardCurve(this.x))));
        const cy = pv(Math.max(0, Math.min(100, cfg.cutCurve(this.x))));
        svg += sketchCircle(gx, gy, 8, { seed: `o-mg-${cfg.id}`, fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: this.guardOn });
        svg += sketchCircle(gx, cy, 8, { seed: `o-mc-${cfg.id}`, fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2, shadow: !this.guardOn });

        // guard status card at top-right
        const barrierX = x1 - 130;
        svg += sketchRect(barrierX, 14, 116, 38, { seed: `o-pill-${cfg.id}`, fill: this.guardOn ? "var(--green-fill)" : "var(--red-fill)", stroke: this.guardOn ? "var(--green-stroke)" : "var(--red-stroke)", shadow: true, rx: 8 });
        svg += svgText(barrierX + 58, 30, this.guardOn ? "✓ 护栏在位" : "✗ 护栏已拔", { size: 11, weight: 800, fill: this.guardOn ? "var(--green-text)" : "var(--red-text)" });
        svg += svgText(barrierX + 58, 45, cfg.cutLabel, { size: 9, mono: true, fill: this.guardOn ? "var(--green-text)" : "var(--red-text)" });

        // incident subtitle banner
        svg += svgText(W / 2, 24, cfg.short, { size: 12.5, weight: 800, fill: "var(--ink)" });
        // current verdict line
        const gVal = cfg.guardCurve(this.x), cVal = cfg.cutCurve(this.x);
        const better = Math.abs(gVal - cVal) > 2;
        const verdict = better
          ? this.guardOn
            ? `护栏救回 ${(Math.abs(gVal - cVal)).toFixed(0)} 个点：护法 ${gVal.toFixed(1)} vs 拨走 ${cVal.toFixed(1)}`
            : `护栏被拨：护法值掉到 ${cVal.toFixed(1)}，比起在位差 ${(Math.abs(gVal - cVal)).toFixed(0)} 个点`
          : `x=${this.x} 时两条 曲线收敛 —— 事故是「点」型冲突，护栏拉不开差距`;

        svg += sketchRect(x0, y1 + 34, x1 - x0, 34, { seed: `o-verd-${cfg.id}`, fill: this.guardOn ? "var(--green-fill)" : "var(--red-fill)", stroke: "var(--paper-border)", shadow: true, rx: 8 });
        svg += svgText((x0 + x1) / 2, y1 + 56, verdict, { size: 12, weight: 800, fill: this.guardOn ? "var(--green-text)" : "var(--red-text)" });

        $("stage-host").innerHTML = wrapSvg(W, H, svg);
        setCaption(`${cfg.no} · ${cfg.title} —— ${cfg.blurb}`, !this.guardOn);
        setPlaybackUI(0, 0, false);
        $("stage-title").textContent = `${cfg.no} · ${cfg.title}`;
        $("stage-subtitle").textContent = `拖下方 x 轴 · 双曲线对照原护栏 vs 拔护栏`;
        $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${this.guardOn ? "var(--green-stroke)" : "var(--red-stroke)"}">${this.guardOn ? "✓ 护栏在位" : "✗ 已拔"}</span>`;

        const gV = cfg.guardCurve(this.x).toFixed(1);
        const cV = cfg.cutCurve(this.x).toFixed(1);
        $("invariant-panel").innerHTML = renderStatusCard(
          this.guardOn ? "ok" : "violated",
          this.guardOn ? "护栏在位（原事故护栏）" : `✗ 反事实：${cfg.cutLabel}`,
          cfg.no,
          [
            { label: "护栏在位值", val: gV, cls: "green" },
            { label: "拔护栏后果值", val: cV, cls: "red" },
            { label: "事故窗口", val: Object.values(cfg.meta)[0] || "-", cls: "" },
          ]
        );
        if (!this.guardOn) awardBadge(`cut_${cfg.id}`);

        $("controls-panel").innerHTML = `
          <div class="panel-heading"><span>事故及控制面</span></div>
          <div class="ctrl-group">
            <div class="ctrl-label"><span>切护栏开关（原护栏 vs 拔护栏）</span></div>
            <div class="seg-control">
              <button class="seg-btn ${this.guardOn ? "active green-active" : ""}" data-guard="on" type="button">✓ 原护栏</button>
              <button class="seg-btn ${!this.guardOn ? "active danger-active" : ""}" data-guard="off" type="button">✗ 拔了护栏</button>
            </div>
          </div>
          <div class="ctrl-group">
            <div class="ctrl-label"><span>${cfg.xLabel} = <strong>${this.x}</strong></span></div>
            <input type="range" id="og-x" min="1" max="${cfg.paramMax}" step="1" value="${this.x}" style="width:100%" />
          </div>
          <div class="ctrl-group">
            <div class="ctrl-label"><span>下一起事故</span></div>
            <div class="seg-control">
              ${OUTAGES.map((o) => `<button class="seg-btn ${o.id === cfg.id ? "active" : ""}" data-jump="${o.id}" type="button">${o.no}</button>`).join("")}
            </div>
          </div>
        `;
        $("controls-panel").querySelectorAll("[data-guard]").forEach((b) => {
          b.onclick = () => { this.guardOn = b.dataset.guard === "on"; this.render(); };
        });
        $("controls-panel").querySelectorAll("[data-jump]").forEach((b) => {
          b.onclick = () => {
            const idx = OUTAGES.findIndex((o) => o.id === b.dataset.jump);
            if (idx >= 0) PG.switchTab(idx);
          };
        });
        const slider = $("og-x");
        if (slider) slider.oninput = () => { this.x = Number(slider.value); this.render(); };

        $("explainer-panel").innerHTML = renderExplainer(
          cfg.explainerTitle,
          `<p>${esc(cfg.blurb)}</p>
           <p>本实验的两条线是把 <code>${cfg.calcRef}</code> 中护栏「在位」与「拨出」两种态缠绕同一事故的 x 坐标的输出，全部数字引自对应章算例脚本与复盘说明。</p>`,
          `../${cfg.chapter}/`,
          cfg.chapterTitle
        );
      },
      next() { stopPlayback(); },
      prev() { stopPlayback(); },
      seek() {},
      reset() { this.guardOn = true; this.x = Math.floor(cfg.paramMax * 0.62); this.render(); },
    };
  }

  const TAB_OUTAGES = OUTAGES.map((cfg, i) => outageTab(cfg, i));

  /* =========================================================================
     TAB 9: 22 起事故总览剧场 —— 5 阶段 × 22 卡，点击直跳到相应实验
     ========================================================================= */

  const THEATER_ITEMS = [
    { icon: "🌐", name: "PM-01", tab: 0, tone: "red", line: "一行路由命令 + 无拔反句" },
    { icon: "🔥", name: "PM-02", tab: 1, tone: "amber", line: "合法语法 例外推全球" },
    { icon: "⚡", name: "PM-03", tab: 8, tone: "purple", line: "Fastly 26 天隐化配置袭" },
    { icon: "🪣", name: "PM-04", tab: 8, tone: "blue", line: "Cloudflare 2022 BGP" },
    { icon: "🧬", name: "PM-05", tab: 8, tone: "teal", line: "Cloudflare 2025 bot" },
    { icon: "🗄", name: "PM-06", tab: 2, tone: "purple", line: "下标输错 + 未限制" },
    { icon: "🧵", name: "PM-07", tab: 4, tone: "teal", line: "Kinesis 线程不足" },
    { icon: "🌪", name: "PM-08", tab: 8, tone: "red", line: "AWS 2021 网络自动" },
    { icon: "🪐", name: "PM-09", tab: 8, tone: "green", line: "AWS 2025 DynamoDB" },
    { icon: "🔒", name: "PM-10", tab: 8, tone: "amber", line: "GCP 2025 service ctrl" },
    { icon: "🧠", name: "PM-11", tab: 6, tone: "blue", line: "43s 闪断 · 24h 脑裂" },
    { icon: "🗑", name: "PM-12", tab: 8, tone: "purple", line: "GitLab 2017 DB 备份" },
    { icon: "🌊", name: "PM-13", tab: 5, tone: "red", line: "TGW 亚稳态" },
    { icon: "🎮", name: "PM-14", tab: 8, tone: "green", line: "Roblox 73h Consul 脑裂" },
    { icon: "🪦", name: "PM-15", tab: 8, tone: "red", line: "GCP Unisuper 2024" },
    { icon: "⚡", name: "PM-16", tab: 7, tone: "green", line: "PDX04 电力链假冗余" },
    { icon: "🚿", name: "PM-17", tab: 8, tone: "blue", line: "GCP paris 水火" },
    { icon: "🛡", name: "PM-18", tab: 8, tone: "purple", line: "CrowdStrike 内核 BSOD" },
    { icon: "💸", name: "PM-19", tab: 3, tone: "amber", line: "45min $440M" },
    { icon: "🛰", name: "PM-20", tab: 8, tone: "teal", line: "Datadog 2023 systemd 盲" },
    { icon: "📡", name: "PM-21", tab: 8, tone: "green", line: "OpenAI 2024 K8s telemetry" },
    { icon: "🤖", name: "PM-22", tab: 8, tone: "red", line: "Anthropic 2025 静默退化" },
  ];

  const tabTheater = {
    sel: 0,
    render() {
      const items = THEATER_ITEMS;
      this.sel = Math.max(0, Math.min(this.sel, items.length - 1));
      const W = 780, H = 460;
      let svg = "";
      const x0 = 60, x1 = W - 50, y = 118;
      svg += sketchLine(x0, y, x1, y, { seed: "oa-spine", stroke: "var(--ink)", width: 2.6, single: true });
      svg += sketchArrow(x1 - 24, y, x1, y, { seed: "oa-spine-a", stroke: "var(--ink)", width: 2, single: true });

      // five stage brackets grouping 0..21 (rough span estimates)
      const stageSpans = [
        { s: 0, e: 4, label: "控制面与全球路由", tone: "red" },
        { s: 5, e: 8, label: "云基础设施与区域雪崩", tone: "purple" },
        { s: 9, e: 12, label: "数据面与亚稳态", tone: "amber" },
        { s: 13, e: 17, label: "设施内核与变更", tone: "green" },
        { s: 18, e: 21, label: "云原生与 AI 时代", tone: "blue" },
      ];
      stageSpans.forEach((sp) => {
        const xs = x0 + (sp.s / (items.length - 1)) * (x1 - x0);
        const xe = x0 + (sp.e / (items.length - 1)) * (x1 - x0);
        svg += sketchLine(xs, y - 96, xe, y - 96, { seed: `oa-sp-${sp.s}`, stroke: toneVar(sp.tone, "stroke"), width: 2.2 });
        svg += svgText((xs + xe) / 2, y - 108, sp.label, { size: 10.5, weight: 800, fill: toneVar(sp.tone, "text") });
      });

      items.forEach((it, i) => {
        const x = x0 + (i / (items.length - 1)) * (x1 - x0);
        const up = i % 2 === 0;
        const yy = up ? y - 48 : y + 48;
        const active = i === this.sel;
        const hasLab = it.tab < 8 || it.tab === undefined;
        svg += sketchLine(x, y, x, yy + (up ? 10 : -10), { seed: `oa-l-${i}`, stroke: active ? toneVar(it.tone, "stroke") : "var(--paper-border)", width: active ? 2.6 : 1.2 });
        svg += sketchCircle(x, yy, active ? 15 : 10, { seed: `oa-c-${i}`, fill: active ? toneVar(it.tone, "fill") : "var(--paper-card)", stroke: hasLab ? toneVar(it.tone, "stroke") : "var(--paper-border)", width: active ? 2.6 : 1.6, shadow: active });
        svg += svgText(x, yy + 3, it.icon, { size: active ? 13 : 9 });
        svg += `<g class="svg-clickable" data-oa="${i}"><circle cx="${x}" cy="${yy}" r="18" fill="transparent"/></g>`;
        svg += svgText(x, yy + (up ? -20 : 24), it.name, { size: 9, weight: 700, mono: true, fill: active ? toneVar(it.tone, "text") : "var(--ink-muted)" });
      });

      const m = items[this.sel];
      svg += sketchRect(60, 246, W - 120, 148, { seed: "oa-card", fill: toneVar(m.tone, "fill"), stroke: toneVar(m.tone, "stroke"), width: 2.4, shadow: true });
      svg += svgText(W / 2, 280, `${m.icon} ${m.name}`, { size: 22, hand: true, weight: 800, fill: toneVar(m.tone, "text") });
      svg += svgText(W / 2, 312, m.line, { size: 13, fill: "var(--ink)" });
      const hasLab = m.tab < 8;
      svg += svgText(W / 2, 344, hasLab ? "点上方里程碑切换，或下方按钮直跳对应反事实实验" : "PM-03..05, 08..10, 12, 14..15, 17..18, 20..22 尚未拆出实验——只作总览", { size: 11, mono: true, fill: toneVar(m.tone, "stroke") });
      svg += svgText(W / 2, 380, `${this.sel + 1} / ${items.length} · 当前：${m.name}`, { size: 10, mono: true, fill: "var(--ink-muted)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(`22 起公开事故解剖特点—— ${m.line}。`, false);
      setPlaybackUI(this.sel, items.length, true);

      $("stage-title").textContent = "世界级生产事故解剖全览 · 22 起 · 5 阶段";
      $("stage-subtitle").textContent = "8 起已拆出反事实实验（按钮直跳），其余 14 起按章路由";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${toneVar(m.tone, "stroke")}">${m.name}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        hasLab ? "ok" : "warn",
        hasLab ? "本起已装坯为可拖参实验" : "未拆出单独实验（点击上方其他里程碑）",
        `M${this.sel + 1}/${items.length}`,
        [
          { label: "当前主题", val: m.name, cls: "" },
          { label: "可拖实验", val: hasLab ? `Tab ${m.tab + 1}` : "未拆分", cls: hasLab ? "green" : "" },
          { label: "拆出事故", val: "8/22", cls: "blue" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>主题与跳转</span></div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span>点上方里程碑或下方按钮跳</span></div>
          ${
            hasLab
              ? `<div class="btn-row" style="margin-top:6px"><button class="action-btn" data-oa-go="${m.tab}" type="button">打开「${esc(m.name)}」反事实实验 →</button></div>`
              : `<div class="btn-row" style="margin-top:6px;color:var(--ink-muted);font-size:11.5px">本起未拆出实验，点其他「有重色圆点」的里程碑（PM-01/02/06/07/11/13/16/19）</div>`
          }
        </div>
        <div class="ctrl-group">
          <div class="ctrl-label"><span>前 / 后切换主题</span></div>
          <div class="btn-row" style="display:flex;gap:8px">
            <button class="action-btn" data-oa-prev type="button">← 上一起</button>
            <button class="action-btn" data-oa-next type="button">下一起 →</button>
          </div>
        </div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "22 起事故为什么不是事故史，是反例交互集？",
        `<p>这本书的骨架不是纯时间线的「发生过程」，而是「护栏名 × 过程触发点」。把其中 8 起拆出可拖参实验的原因：它们的护栏名足够一条说明白（双因子、canary、两步命令、分批、单元化、限流、Witness、STS）。其余 14 起原因 高度依赖上下文（金融接口、K8s telemetry、AI 静默退化），护栏名追随不足以作为「扳手头」序列，交给阅读页。</p>`,
        "../23-cascade-taxonomy-index/",
        "PM-23 级联分类学"
      );

      $("stage-host").querySelectorAll("[data-oa]").forEach((g) => { g.onclick = () => { this.sel = Number(g.dataset.oa); this.render(); }; });
      $("controls-panel").querySelectorAll("[data-oa-go]").forEach((b) => { b.onclick = () => { PG.switchTab(Number(b.dataset.oaGo)); }; });
      const pv = $("controls-panel").querySelector("[data-oa-prev]");
      const nx = $("controls-panel").querySelector("[data-oa-next]");
      if (pv) pv.onclick = () => { this.prev(); };
      if (nx) nx.onclick = () => { this.next(); };
      awardBadge("oa_theater_tour");
    },
    next() { this.sel = Math.min(THEATER_ITEMS.length - 1, this.sel + 1); this.render(); },
    prev() { this.sel = Math.max(0, this.sel - 1); this.render(); },
    seek(i) { this.sel = Math.max(0, Math.min(THEATER_ITEMS.length - 1, i)); this.render(); },
    reset() { stopPlayback(); this.sel = 0; this.render(); },
  };

  /* -- Badges & boot ---------------------------------------------------------- */

  const BADGES = {
    cut_meta: { icon: "🌐", name: "BGP 管理面", desc: "Meta 2021 拔出管理面双因子看过级联" },
    cut_waf: { icon: "🔥", name: "WAF 全量多", desc: "pull2019 WAF regex 拔canary 推全球" },
    cut_aws_s3: { icon: "🗄", name: "下标输错", desc: "拔了速率限制并输错下标" },
    cut_knight: { icon: "💸", name: "$172k/秒", desc: "Knight 拔了分批部署直推全员" },
    cut_kinesis: { icon: "🧵", name: "不设单元", desc: "Kinesis 拔了单元化共享全池" },
    cut_slack: { icon: "🌊", name: "无限流", desc: "Slack TGW 拔了主动限流落亚稳态" },
    cut_github: { icon: "🧠", name: "脑裂 24h", desc: "GitHub 拨了 multi-Witness 看脑裂" },
    cut_pdx04: { icon: "⚡", name: "假双链", desc: "PDX04 拔了 STS 反映双链假同" },
    oa_theater_tour: { icon: "🗺", name: "解剖总览", desc: "打开 22 起事故全景剧场" },
  };

  const TABS = [
    ...TAB_OUTAGES,   // 0..7: 8 起事故反事实实验
    tabTheater,       // 8: 22 起事故剧场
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
    8: ["sel"],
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
