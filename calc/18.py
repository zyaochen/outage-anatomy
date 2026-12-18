#!/usr/bin/env python3
"""PM-18 quantitative models for the 2024-07-19 CrowdStrike global Windows BSOD outage.

Pure Python 3 standard library. Supports human-readable summary and `--json`.
All non-official operational parameters are explicitly tagged as illustrative (示意参数).
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


GLOBAL_AFFECTED_HOSTS = 8_500_000  # Microsoft official estimate (2024-07-20)
ACTUAL_PUSH_WINDOW_MIN = 78        # 2024-07-19 04:09 UTC -> 05:27 UTC (CrowdStrike PIR)


def model_manual_recovery() -> dict[str, Any]:
    """Model 1: Global manual Safe Mode / BitLocker recovery effort and large-enterprise recovery days."""
    work_hours_per_year = 2_000
    shift_hours_per_day = 8

    # Sensitivity sweep over manual hands-on time per host (minutes, illustrative)
    global_scenarios = []
    for label, mins_per_host in [
        ("乐观（云主机脚本拆盘或无 BitLocker）", 10.0),
        ("基准（Safe Mode + 取 48 位 BitLocker 密钥 + 删文件）", 15.0),
        ("偏紧（含远程指导与钥匙查询排队）", 20.0),
        ("悲观（机房/机场大屏/无人值守终端或 AD 同步受影响）", 30.0),
    ]:
        total_hours = GLOBAL_AFFECTED_HOSTS * (mins_per_host / 60.0)
        global_scenarios.append(
            {
                "scenario": label,
                "minutes_per_host_illustrative": mins_per_host,
                "total_person_hours": round(total_hours, 2),
                "total_person_days_8h": round(total_hours / shift_hours_per_day, 2),
                "total_person_years_2000h": round(total_hours / work_hours_per_year, 2),
            }
        )

    # Large enterprise case: 50,000 affected hosts, 200 IT engineers (illustrative)
    ent_hosts = 50_000
    ent_engineers = 200
    ent_scenarios = []
    for label, mins_per_host, effective_hours_per_day in [
        ("标准 8 小时班制 + 15 分钟/台", 15.0, 8.0),
        ("战时 10 小时轮班 + 15 分钟/台", 15.0, 10.0),
        ("含 30% 异地/物理往返长尾（加权 21 分钟/台，10 小时班）", 21.0, 10.0),
        ("50% 云虚机脚本 2 分钟/台 + 50% 物理机 20 分钟/台（加权 11 分钟/台，10 小时班）", 11.0, 10.0),
    ]:
        hosts_per_hour_per_eng = 60.0 / mins_per_host
        team_hosts_per_day = ent_engineers * hosts_per_hour_per_eng * effective_hours_per_day
        recovery_days = ent_hosts / team_hosts_per_day
        total_ent_hours = ent_hosts * (mins_per_host / 60.0)
        ent_scenarios.append(
            {
                "scenario": label,
                "affected_hosts": ent_hosts,
                "it_engineers": ent_engineers,
                "minutes_per_host_illustrative": mins_per_host,
                "effective_hours_per_day_illustrative": effective_hours_per_day,
                "team_hosts_per_day": round(team_hosts_per_day, 2),
                "total_person_hours": round(total_ent_hours, 2),
                "recovery_days": round(recovery_days, 2),
            }
        )

    return {
        "global_affected_hosts_official": GLOBAL_AFFECTED_HOSTS,
        "global_scenarios": global_scenarios,
        "enterprise_case": {
            "affected_hosts_illustrative": ent_hosts,
            "it_engineers_illustrative": ent_engineers,
            "scenarios": ent_scenarios,
        },
    }


def model_progressive_rings() -> dict[str, Any]:
    """Model 2: 78-minute global blast push vs 5-ring progressive deployment (0.1%/1%/5%/25%/100%, 30 min bake-in)."""
    rings = [
        ("Ring 0（金丝雀）", 0.001),
        ("Ring 1（早期验证）", 0.01),
        ("Ring 2（受控扩量）", 0.05),
        ("Ring 3（大规模灰度）", 0.25),
        ("Ring 4（全量发布）", 1.00),
    ]
    bake_in_min = 30
    total_gates = len(rings) - 1
    full_rollout_min = total_gates * bake_in_min

    # Poisson IPC activation check inside Ring 0 (illustrative lambda = 0.2 / min -> 1 IPC event every 5 min)
    ipc_rate_per_min = 0.2
    p_trigger_5m = 1.0 - math.exp(-ipc_rate_per_min * 5.0)
    p_trigger_30m = 1.0 - math.exp(-ipc_rate_per_min * bake_in_min)
    ring0_hosts = int(round(GLOBAL_AFFECTED_HOSTS * rings[0][1]))
    ring0_crashed_5m = round(ring0_hosts * p_trigger_5m, 1)
    ring0_crashed_30m = round(ring0_hosts * p_trigger_30m, 1)

    ring_results = []
    for idx, (name, share) in enumerate(rings):
        blast_hosts = int(round(GLOBAL_AFFECTED_HOSTS * share))
        compression = GLOBAL_AFFECTED_HOSTS / blast_hosts
        reduction_pct = (1.0 - share) * 100.0
        elapsed_before_ring_min = idx * bake_in_min
        ring_results.append(
            {
                "ring": name,
                "cumulative_share_pct": round(share * 100.0, 2),
                "blast_radius_hosts": blast_hosts,
                "compression_factor_vs_global": round(compression, 2),
                "blast_reduction_pct": round(reduction_pct, 2),
                "elapsed_min_to_enter_ring": elapsed_before_ring_min,
            }
        )

    return {
        "actual_push_window_min_official": ACTUAL_PUSH_WINDOW_MIN,
        "actual_avg_hosts_per_min": round(GLOBAL_AFFECTED_HOSTS / ACTUAL_PUSH_WINDOW_MIN, 2),
        "bake_in_min_per_gate_illustrative": bake_in_min,
        "full_rollout_time_min": full_rollout_min,
        "ring0_detection_check_illustrative": {
            "ipc_rate_per_min": ipc_rate_per_min,
            "ring0_hosts": ring0_hosts,
            "prob_trigger_within_5m_pct": round(p_trigger_5m * 100.0, 2),
            "expected_crashed_within_5m": ring0_crashed_5m,
            "prob_trigger_within_30m_pct": round(p_trigger_30m * 100.0, 2),
            "expected_crashed_within_30m": ring0_crashed_30m,
            "low_activity_1pct_crashed_hosts": round(ring0_hosts * 0.01, 1),
        },
        "rings": ring_results,
    }


def model_isolation_and_recovery() -> dict[str, Any]:
    """Model 3: Ring 0 BSOD lockout vs crash-loop counter vs user-mode isolation vs runtime bounds check."""
    baseline_mins_per_host = 15.0  # illustrative standard manual recovery time

    regimes = [
        {
            "regime": "方案 A（事发基线）：Ring 0 boot-start 驱动，无边界检查、无崩溃计数",
            "remote_recoverable_rate_pct": 0.0,
            "auto_recovery_window": "不可远程恢复（早于网络栈蓝屏自锁）",
            "residual_manual_rate": 1.0,
            "notes": "一旦落盘缺陷通道文件并进入 BSOD 重启循环，必须人工进安全模式/WinRE 删文件",
        },
        {
            "regime": "方案 B（内核护栏）：Ring 0 驱动 + 连续 3 次启动崩溃自动跳过通道文件",
            "remote_recoverable_rate_pct": 99.5,
            "auto_recovery_window": "约 3–5 分钟（3 次重启 × 45s 后进入安全跳过态拉取新文件）",
            "residual_manual_rate": 0.005,
            "notes": "0.5% 残余人工率（示意）对应脏断电卷损坏或 TPM/BitLocker 触发恢复态等边缘情形",
        },
        {
            "regime": "方案 C（用户态隔离）：最小内核采集器 + Ring 3 用户态解析器与隔离重启",
            "remote_recoverable_rate_pct": 99.99,
            "auto_recovery_window": "约 5–15 分钟（OS 与网络栈全程在线，仅安全服务进程重启并隔离规则）",
            "residual_manual_rate": 0.0001,
            "notes": "0.01% 残余人工率（示意）对应更新器损坏或磁盘异常等长尾主机",
        },
        {
            "regime": "方案 D（编译期+运行时校验）：字段数编译校验 + 解释器运行时边界检查",
            "remote_recoverable_rate_pct": 100.0,
            "auto_recovery_window": "0 秒中断（规则直接拒绝或返回安全错误码，进程不崩溃）",
            "residual_manual_rate": 0.0,
            "notes": "对应 CrowdStrike 2024-07-25 运行时边界检查与 07-27 编译期校验整改",
        },
    ]

    baseline_manual_hours = GLOBAL_AFFECTED_HOSTS * (baseline_mins_per_host / 60.0)
    results = []
    for item in regimes:
        manual_hosts = int(round(GLOBAL_AFFECTED_HOSTS * item["residual_manual_rate"]))
        remote_hosts = GLOBAL_AFFECTED_HOSTS - manual_hosts
        manual_hours = manual_hosts * (baseline_mins_per_host / 60.0)
        reduction_factor = (
            None if manual_hours == 0 else round(baseline_manual_hours / manual_hours, 2)
        )
        results.append(
            {
                "regime": item["regime"],
                "remote_recoverable_rate_pct": item["remote_recoverable_rate_pct"],
                "remote_recovered_hosts": remote_hosts,
                "manual_touch_hosts": manual_hosts,
                "manual_person_hours_15m_illustrative": round(manual_hours, 2),
                "manual_workload_reduction_factor": (
                    "∞（零人工触达）" if reduction_factor is None else f"{reduction_factor}x"
                ),
                "auto_recovery_window": item["auto_recovery_window"],
                "notes": item["notes"],
            }
        )

    return {
        "fleet_size_official": GLOBAL_AFFECTED_HOSTS,
        "manual_time_per_host_min_illustrative": baseline_mins_per_host,
        "baseline_manual_person_hours": round(baseline_manual_hours, 2),
        "regimes": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-18 CrowdStrike 2024 quantitative models")
    parser.add_argument("--json", action="store_true", help="Output JSON payload")
    args = parser.parse_args()

    payload = {
        "incident": "PM-18 CrowdStrike 2024-07-19 Windows BSOD",
        "model_1_manual_recovery": model_manual_recovery(),
        "model_2_progressive_rings": model_progressive_rings(),
        "model_3_isolation_and_recovery": model_isolation_and_recovery(),
    }

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print("=== PM-18 定量复算结果（CrowdStrike 2024-07-19 全球蓝屏） ===\n")

    m1 = payload["model_1_manual_recovery"]
    print(f"[模型 1] 全球人工恢复规模（官方口径：{m1['global_affected_hosts_official']:,} 台 Windows 设备）")
    for s in m1["global_scenarios"]:
        print(
            f"  - {s['scenario']}: {s['minutes_per_host_illustrative']:.0f} min/台 -> "
            f"{s['total_person_hours']:,.2f} 人时 / {s['total_person_days_8h']:,.2f} 人日(8h) / "
            f"{s['total_person_years_2000h']:,.2f} 人年(2000h)"
        )
    print("\n  大型企业算例（示意：50,000 台受影响终端 / 200 名 IT 工程师）：")
    for s in m1["enterprise_case"]["scenarios"]:
        print(
            f"  - {s['scenario']}: 团队日处理 {s['team_hosts_per_day']:,.2f} 台/天 -> "
            f"需 {s['recovery_days']:.2f} 天（总计 {s['total_person_hours']:,.2f} 人时）"
        )

    m2 = payload["model_2_progressive_rings"]
    print(
        f"\n[模型 2] 78 分钟全球直推（均速 {m2['actual_avg_hosts_per_min']:,.2f} 台/分钟）"
        f" vs 五环灰度（每环 {m2['bake_in_min_per_gate_illustrative']} min 烘焙，全量耗时 {m2['full_rollout_time_min']} min）"
    )
    for r in m2["rings"]:
        print(
            f"  - {r['ring']} ({r['cumulative_share_pct']}%): 爆炸半径 {r['blast_radius_hosts']:,} 台 | "
            f"压缩 {r['compression_factor_vs_global']:.0f}x（降幅 {r['blast_reduction_pct']:.2f}%）| "
            f"进入时刻 T+{r['elapsed_min_to_enter_ring']} min"
        )
    d = m2["ring0_detection_check_illustrative"]
    print(
        f"  - Ring 0 检测灵敏度（示意 λ={d['ipc_rate_per_min']}/min）: "
        f"5 min 内单机触发概率 {d['prob_trigger_within_5m_pct']}%（约 {d['expected_crashed_within_5m']:,.1f} 台蓝屏），"
        f"30 min 内 {d['prob_trigger_within_30m_pct']}%（约 {d['expected_crashed_within_30m']:,.1f} 台）；"
        f"即便仅 1% 主机活跃也将出现 {d['low_activity_1pct_crashed_hosts']:.0f} 台蓝屏。"
    )

    m3 = payload["model_3_isolation_and_recovery"]
    print(
        f"\n[模型 3] Ring 0 自锁 vs 崩溃计数 vs 用户态隔离（基线人工耗时 {m3['baseline_manual_person_hours']:,.2f} 人时）"
    )
    for r in m3["regimes"]:
        print(
            f"  - {r['regime']}\n"
            f"    远程可恢复率 {r['remote_recoverable_rate_pct']}% | "
            f"需人工触达 {r['manual_touch_hosts']:,} 台 | "
            f"人工工作量 {r['manual_person_hours_15m_illustrative']:,.2f} 人时 | "
            f"人工压缩倍数 {r['manual_workload_reduction_factor']}"
        )


if __name__ == "__main__":
    main()
