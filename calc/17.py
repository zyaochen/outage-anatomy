#!/usr/bin/env python3
"""Quantitative verification models for PM-17 (Google Cloud 2023 Paris europe-west9 outage).

Pure Python 3 standard library. Supports human-readable output and `--json`.
Models:
1. 3-replica quorum placement: (1,1,1) across 3 buildings vs (2,1,0) co-located in 1 building.
2. Global all-region fanout availability amplification (R=40 regions) & worker-pool saturation.
3. Official UTC timeline decomposition (2023-04-25/26/27) & Persistent Disk integrity verification model.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from typing import Any


MINUTES_PER_YEAR = 365.0 * 24.0 * 60.0  # 525,600 min


def nines(unavailability: float) -> float:
    """Return equivalent number of nines, -log10(unavailability)."""
    if unavailability <= 0.0:
        return math.inf
    return -math.log10(unavailability)


def quorum_loss_111(p_b: float, p_r: float = 0.0) -> float:
    """Loss-of-quorum probability for 3 replicas in 3 independent buildings (1,1,1).

    Each replica fails independently with probability q = 1 - (1 - p_b) * (1 - p_r).
    """
    q = 1.0 - (1.0 - p_b) * (1.0 - p_r)
    return 3.0 * (q**2) * (1.0 - q) + (q**3)


def quorum_loss_210(p_b: float, p_r: float = 0.0) -> float:
    """Loss-of-quorum probability for 3 replicas placed (2,1,0) across buildings.

    Building 1 holds replicas R1 and R2; Building 2 holds R3; Building 3 holds 0.
    - If Building 1 fails (prob p_b): R1 & R2 both lost -> quorum lost with prob 1.
    - If Building 1 is up (prob 1 - p_b):
        R1 and R2 each fail independently with prob p_r.
        R3 fails if Building 2 fails or R3 fails independently: q3 = 1 - (1 - p_b) * (1 - p_r).
        Quorum lost iff (>=2 of {R1, R2, R3} fail):
          P(R1&R2 fail) + P(exactly 1 of R1,R2 fails) * q3
          = p_r^2 + 2 * p_r * (1 - p_r) * q3.
    """
    q3 = 1.0 - (1.0 - p_b) * (1.0 - p_r)
    cond_b1_up = (p_r**2) + 2.0 * p_r * (1.0 - p_r) * q3
    return p_b + (1.0 - p_b) * cond_b1_up


def model_1_quorum_placement() -> dict[str, Any]:
    """Model 1: Building-level quorum placement (1,1,1) vs (2,1,0)."""
    # Baseline illustrative p_b values plus 10-year return period of the 823-min outage
    p_b_sweep = [
        ("tier4_strict_1e-5", 1e-5, "Illustrative ultra-high-tier single-building unavailability"),
        ("baseline_1e-4", 1e-4, "Illustrative 99.99% single-building availability (52.56 min/yr)"),
        ("paris_10yr_1.566e-4", 823.0 / (10.0 * MINUTES_PER_YEAR), "Illustrative: 823-min WBO once per 10 years"),
        ("multi_tenant_5e-4", 5e-4, "Illustrative shared-facility single-building unavailability"),
        ("severe_1e-3", 1e-3, "Illustrative 99.9% single-building availability (525.6 min/yr)"),
    ]
    pure_building = []
    for label, p_b, desc in p_b_sweep:
        loss_111 = quorum_loss_111(p_b, 0.0)
        loss_210 = quorum_loss_210(p_b, 0.0)
        ratio = loss_210 / loss_111
        pure_building.append(
            {
                "case": label,
                "description": desc,
                "p_b": p_b,
                "loss_111": loss_111,
                "loss_210": loss_210,
                "nines_111": round(nines(loss_111), 2),
                "nines_210": round(nines(loss_210), 2),
                "nines_lost": round(nines(loss_111) - nines(loss_210), 2),
                "downtime_min_per_yr_111": round(loss_111 * MINUTES_PER_YEAR, 6),
                "downtime_min_per_yr_210": round(loss_210 * MINUTES_PER_YEAR, 2),
                "amplification_factor": round(ratio, 2),
            }
        )

    # Combined model with per-replica independent software/node unavailability p_r = 1e-3 (illustrative)
    p_b_base = 1e-4
    p_r_base = 1e-3
    comb_111 = quorum_loss_111(p_b_base, p_r_base)
    comb_210 = quorum_loss_210(p_b_base, p_r_base)

    return {
        "single_building_failure_conditional_loss": {
            "placement_111_random_building": 0.0,
            "placement_210_random_building": round(1.0 / 3.0, 4),
            "placement_210_affected_building_B1": 1.0,
        },
        "pure_building_sweep": pure_building,
        "combined_with_replica_faults": {
            "note": "Illustrative p_b=1e-4, independent replica p_r=1e-3",
            "p_b": p_b_base,
            "p_r": p_r_base,
            "loss_111": comb_111,
            "loss_210": comb_210,
            "nines_111": round(nines(comb_111), 2),
            "nines_210": round(nines(comb_210), 2),
            "amplification_factor": round(comb_210 / comb_111, 2),
            "building_share_of_210_risk_pct": round(100.0 * p_b_base / comb_210, 2),
        },
    }


def model_2_global_fanout() -> dict[str, Any]:
    """Model 2: Global R=40 region fanout amplification vs partial degradation."""
    r_base = 40
    steady_state_sweep = []
    for p_reg in [1e-5, 1e-4, 5e-4, 1e-3]:
        u_all_or_nothing = 1.0 - (1.0 - p_reg) ** r_base
        a_all_or_nothing = 1.0 - u_all_or_nothing
        steady_state_sweep.append(
            {
                "regions": r_base,
                "p_region": p_reg,
                "single_region_nines": round(nines(p_reg), 2),
                "fanout_unavailability": u_all_or_nothing,
                "fanout_availability_pct": round(100.0 * a_all_or_nothing, 4),
                "fanout_nines": round(nines(u_all_or_nothing), 2),
                "fanout_downtime_min_per_yr": round(u_all_or_nothing * MINUTES_PER_YEAR, 2),
                "unavailability_multiplier": round(u_all_or_nothing / p_reg, 2),
            }
        )

    region_count_sweep = []
    p_ref = 1e-4
    for r_cnt in [10, 20, 37, 40, 50]:
        u_val = 1.0 - (1.0 - p_ref) ** r_cnt
        region_count_sweep.append(
            {
                "regions": r_cnt,
                "p_region": p_ref,
                "fanout_unavailability": u_val,
                "fanout_downtime_hr_per_yr": round(u_val * MINUTES_PER_YEAR / 60.0, 2),
                "multiplier": round(u_val / p_ref, 2),
            }
        )

    # Active outage scenario: 1 of 40 regions completely down (p_paris = 1.0, others healthy)
    outage_comparison = {
        "regions_total": r_base,
        "regions_down": 1,
        "all_or_nothing_success_rate_pct": 0.0,
        "partial_degradation_data_completeness_pct": round(100.0 * (r_base - 1) / r_base, 2),
        "blast_radius_amplification_all_or_nothing": r_base,
        "blast_radius_with_partial_degradation": 1,
    }

    # Illustrative worker-pool saturation via Little's Law
    pool_capacity = 2000
    qps = 2000.0
    normal_latency_s = 0.2
    timeout_s = 30.0
    normal_inflight = qps * normal_latency_s
    blackhole_inflight_needed = qps * timeout_s
    time_to_exhaust_s = pool_capacity / qps

    return {
        "steady_state_R40_sweep": steady_state_sweep,
        "region_count_sweep_p1e-4": region_count_sweep,
        "single_region_hard_outage": outage_comparison,
        "worker_pool_saturation_illustrative": {
            "note": "Illustrative Little's Law sizing for global fanout API gateway",
            "pool_capacity_workers": pool_capacity,
            "qps": qps,
            "normal_p99_latency_s": normal_latency_s,
            "normal_inflight": normal_inflight,
            "normal_utilization_pct": round(100.0 * normal_inflight / pool_capacity, 2),
            "unbounded_timeout_s": timeout_s,
            "required_inflight_during_blackhole": blackhole_inflight_needed,
            "overload_ratio": round(blackhole_inflight_needed / pool_capacity, 2),
            "time_to_exhaust_pool_s": round(time_to_exhaust_s, 2),
            "with_per_region_timeout_1s_inflight": qps * 1.0,
            "with_circuit_breaker_open_inflight": normal_inflight,
        },
    }


def _utc(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def _diff_min(start: str, end: str) -> int:
    return int((_utc(end) - _utc(start)).total_seconds() // 60)


def model_3_recovery_and_pd_scan() -> dict[str, Any]:
    """Model 3: Official UTC timeline decomposition & PD integrity scan time model."""
    milestones = {
        "leak_start": "2023-04-25 23:46",
        "leak_alert": "2023-04-26 00:31",
        "shutdown_decided": "2023-04-26 01:37",
        "battery_fire": "2023-04-26 02:14",
        "shutdown_complete": "2023-04-26 02:42",
        "firefighters_arrive": "2023-04-26 03:00",
        "water_exhausted": "2023-04-26 05:45",
        "power_cut_ordered": "2023-04-26 05:51",
        "power_cut_started": "2023-04-26 06:04",
        "global_fanout_impact": "2023-04-26 06:15",
        "global_mitigated_region_removed": "2023-04-26 10:38",
        "fire_controlled": "2023-04-26 11:11",
        "reignition_risk_cleared": "2023-04-26 18:00",
        "spanner_quorum_restored": "2023-04-26 19:47",
        "iam_restored": "2023-04-26 21:42",
        "pubsub_mitigated": "2023-04-26 23:07",
        "bigquery_resolved": "2023-04-27 00:05",
        "undamaged_pd_vm_online": "2023-04-27 02:00",
    }

    spanner_outage_min = _diff_min(milestones["power_cut_started"], milestones["spanner_quorum_restored"])
    fire_lockout_min = _diff_min(milestones["power_cut_started"], milestones["reignition_risk_cleared"])
    spanner_post_clearance_min = _diff_min(
        milestones["reignition_risk_cleared"], milestones["spanner_quorum_restored"]
    )
    global_outage_min = _diff_min(
        milestones["global_fanout_impact"], milestones["global_mitigated_region_removed"]
    )
    pd_verify_window_min = _diff_min(
        milestones["spanner_quorum_restored"], milestones["undamaged_pd_vm_online"]
    )

    intervals = {
        "leak_to_alert_min": _diff_min(milestones["leak_start"], milestones["leak_alert"]),
        "leak_to_shutdown_decision_min": _diff_min(milestones["leak_start"], milestones["shutdown_decided"]),
        "shutdown_execution_min": _diff_min(milestones["shutdown_decided"], milestones["shutdown_complete"]),
        "leak_to_battery_fire_min": _diff_min(milestones["leak_start"], milestones["battery_fire"]),
        "fire_to_firefighters_min": _diff_min(milestones["battery_fire"], milestones["firefighters_arrive"]),
        "firefighters_to_water_exhausted_min": _diff_min(
            milestones["firefighters_arrive"], milestones["water_exhausted"]
        ),
        "water_exhausted_to_power_cut_start_min": _diff_min(
            milestones["water_exhausted"], milestones["power_cut_started"]
        ),
        "power_cut_to_global_fanout_min": _diff_min(
            milestones["power_cut_started"], milestones["global_fanout_impact"]
        ),
        "global_fanout_outage_min": global_outage_min,
        "global_fanout_outage_hm": f"{global_outage_min // 60}h {global_outage_min % 60}m",
        "fire_to_controlled_min": _diff_min(milestones["battery_fire"], milestones["fire_controlled"]),
        "fire_to_reignition_cleared_min": _diff_min(
            milestones["battery_fire"], milestones["reignition_risk_cleared"]
        ),
        "spanner_quorum_outage_min": spanner_outage_min,
        "spanner_quorum_outage_hm": f"{spanner_outage_min // 60}h {spanner_outage_min % 60}m",
        "physical_fire_lockout_min": fire_lockout_min,
        "physical_fire_lockout_share_pct": round(100.0 * fire_lockout_min / spanner_outage_min, 2),
        "spanner_post_clearance_rebuild_min": spanner_post_clearance_min,
        "spanner_post_clearance_share_pct": round(
            100.0 * spanner_post_clearance_min / spanner_outage_min, 2
        ),
        "spanner_to_iam_min": _diff_min(milestones["spanner_quorum_restored"], milestones["iam_restored"]),
        "spanner_to_pubsub_min": _diff_min(
            milestones["spanner_quorum_restored"], milestones["pubsub_mitigated"]
        ),
        "spanner_to_bigquery_min": _diff_min(
            milestones["spanner_quorum_restored"], milestones["bigquery_resolved"]
        ),
        "spanner_to_undamaged_pd_online_min": pd_verify_window_min,
        "spanner_to_undamaged_pd_online_hm": f"{pd_verify_window_min // 60}h {pd_verify_window_min % 60}m",
        "total_leak_to_undamaged_pd_online_min": _diff_min(
            milestones["leak_start"], milestones["undamaged_pd_vm_online"]
        ),
    }

    # Persistent Disk integrity scan illustrative parametric model:
    # T_verify = T_meta + (k * D_PB * 1000 TB/PB) / B_scan_TB_per_s
    t_meta_min = 45.0
    overhead_k = 1.2
    pd_scenarios = []
    for label, d_pb, b_tb_s in [
        ("small_10PB_1.5TBs", 10.0, 1.5),
        ("mid_20PB_1.5TBs", 20.0, 1.5),
        ("mid_20PB_1.2TBs", 20.0, 1.2),
        ("large_50PB_2.5TBs", 50.0, 2.5),
        ("throttled_20PB_0.5TBs", 20.0, 0.5),
    ]:
        scan_s = (overhead_k * d_pb * 1000.0) / b_tb_s
        scan_min = scan_s / 60.0
        total_min = t_meta_min + scan_min
        pd_scenarios.append(
            {
                "scenario": label,
                "data_pb": d_pb,
                "aggregate_scan_tb_per_s": b_tb_s,
                "overhead_factor_k": overhead_k,
                "metadata_warmup_min": t_meta_min,
                "scan_only_min": round(scan_min, 1),
                "total_verify_min": round(total_min, 1),
                "total_verify_hr": round(total_min / 60.0, 2),
            }
        )

    # Single-node brute-force full-disk scrub vs incremental metadata journal check (illustrative)
    node_tb = 100.0
    full_scrub_gb_s = 0.5  # 500 MB/s per storage node
    full_scrub_hr = (node_tb * 1000.0) / full_scrub_gb_s / 3600.0
    dirty_ratio = 0.05  # 5% dirty/uncommitted window blocks needing journal checksum replay
    incremental_hr = full_scrub_hr * dirty_ratio

    return {
        "official_utc_intervals": intervals,
        "pd_integrity_scan_illustrative": {
            "note": "Illustrative model calibrating the 373-min (6h 13m) Spanner-to-PD recovery window",
            "scenarios": pd_scenarios,
            "single_node_100TB_full_scrub_hr": round(full_scrub_hr, 2),
            "single_node_100TB_5pct_incremental_hr": round(incremental_hr, 2),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-17 quantitative verification models")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    result = {
        "incident": "PM-17 Google Cloud 2023 Paris (europe-west9) Water Leak & Fire",
        "model_1_quorum_placement": model_1_quorum_placement(),
        "model_2_global_fanout": model_2_global_fanout(),
        "model_3_recovery_and_pd_scan": model_3_recovery_and_pd_scan(),
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print("=== PM-17 定量复算结果 ===")
    print("\n[Model 1] 3 副本多数派建筑排布 (1,1,1) vs 错放 (2,1,0)")
    for row in result["model_1_quorum_placement"]["pure_building_sweep"]:
        print(
            f"  {row['case']:22s} p_b={row['p_b']:.2e} | "
            f"(1,1,1)={row['loss_111']:.3e} ({row['nines_111']:.2f} nines, {row['downtime_min_per_yr_111']:.4f} m/yr) | "
            f"(2,1,0)={row['loss_210']:.3e} ({row['nines_210']:.2f} nines, {row['downtime_min_per_yr_210']:.2f} m/yr) | "
            f"amplification={row['amplification_factor']:,.2f}x"
        )
    comb = result["model_1_quorum_placement"]["combined_with_replica_faults"]
    print(
        f"  Combined (p_b=1e-4, p_r=1e-3): (1,1,1)={comb['loss_111']:.3e} ({comb['nines_111']} nines) "
        f"vs (2,1,0)={comb['loss_210']:.3e} ({comb['nines_210']} nines), "
        f"amplification={comb['amplification_factor']}x, building share={comb['building_share_of_210_risk_pct']}%"
    )

    print("\n[Model 2] 全球 R=40 区域全扇出放大 1-(1-p)^R vs 部分降级")
    for row in result["model_2_global_fanout"]["steady_state_R40_sweep"]:
        print(
            f"  R={row['regions']} p={row['p_region']:.1e} | "
            f"U_global={row['fanout_unavailability']:.5f} (A={row['fanout_availability_pct']:.4f}%, "
            f"{row['fanout_nines']:.2f} nines, {row['fanout_downtime_min_per_yr']:.1f} m/yr) | "
            f"mult={row['unavailability_multiplier']}x"
        )
    wp = result["model_2_global_fanout"]["worker_pool_saturation_illustrative"]
    print(
        f"  Worker Pool (W={wp['pool_capacity_workers']}, QPS={wp['qps']:.0f}): "
        f"normal={wp['normal_inflight']:.0f} ({wp['normal_utilization_pct']}%), "
        f"30s timeout need={wp['required_inflight_during_blackhole']:.0f} ({wp['overload_ratio']}x), "
        f"exhaust in {wp['time_to_exhaust_pool_s']}s"
    )

    print("\n[Model 3] 官方精确 UTC 恢复拆解与 PD 完整性扫描模型")
    iv = result["model_3_recovery_and_pd_scan"]["official_utc_intervals"]
    print(
        f"  Spanner 失多数派: {iv['spanner_quorum_outage_min']} min ({iv['spanner_quorum_outage_hm']})"
        f" = 火险锁死 {iv['physical_fire_lockout_min']} min ({iv['physical_fire_lockout_share_pct']}%)"
        f" + 解除后重建 {iv['spanner_post_clearance_rebuild_min']} min ({iv['spanner_post_clearance_share_pct']}%)"
    )
    print(
        f"  全球控制台扇出中断: {iv['global_fanout_outage_min']} min ({iv['global_fanout_outage_hm']}); "
        f"Spanner->未淹水PD上线: {iv['spanner_to_undamaged_pd_online_min']} min ({iv['spanner_to_undamaged_pd_online_hm']})"
    )
    for sc in result["model_3_recovery_and_pd_scan"]["pd_integrity_scan_illustrative"]["scenarios"]:
        print(
            f"  PD 扫描 {sc['scenario']:22s}: D={sc['data_pb']} PB, B={sc['aggregate_scan_tb_per_s']} TB/s -> "
            f"scan={sc['scan_only_min']} min, total={sc['total_verify_min']} min ({sc['total_verify_hr']} h)"
        )
    pd_m = result["model_3_recovery_and_pd_scan"]["pd_integrity_scan_illustrative"]
    print(
        f"  单节点 100 TB: 全盘扫描={pd_m['single_node_100TB_full_scrub_hr']} h vs "
        f"5% 脏区增量回放={pd_m['single_node_100TB_5pct_incremental_hr']} h"
    )


if __name__ == "__main__":
    main()
