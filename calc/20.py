#!/usr/bin/env python3
"""PM-20 定量复算脚本：Datadog 2023 监控失明事故。

包含三个纯标准库定量模型（所有未由官方披露的节点数、配额与容量参数均明确标注为「示意」）：
1. 统一 1 小时全球自动更新窗 vs 按区域错峰 24 小时不可变蓝绿滚动的共因爆炸半径对比
2. 大规模节点同步替换撞穿云 API 限流（令牌桶离散仿真与重试放大）
3. 父子 K8s 集群三层串行冷启动耗时 + 实时遥测优先 vs 历史积压争抢资源的恢复对比
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_1_common_mode_blast_radius() -> dict[str, Any]:
    """模型 1：全球同步 1 小时自动更新窗口 vs 24 小时区域错峰不可变蓝绿发布。"""
    # 示意集群规模（贴合官方披露：5 个独立区域横跨 3 大云，全网超 90% 节点运行 Ubuntu 22.04，1 小时内超 60% 全网节点失联）
    regions = {
        "US1 (AWS)": 20000,
        "EU1 (GCP)": 15000,
        "US3 (Azure)": 6000,
        "US4 (Undisclosed Cloud)": 4500,
        "US5 (GCP)": 4500,
    }
    total_nodes = sum(regions.values())  # 50,000（示意）
    ubuntu_2204_ratio = 0.92  # 示意：截至 3 月 8 日全网 >90% 节点运行 Ubuntu 22.04 + systemd v249 + Cilium
    unattended_hit_ratio = 0.68  # 示意：其中约 2/3 在 06:00–07:00 UTC 窗口命中重启（合计全网 62.56% 失联）

    region_breakdown: dict[str, dict[str, Any]] = {}
    total_vuln = 0
    total_offline_sync = 0
    for name, count in regions.items():
        vuln = int(round(count * ubuntu_2204_ratio))
        offline = int(round(vuln * unattended_hit_ratio))
        total_vuln += vuln
        total_offline_sync += offline
        region_breakdown[name] = {
            "total_nodes": count,
            "ubuntu_2204_nodes": vuln,
            "offline_in_1h": offline,
            "offline_pct": round(offline / count * 100.0, 2),
        }

    sync_global_offline_pct = round(total_offline_sync / total_nodes * 100.0, 2)

    # 均匀分布的 apt-daily-upgrade.timer（60 分钟随机抖动）随时间累计失联曲线
    timeline_curve = []
    for minute in (10, 20, 29, 30, 45, 60):
        frac = minute / 60.0
        nodes_down = int(round(total_offline_sync * frac))
        timeline_curve.append(
            {
                "minute_after_0600_utc": minute,
                "offline_nodes": nodes_down,
                "global_offline_pct": round(nodes_down / total_nodes * 100.0, 2),
            }
        )

    # 对照组：24 小时跨区域错峰不可变镜像蓝绿滚动（从最小区域 US5 开始，先 1% 金丝雀观察 30 min，失败自动熔断）
    smallest_region_nodes = min(regions.values())  # 4,500
    canary_pct = 0.01
    wave1_pct = 0.10
    canary_nodes = int(round(smallest_region_nodes * canary_pct))  # 45
    wave1_nodes = int(round(smallest_region_nodes * wave1_pct))  # 450

    # 蓝绿启动验证：不可变新节点冷启动时 systemd-networkd 先于 Cilium 启动，不触发热重启路由清空；
    # 即便假设存在某种运行时缺陷在金丝雀/首波触发，爆炸半径也严格锁在单一区域单波次内
    canary_global_pct = round(canary_nodes / total_nodes * 100.0, 4)
    wave1_global_pct = round(wave1_nodes / total_nodes * 100.0, 4)

    return {
        "note": "节点绝对数量与 OS 占比为贴合官方比例（全网超 90% 运行 Ubuntu 22.04，其中约 2/3 在窗口内命中致全网超 60% 失联）构建的示意口径",
        "total_nodes_illustrative": total_nodes,
        "regions_count": len(regions),
        "clouds_count": 3,
        "ubuntu_2204_ratio": ubuntu_2204_ratio,
        "ubuntu_2204_nodes": total_vuln,
        "unattended_hit_ratio": unattended_hit_ratio,
        "sync_1h_window": {
            "window_utc": "06:00-07:00 UTC",
            "offline_nodes": total_offline_sync,
            "global_offline_pct": sync_global_offline_pct,
            "regions_impacted": 5,
            "clouds_impacted": 3,
            "timeline_curve": timeline_curve,
            "region_breakdown": region_breakdown,
        },
        "staggered_24h_immutable_blue_green": {
            "region_stagger_hours": 6,
            "total_rollout_hours": 24,
            "canary_nodes": canary_nodes,
            "canary_global_pct": canary_global_pct,
            "wave1_nodes": wave1_nodes,
            "wave1_global_pct": wave1_global_pct,
            "regions_impacted_on_halt": 1,
            "clouds_impacted_on_halt": 1,
            "blast_radius_reduction_vs_canary": round(total_offline_sync / canary_nodes, 1),
            "blast_radius_reduction_vs_wave1": round(total_offline_sync / wave1_nodes, 1),
        },
    }


def _simulate_token_bucket(
    nodes_to_replace: int,
    calls_per_node: int,
    refill_rate_rps: float,
    burst_capacity: float,
    bg_probe_rps: float,
    max_client_attempt_rps: float,
    retry_overhead_multiplier: float,
) -> dict[str, Any]:
    """按秒离散仿真云 API 令牌桶在控制面风暴下的吞吐与重试放大。"""
    useful_calls_needed = nodes_to_replace * calls_per_node
    tokens = burst_capacity
    completed_useful = 0.0
    total_attempts = 0.0
    throttled_429 = 0.0
    seconds = 0
    max_seconds = 36000  # 10h 上限保护

    while completed_useful < useful_calls_needed - 0.5 and seconds < max_seconds:
        seconds += 1
        tokens = min(burst_capacity, tokens + refill_rate_rps)

        # 背景高频巡检/DescribeInstances/状态同步与有效变更请求争抢同一个账号级桶
        bg_demand = bg_probe_rps
        # 当限流出现时，缺少退避与抖动的控制循环会放大重试提交速率
        remaining_useful = useful_calls_needed - completed_useful
        useful_demand = min(
            max(1.0, remaining_useful) * retry_overhead_multiplier,
            max_client_attempt_rps,
        )
        total_demand = bg_demand + useful_demand

        total_attempts += useful_demand
        if total_demand <= tokens:
            tokens -= total_demand
            # 有效请求全部成功（扣除重试冗余份数）
            useful_done = min(remaining_useful, useful_demand / retry_overhead_multiplier)
            completed_useful += useful_done
        else:
            # 令牌耗尽：按需求比例分摊成功名额，其余返回 HTTP 429 / RequestLimitExceeded
            grant_ratio = tokens / total_demand if total_demand > 0 else 0.0
            granted_useful_attempts = useful_demand * grant_ratio
            throttled_429 += useful_demand - granted_useful_attempts
            useful_done = min(remaining_useful, granted_useful_attempts / retry_overhead_multiplier)
            completed_useful += useful_done
            tokens = 0.0

    effective_useful_rps = completed_useful / seconds if seconds > 0 else 0.0
    amplification = total_attempts / useful_calls_needed if useful_calls_needed > 0 else 0.0
    return {
        "useful_calls_needed": useful_calls_needed,
        "duration_seconds": seconds,
        "duration_minutes": round(seconds / 60.0, 2),
        "duration_hours": round(seconds / 3600.0, 2),
        "effective_useful_rps": round(effective_useful_rps, 2),
        "total_useful_attempts": int(round(total_attempts)),
        "throttled_429_calls": int(round(throttled_429)),
        "retry_amplification_factor": round(amplification, 2),
        "completed": completed_useful >= useful_calls_needed - 0.5,
    }


def model_2_cloud_api_rate_limit() -> dict[str, Any]:
    """模型 2：大规模节点替换撞穿云 API 令牌桶限流与重试风暴。"""
    # 示意 US1 (AWS) 单区域参数：12,512 台失联节点（20,000 * 68% * 92%）
    nodes_to_replace = 12512
    calls_per_node = 8  # RunInstances/Describe/AttachENI/Tags/EBS/SG/Route/Health（示意）
    refill_rate_rps = 40.0  # 账号级 mutating+read 共享令牌桶稳态速率（示意）
    burst_capacity = 200.0  # 令牌桶突发容量（示意）

    # 场景 A：理想无争抢串行排队（理论下界）
    ideal_seconds = (nodes_to_replace * calls_per_node) / refill_rate_rps

    # 场景 B：未限流/无抖动 ASG + Cluster Autoscaler + Cloud Controller 同步重试风暴
    # 大量 Describe/Health 轮询占走 220 req/s 尝试，400 个并发调谐器重试提交 180 req/s，重试冗余 1.8x
    storm = _simulate_token_bucket(
        nodes_to_replace=nodes_to_replace,
        calls_per_node=calls_per_node,
        refill_rate_rps=refill_rate_rps,
        burst_capacity=burst_capacity,
        bg_probe_rps=220.0,
        max_client_attempt_rps=180.0,
        retry_overhead_multiplier=1.8,
    )

    # 场景 C：客户端主动限速 + 指数退避加全抖动 + 读缓存隔离（背景读降至 8 req/s，客户端控速 30 req/s）
    paced = _simulate_token_bucket(
        nodes_to_replace=nodes_to_replace,
        calls_per_node=calls_per_node,
        refill_rate_rps=refill_rate_rps,
        burst_capacity=burst_capacity,
        bg_probe_rps=8.0,
        max_client_attempt_rps=30.0,
        retry_overhead_multiplier=1.05,
    )

    # 场景 D：不重建实例，仅原地触发轻量重启/路由修复（每节点 1 次 API 调用，背景读 8 req/s）
    in_place_reboot = _simulate_token_bucket(
        nodes_to_replace=nodes_to_replace,
        calls_per_node=1,
        refill_rate_rps=refill_rate_rps,
        burst_capacity=burst_capacity,
        bg_probe_rps=8.0,
        max_client_attempt_rps=30.0,
        retry_overhead_multiplier=1.02,
    )

    return {
        "note": "API 令牌桶速率（40 req/s）、单节点调用数（8 次）与并发调谐需求为示意参数，用于定量刻画限流退化与重试放大效应",
        "nodes_to_replace_illustrative": nodes_to_replace,
        "calls_per_node_replace": calls_per_node,
        "api_refill_rate_rps": refill_rate_rps,
        "api_burst_capacity": burst_capacity,
        "ideal_no_contention": {
            "duration_seconds": round(ideal_seconds, 1),
            "duration_minutes": round(ideal_seconds / 60.0, 2),
            "duration_hours": round(ideal_seconds / 3600.0, 2),
        },
        "retry_storm_unpaced": storm,
        "backoff_jitter_and_read_cache": paced,
        "in_place_reboot_1_call": in_place_reboot,
        "storm_vs_ideal_slowdown": round(storm["duration_seconds"] / ideal_seconds, 2),
        "storm_vs_paced_slowdown": round(storm["duration_seconds"] / paced["duration_seconds"], 2),
    }


def model_3_tiered_cold_start_and_backfill() -> dict[str, Any]:
    """模型 3：父子 K8s 三层串行冷启动耗时 + 实时遥测优先 vs 历史积压争抢对比。"""
    # Part A：EU1（GCP）父子集群三层严格串行冷启动（示意规模：9,384 台失联节点 ≈ 15,000 * 68% * 92%）
    # 贴合官方 EU1 观察里程碑：08:30 确认重启有效 -> 08:45 父控制面恢复(15m) -> 09:30 子控制面恢复(+45m)
    # -> 10:20 60% 应用节点重启(+50m) -> 12:05 100% 算力恢复(+105m，总计 215m = 3h35m)
    tier1_parent_cp_nodes = 15
    tier1_concurrency = 5
    tier1_min_per_batch = 5.0  # 重启 + etcd quorum 恢复
    t1_min = math.ceil(tier1_parent_cp_nodes / tier1_concurrency) * tier1_min_per_batch  # 15 min

    tier2_parent_workers_for_child_cp = 300
    tier2_concurrency = 40
    tier2_min_per_batch = 6.0  # 宿主机重启 + Cilium 初始化 + 子集群控制面 Pod 拉起
    t2_min = math.ceil(tier2_parent_workers_for_child_cp / tier2_concurrency) * tier2_min_per_batch  # 48 min

    tier3_child_app_nodes = 9069  # 9,384 - 15 - 300
    tier3_reboot_rate_per_min = 60.0  # 受云 API 配额与分批脚本并发上限约束（示意）
    tier3_boot_ready_min = 5.0
    t3_60pct_min = (tier3_child_app_nodes * 0.60) / tier3_reboot_rate_per_min + tier3_boot_ready_min
    t3_100pct_min = tier3_child_app_nodes / tier3_reboot_rate_per_min + tier3_boot_ready_min

    serial_to_child_cp_ready = t1_min + t2_min  # 63 min（官方 08:30 -> 09:30 为 60 min）
    serial_to_60pct_app = serial_to_child_cp_ready + t3_60pct_min
    serial_to_100pct_app = serial_to_child_cp_ready + t3_100pct_min  # 219.15 min（官方 08:30 -> 12:05 为 215 min）

    # 对照：独立扁平集群（控制面不寄宿在父工作节点上，所有集群控制面并行拉起）
    flat_cp_ready = max(t1_min, 20.0)  # 独立控制面并行重启约 20 min
    flat_to_100pct_app = flat_cp_ready + t3_100pct_min
    saved_critical_path_min = round(serial_to_child_cp_ready - flat_cp_ready, 2)

    # Part B：恢复期实时遥测优先 vs 历史积压无优先级争抢
    # 归一化单位：以常态实时遥测流量 λ_live = 1.00 为基准
    lambda_live = 1.00
    ingest_peak_capacity = 1.35  # 恢复后摄取集群满载可用容量为常态的 1.35 倍（示意 35% 冗余）
    outage_hours_effective = 12.0  # 示意单区有效断流积压时长 12h
    client_retention_factor = 0.65  # 客户端本地缓冲留存率 65%（示意）
    backlog_nominal_hours = outage_hours_effective * lambda_live * client_retention_factor  # 7.80 名义小时流量

    # 策略 1：严格实时优先（实时遥测独享 1.00，历史回补严格限流在剩余 0.35 冗余带宽内）
    headroom = ingest_peak_capacity - lambda_live  # 0.35
    prio_backfill_drain_hours = backlog_nominal_hours / headroom  # 22.29 h（官方全服务恢复后回补尾长 21h27m）
    prio_live_lag_growth_per_hour = 0.0

    # 策略 2：无优先级混跑（FIFO / 50-50 均分容量：历史回补与实时流各抢走 0.675）
    fifo_live_share = ingest_peak_capacity * 0.50  # 0.675 < 1.00
    fifo_live_deficit_per_hour = lambda_live - fifo_live_share  # 0.325 h/h（实时告警延迟持续扩大！）
    # 只要历史积压还在以 0.675 速率消化，消化完 7.80h 旧积压需要 7.80/0.675 = 11.56h，期间又新增 11.56 * 0.325 = 3.76h 实时延迟积压
    fifo_old_backlog_hours = backlog_nominal_hours / fifo_live_share
    fifo_accumulated_live_lag_hours = fifo_old_backlog_hours * fifo_live_deficit_per_hour
    # 接着再以 0.35 净余量追平新增的实时积压
    fifo_live_catchup_extra_hours = fifo_accumulated_live_lag_hours / headroom
    fifo_total_blind_hours = fifo_old_backlog_hours + fifo_live_catchup_extra_hours  # 22.29h 全程实时滞后

    # 策略 3：过载亚稳态退化（无背压全量放开回补导致 GC/磁盘压实恶化，有效容量跌至 0.90 < λ_live）
    degraded_capacity = 0.90
    metastable_net_drain = degraded_capacity - lambda_live  # -0.10（负值：永远追不平！）

    return {
        "note": "三层节点数、重启速率与摄取冗余度（35%）为示意参数，时间轮廓对标官方 EU1（3h35m 算力恢复）与全网回补尾长（21h27m）",
        "part_a_serial_cold_start": {
            "total_affected_nodes_eu1_illustrative": tier1_parent_cp_nodes
            + tier2_parent_workers_for_child_cp
            + tier3_child_app_nodes,
            "tier1_parent_cp_min": t1_min,
            "tier2_child_cp_on_parent_workers_min": t2_min,
            "tier3_app_60pct_min": round(t3_60pct_min, 2),
            "tier3_app_100pct_min": round(t3_100pct_min, 2),
            "serial_to_child_cp_ready_min": round(serial_to_child_cp_ready, 2),
            "serial_to_60pct_app_min": round(serial_to_60pct_app, 2),
            "serial_to_100pct_app_min": round(serial_to_100pct_app, 2),
            "serial_to_100pct_app_hours": round(serial_to_100pct_app / 60.0, 2),
            "flat_independent_cp_ready_min": flat_cp_ready,
            "flat_to_100pct_app_min": round(flat_to_100pct_app, 2),
            "critical_path_saved_min": saved_critical_path_min,
        },
        "part_b_live_vs_backfill": {
            "lambda_live_nominal": lambda_live,
            "ingest_peak_capacity": ingest_peak_capacity,
            "headroom": round(headroom, 2),
            "backlog_nominal_hours": round(backlog_nominal_hours, 2),
            "live_priority_policy": {
                "live_allocated": lambda_live,
                "backfill_allocated": round(headroom, 2),
                "live_visibility_delay_min": 5.0,
                "live_lag_growth_per_hour": prio_live_lag_growth_per_hour,
                "backfill_drain_hours": round(prio_backfill_drain_hours, 2),
            },
            "unprioritized_fifo_policy": {
                "live_allocated": round(fifo_live_share, 3),
                "backfill_allocated": round(fifo_live_share, 3),
                "live_deficit_per_hour": round(fifo_live_deficit_per_hour, 3),
                "old_backlog_clear_hours": round(fifo_old_backlog_hours, 2),
                "peak_live_lag_hours": round(fifo_accumulated_live_lag_hours, 2),
                "total_hours_live_alerting_stale": round(fifo_total_blind_hours, 2),
            },
            "metastable_overload_collapse": {
                "degraded_effective_capacity": degraded_capacity,
                "net_drain_rate": round(metastable_net_drain, 2),
                "converges": False,
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-20 Datadog 2023 监控失明定量复算脚本")
    parser.add_argument("--json", action="store_true", help="输出紧凑 JSON")
    args = parser.parse_args()

    result = {
        "chapter": "PM-20",
        "title": "Datadog 2023 监控失明：systemd 自动更新抹除 Cilium 路由与云 API 耗尽",
        "model_1_common_mode_blast_radius": model_1_common_mode_blast_radius(),
        "model_2_cloud_api_rate_limit": model_2_cloud_api_rate_limit(),
        "model_3_tiered_cold_start_and_backfill": model_3_tiered_cold_start_and_backfill(),
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    m1 = result["model_1_common_mode_blast_radius"]
    m2 = result["model_2_cloud_api_rate_limit"]
    m3 = result["model_3_tiered_cold_start_and_backfill"]

    print("=== PM-20 定量复算结果 ===")
    print("\n[模型 1] 统一 1 小时全球更新窗 vs 24 小时区域错峰不可变蓝绿滚动（示意口径）")
    print(f"  示意全网规模: {m1['total_nodes_illustrative']} 节点（5 区域 / 3 大云），Ubuntu 22.04 占比 {m1['ubuntu_2204_ratio']*100:.0f}%（{m1['ubuntu_2204_nodes']} 节点）")
    s1 = m1["sync_1h_window"]
    b1 = m1["staggered_24h_immutable_blue_green"]
    print(f"  统一 06:00–07:00 UTC 窗口: 失联 {s1['offline_nodes']} 节点（全网 {s1['global_offline_pct']}%），命中 5 区域 / 3 大云")
    for pt in s1["timeline_curve"]:
        print(f"    + {pt['minute_after_0600_utc']:2d} min: {pt['offline_nodes']:5d} 节点失联（全网 {pt['global_offline_pct']:5.2f}%）")
    print(f"  24h 区域错峰蓝绿（金丝雀 1%）: 峰值半径 {b1['canary_nodes']} 节点（全网 {b1['canary_global_pct']}%），缩小 {b1['blast_radius_reduction_vs_canary']}x")
    print(f"  24h 区域错峰蓝绿（首波 10%） : 峰值半径 {b1['wave1_nodes']} 节点（全网 {b1['wave1_global_pct']}%），缩小 {b1['blast_radius_reduction_vs_wave1']}x")

    print("\n[模型 2] 大规模节点同步替换撞穿云 API 令牌桶限流（US1 示意口径）")
    print(f"  需替换节点: {m2['nodes_to_replace_illustrative']} 台 × {m2['calls_per_node_replace']} 次调用 = {m2['retry_storm_unpaced']['useful_calls_needed']} 次有效调用，稳态桶速 {m2['api_refill_rate_rps']} req/s")
    print(f"  理想无争抢下界: {m2['ideal_no_contention']['duration_minutes']} min ({m2['ideal_no_contention']['duration_hours']} h)")
    st = m2["retry_storm_unpaced"]
    pc = m2["backoff_jitter_and_read_cache"]
    ip = m2["in_place_reboot_1_call"]
    print(f"  无退避重试风暴: {st['duration_minutes']} min ({st['duration_hours']} h)，有效吞吐 {st['effective_useful_rps']} req/s，429 拒绝 {st['throttled_429_calls']} 次，重试放大 {st['retry_amplification_factor']}x（比理想慢 {m2['storm_vs_ideal_slowdown']}x）")
    print(f"  退避抖动+读隔离: {pc['duration_minutes']} min ({pc['duration_hours']} h)，有效吞吐 {pc['effective_useful_rps']} req/s，429 拒绝 {pc['throttled_429_calls']} 次，重试放大 {pc['retry_amplification_factor']}x")
    print(f"  原地重启(1次/台): {ip['duration_minutes']} min ({ip['duration_hours']} h)，有效吞吐 {ip['effective_useful_rps']} req/s")

    print("\n[模型 3] 父子 K8s 三层串行冷启动 + 实时遥测优先 vs 历史积压争抢（示意口径）")
    pa = m3["part_a_serial_cold_start"]
    pb = m3["part_b_live_vs_backfill"]
    print(f"  EU1 示意失联 {pa['total_affected_nodes_eu1_illustrative']} 台：Tier1 父控制面 {pa['tier1_parent_cp_min']}m -> Tier2 子控制面宿主机 {pa['tier2_child_cp_on_parent_workers_min']}m（累计 {pa['serial_to_child_cp_ready_min']}m）-> Tier3 60% 应用 {pa['serial_to_60pct_app_min']}m -> 100% 算力 {pa['serial_to_100pct_app_min']}m ({pa['serial_to_100pct_app_hours']}h)")
    print(f"  扁平独立控制面对照: 控制面就绪 {pa['flat_independent_cp_ready_min']}m，总计 {pa['flat_to_100pct_app_min']}m，关键路径缩短 {pa['critical_path_saved_min']}m")
    lp = pb["live_priority_policy"]
    fp = pb["unprioritized_fifo_policy"]
    mc = pb["metastable_overload_collapse"]
    print(f"  历史积压 {pb['backlog_nominal_hours']} 名义小时，摄取峰值容量 {pb['ingest_peak_capacity']}x（净余量 {pb['headroom']}x）")
    print(f"  实时优先策略: 实时可见性 <={lp['live_visibility_delay_min']}m 恢复，实时延迟增长 {lp['live_lag_growth_per_hour']} h/h，回补平滑消化 {lp['backfill_drain_hours']}h")
    print(f"  无优先级混跑: 实时分额仅 {fp['live_allocated']}x，实时延迟以 {fp['live_deficit_per_hour']} h/h 恶化，峰值延迟 {fp['peak_live_lag_hours']}h，持续失明/滞后 {fp['total_hours_live_alerting_stale']}h")
    print(f"  无背压过载退化: 有效容量跌至 {mc['degraded_effective_capacity']}x，净消化速率 {mc['net_drain_rate']}x（不可收敛）")


if __name__ == "__main__":
    main()
