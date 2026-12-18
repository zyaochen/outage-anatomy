#!/usr/bin/env python3
"""Quantitative verification models for PM-04 (Cloudflare 2022-06-21 Spine BGP Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors:
- Cloudflare official postmortem (2022-06-21):
  * 19 MCP data centers = 4% of Cloudflare's total network locations.
  * Impacted 50% of total global HTTP requests (Kentik NetFlow: 52% traffic drop).
  * Timeline (UTC): 03:56 first non-MCP deploy -> 06:17 busy non-MCP deploy ->
    06:27 MCP spine rollout triggers outage -> 06:32 incident declared ->
    06:51 first router verification -> 06:58 root cause understood & revert work begins ->
    07:42 all 19 DCs reverted (44 min rollback phase due to concurrent manual reverts
    walking over each other) -> 08:00 incident closed.
Parameters not disclosed in primary postmortems are explicitly marked as illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def _solve_zipf_exponent(n_total: int, top_k: int, target_share: float) -> float:
    """Find Zipf exponent s > 0 such that sum_{r=1..top_k} r^-s / sum_{r=1..n_total} r^-s = target_share."""
    lo, hi = 0.01, 4.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        weights = [r ** (-mid) for r in range(1, n_total + 1)]
        share = sum(weights[:top_k]) / sum(weights)
        if share < target_share:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _gini(values: list[float]) -> float:
    n = len(values)
    s = sum(values)
    if n == 0 or s == 0:
        return 0.0
    sorted_v = sorted(values)
    cum = sum((2 * (i + 1) - n - 1) * v for i, v in enumerate(sorted_v))
    return cum / (n * s)


def model_pareto_blast_radius() -> dict[str, Any]:
    """Model 1: 4% sites carrying 50% traffic (Pareto/Zipf concentration & Multimog overload)."""
    # Primary-source anchors
    n_mcp = 19
    mcp_site_fraction = 0.04  # Cloudflare: "only 4% of our total network"
    mcp_traffic_share = 0.50  # Cloudflare: "50% of total requests"
    kentik_netflow_drop = 0.52  # Kentik aggregate NetFlow observation

    # Implied equivalent total logical sites under 19 / 0.04 = 475
    n_total = round(n_mcp / mcp_site_fraction)  # 475
    n_legacy = n_total - n_mcp  # 456

    avg_mcp_share = mcp_traffic_share / n_mcp
    avg_legacy_share = (1.0 - mcp_traffic_share) / n_legacy
    # Exact density multiplier depends only on (1 - p_site) / p_site = 0.96 / 0.04 = 24.0x
    density_multiplier_x = avg_mcp_share / avg_legacy_share

    # Illustrative Zipf rank distribution calibrated to top 19 of 475 carrying 50.0%
    zipf_s = _solve_zipf_exponent(n_total, n_mcp, mcp_traffic_share)
    raw_w = [r ** (-zipf_s) for r in range(1, n_total + 1)]
    total_w = sum(raw_w)
    shares = [w / total_w for w in raw_w]
    gini_coeff = _gini(shares)

    top1_share_pct = shares[0] * 100.0
    rank19_share_pct = shares[n_mcp - 1] * 100.0
    top5_share_pct = sum(shares[:5]) * 100.0
    top19_share_pct = sum(shares[:n_mcp]) * 100.0
    median_legacy_share_pct = shares[n_mcp + n_legacy // 2] * 100.0
    top1_vs_median_legacy_x = shares[0] / shares[n_mcp + n_legacy // 2]

    # Illustrative Multimog failure inside a single heterogeneous MCP
    # 4 compute clusters with unequal capacities summing to 1.0: [40%, 30%, 15%, 15%]
    cluster_caps = [0.40, 0.30, 0.15, 0.15]
    n_clusters = len(cluster_caps)
    mcp_loads = [0.65, 0.80]  # Illustrative normal (65%) and peak (80%) MCP utilization
    multimog_scenarios = []
    for load in mcp_loads:
        # With Multimog active: dynamic L4 balancing equalizes utilization across all clusters
        balanced_util_pct = load * 100.0
        # Without Multimog (site-local withdrawn): equal-share routing sends load/4 to each cluster
        per_cluster_demand = load / n_clusters
        unbalanced_utils = [round((per_cluster_demand / cap) * 100.0, 2) for cap in cluster_caps]
        overloaded_count = sum(1 for u in unbalanced_utils if u > 100.0)
        multimog_scenarios.append(
            {
                "mcp_avg_load_pct": round(load * 100.0, 1),
                "with_multimog_util_pct": round(balanced_util_pct, 1),
                "without_multimog_cluster_utils_pct": unbalanced_utils,
                "smallest_cluster_util_pct": max(unbalanced_utils),
                "largest_cluster_util_pct": min(unbalanced_utils),
                "overloaded_clusters": overloaded_count,
            }
        )

    return {
        "model": "pareto_blast_radius",
        "primary_source_anchors": {
            "n_mcp_sites": n_mcp,
            "mcp_site_fraction_pct": round(mcp_site_fraction * 100.0, 1),
            "mcp_http_traffic_share_pct": round(mcp_traffic_share * 100.0, 1),
            "kentik_netflow_drop_pct": round(kentik_netflow_drop * 100.0, 1),
        },
        "illustrative_inputs": {
            "implied_total_sites": n_total,
            "cluster_capacity_shares": cluster_caps,
            "mcp_load_scenarios": mcp_loads,
        },
        "results": {
            "n_legacy_sites": n_legacy,
            "avg_mcp_traffic_share_pct": round(avg_mcp_share * 100.0, 3),
            "avg_legacy_traffic_share_pct": round(avg_legacy_share * 100.0, 3),
            "mcp_vs_legacy_density_multiplier_x": round(density_multiplier_x, 2),
            "calibrated_zipf_exponent_s": round(zipf_s, 4),
            "gini_coefficient": round(gini_coeff, 4),
            "top1_mcp_share_pct": round(top1_share_pct, 2),
            "top5_mcp_share_pct": round(top5_share_pct, 2),
            "rank19_smallest_mcp_share_pct": round(rank19_share_pct, 2),
            "top19_mcp_share_pct": round(top19_share_pct, 2),
            "median_legacy_share_pct": round(median_legacy_share_pct, 4),
            "top1_vs_median_legacy_x": round(top1_vs_median_legacy_x, 1),
            "multimog_overload_scenarios": multimog_scenarios,
        },
    }


def model_wave_rollout_exposure() -> dict[str, Any]:
    """Model 2: Site-count waves (MCP last) vs random site-count waves vs arch-stratified traffic waves."""
    n_mcp = 19
    n_total = 475
    n_legacy = n_total - n_mcp  # 456
    mcp_share = 0.50

    zipf_s = _solve_zipf_exponent(n_total, n_mcp, mcp_share)
    raw_w = [r ** (-zipf_s) for r in range(1, n_total + 1)]
    total_w = sum(raw_w)
    shares = [w / total_w for w in raw_w]
    mcp_shares = shares[:n_mcp]  # rank 1 (largest) .. rank 19 (smallest)

    # Actual outage duration anchors (06:27 -> 06:58 -> 07:42 UTC)
    full_outage_min = 31.0  # 06:27 to 06:58 UTC
    rollback_tail_min = 44.0  # 06:58 to 07:42 UTC
    # Illustrative effective global traffic-minutes lost (1.0 = 100% global HTTP down for 1 min):
    # Full 50% for 31 min + ~50% average remaining impact during bumpy 44 min rollback (conservative linear avg)
    actual_lost_traffic_min = mcp_share * full_outage_min + mcp_share * rollback_tail_min * 0.5

    # Strategy A: Actual June 21 stagger (MCP deferred to final wave)
    strat_a_first_hit_pct = sum(mcp_shares) * 100.0  # 50.0%
    strat_a_sites_hit = n_mcp

    # Strategy B: Unstratified site-count waves [1%, 5%, 20%, 100%] = [5, 24, 95, 475] sites
    # Hypergeometric probability that Wave 1 (5 random sites) contains ZERO MCP sites
    def comb_ratio_zero_mcp(k: int) -> float:
        return math.comb(n_legacy, k) / math.comb(n_total, k)

    p_zero_mcp_w1 = comb_ratio_zero_mcp(5)
    p_zero_mcp_w2_cum = comb_ratio_zero_mcp(24)
    # Expected MCP sites in a 20% wave (95 sites) if prior waves missed or if defect triggers in wave 3
    exp_mcp_in_20pct = n_mcp * 0.20  # 3.8 sites
    exp_traffic_20pct_pct = (exp_mcp_in_20pct / n_mcp) * mcp_share * 100.0  # 10.0%

    # Strategy C: Architecture-stratified + traffic-weighted waves
    # Wave 1 (Canary): smallest MCP (rank 19) + 1 legacy site
    # Wave 2: next 2 smallest MCPs (ranks 17-18)
    # Wave 3: next 6 MCPs (ranks 11-16)
    # Wave 4: remaining 10 MCPs (ranks 1-10, split into 2 sub-waves of 5 each)
    c_w1_traffic_pct = mcp_shares[18] * 100.0  # rank 19 (smallest MCP)
    c_w2_traffic_pct = sum(mcp_shares[16:18]) * 100.0
    c_w3_traffic_pct = sum(mcp_shares[10:16]) * 100.0
    c_w4a_traffic_pct = sum(mcp_shares[5:10]) * 100.0
    c_w4b_traffic_pct = sum(mcp_shares[0:5]) * 100.0

    # Uniform-MCP fallback comparison (if all 19 MCPs were equal weight)
    uniform_single_mcp_pct = (mcp_share / n_mcp) * 100.0

    # Blast-radius reduction ratios
    reduction_vs_smallest_x = strat_a_first_hit_pct / c_w1_traffic_pct
    reduction_vs_avg_mcp_x = strat_a_first_hit_pct / uniform_single_mcp_pct

    # Combined with automated `commit confirmed 5` min rollback on Wave 1 smallest MCP
    auto_rollback_min = 5.0
    strat_c_lost_traffic_min = (c_w1_traffic_pct / 100.0) * auto_rollback_min
    lost_traffic_min_reduction_x = actual_lost_traffic_min / strat_c_lost_traffic_min

    # Even if manual rollback took 10 min on 1 MCP without commit-confirmed
    strat_c_manual_10m_lost = (c_w1_traffic_pct / 100.0) * 10.0

    return {
        "model": "wave_rollout_exposure",
        "primary_source_anchors": {
            "n_mcp": n_mcp,
            "full_outage_min": full_outage_min,
            "rollback_tail_min": rollback_tail_min,
            "total_outage_min": full_outage_min + rollback_tail_min,
        },
        "illustrative_inputs": {
            "unstratified_w1_sites": 5,
            "unstratified_w2_cum_sites": 24,
            "commit_confirmed_timer_min": auto_rollback_min,
        },
        "results": {
            "strategy_a_actual_first_hit_traffic_pct": round(strat_a_first_hit_pct, 2),
            "strategy_a_sites_hit": strat_a_sites_hit,
            "strategy_a_est_lost_global_traffic_min": round(actual_lost_traffic_min, 2),
            "strategy_b_p_zero_mcp_in_1pct_wave": round(p_zero_mcp_w1 * 100.0, 2),
            "strategy_b_p_zero_mcp_in_5pct_cum_wave": round(p_zero_mcp_w2_cum * 100.0, 2),
            "strategy_b_expected_mcp_in_20pct_wave": round(exp_mcp_in_20pct, 2),
            "strategy_b_expected_traffic_in_20pct_wave_pct": round(exp_traffic_20pct_pct, 2),
            "strategy_c_waves_traffic_pct": {
                "wave_1_smallest_1_mcp": round(c_w1_traffic_pct, 2),
                "wave_2_next_2_mcps": round(c_w2_traffic_pct, 2),
                "wave_3_next_6_mcps": round(c_w3_traffic_pct, 2),
                "wave_4a_5_mcps": round(c_w4a_traffic_pct, 2),
                "wave_4b_top_5_mcps": round(c_w4b_traffic_pct, 2),
            },
            "strategy_c_uniform_1_mcp_pct": round(uniform_single_mcp_pct, 2),
            "first_hit_blast_reduction_smallest_mcp_x": round(reduction_vs_smallest_x, 2),
            "first_hit_blast_reduction_avg_mcp_x": round(reduction_vs_avg_mcp_x, 2),
            "strategy_c_auto_5m_lost_global_traffic_min": round(strat_c_lost_traffic_min, 4),
            "strategy_c_manual_10m_lost_global_traffic_min": round(strat_c_manual_10m_lost, 4),
            "lost_traffic_min_reduction_with_auto_rollback_x": round(lost_traffic_min_reduction_x, 1),
        },
    }


def model_concurrent_rollback_mttr() -> dict[str, Any]:
    """Model 3: Uncoordinated parallel manual reverts vs locked sharded reverts vs commit-confirmed."""
    # Primary-source anchors (UTC 06:27 -> 06:58 -> 07:42)
    n_sites = 19
    t_detect_and_rca_min = 31.0  # 06:27 -> 06:58 UTC
    t_actual_rollback_min = 44.0  # 06:58 -> 07:42 UTC
    t_actual_total_min = 75.0  # 1 h 15 min

    # Illustrative recovery execution parameters
    k_engineers = 4  # Illustrative number of network engineers working in parallel
    t_clean_revert_per_site_min = 2.0  # Illustrative OOB login + rollback + verify per MCP site

    # Mode 1: Automated Junos `commit confirmed` (5 min and 10 min default)
    commit_confirmed_5m = 5.0
    commit_confirmed_10m = 10.0

    # Mode 2: Serial single-engineer rollback (no collisions, no parallelism)
    serial_rollback_min = n_sites * t_clean_revert_per_site_min  # 38.0 min
    serial_total_min = t_detect_and_rca_min + serial_rollback_min  # 69.0 min

    # Mode 3: Coordinated partition-locked parallel rollback (4 engineers, disjoint shards + exclusive lock)
    # 19 sites split across 4 engineers -> max shard = ceil(19/4) = 5 sites
    max_shard_sites = math.ceil(n_sites / k_engineers)  # 5
    coordinated_rollback_min = max_shard_sites * t_clean_revert_per_site_min  # 10.0 min
    coordinated_total_min = t_detect_and_rca_min + coordinated_rollback_min  # 41.0 min

    # Mode 4: Uncoordinated parallel manual rollback ("walking over each other's changes")
    # Exact 1D birth-death absorbing Markov chain on broken-site count b in {0, 1, ..., 19}:
    # - 4 engineers execute ~1 site operation every 0.5 min (2.0 min/site per engineer).
    # - Without exclusive config locks or idempotent target-state commits, a non-idempotent
    #   relative rollback (e.g., Junos `rollback 1`) toggles a site's state:
    #     * Hitting a broken site fixes it (b -> b - 1).
    #     * Hitting an already-fixed site due to stale OOB/dashboard visibility flips it
    #       BACK to broken (b -> b + 1, "reverting the previous reverts").
    # - Parameter w >= 0 is the relative selection weight of an already-fixed site compared to
    #   a currently broken site (w = 0 means perfect lock/coordination or idempotent commit).
    t_step_min = t_clean_revert_per_site_min / k_engineers  # 0.5 min per fleet action

    def exact_birth_death_rollback(w_stale: float) -> dict[str, Any]:
        """Exact expected operations, re-outage flips, and tail dominance via backward recurrence."""
        d = [0.0] * (n_sites + 1)  # d[b] = E[T_b] - E[T_{b-1}]
        u = [0.0] * (n_sites + 1)  # u[b] = E[flips_b] - E[flips_{b-1}]
        d[n_sites] = 1.0
        u[n_sites] = 0.0
        for b in range(n_sites - 1, 0, -1):
            denom = b + w_stale * (n_sites - b)
            p_down = b / denom
            p_up = (w_stale * (n_sites - b)) / denom
            d[b] = (1.0 + p_up * d[b + 1]) / p_down
            u[b] = (p_up + p_up * u[b + 1]) / p_down
        e_ops = sum(d[1:])
        e_flips = sum(u[1:])
        rollback_min = e_ops * t_step_min
        last3_ops_pct = (sum(d[1:4]) / e_ops) * 100.0 if e_ops > 0 else 0.0
        return {
            "stale_confusion_weight_w": w_stale,
            "expected_site_ops": round(e_ops, 2),
            "expected_re_outage_flips": round(e_flips, 2),
            "rollback_min": round(rollback_min, 1),
            "total_mttr_min": round(t_detect_and_rca_min + rollback_min, 1),
            "last_3_sites_time_share_pct": round(last3_ops_pct, 1),
            "vs_coordinated_slowdown_x": round(rollback_min / coordinated_rollback_min, 2),
        }

    uncoord_low = exact_birth_death_rollback(0.10)
    uncoord_cal = exact_birth_death_rollback(0.19)
    uncoord_high = exact_birth_death_rollback(0.22)

    return {
        "model": "concurrent_rollback_mttr",
        "primary_source_anchors": {
            "n_mcp_sites": n_sites,
            "detect_and_rca_min": t_detect_and_rca_min,
            "actual_rollback_min": t_actual_rollback_min,
            "actual_total_mttr_min": t_actual_total_min,
        },
        "illustrative_inputs": {
            "k_parallel_engineers": k_engineers,
            "clean_revert_per_site_min": t_clean_revert_per_site_min,
            "effective_fleet_step_min": t_step_min,
        },
        "results": {
            "commit_confirmed_5m_mttr_min": commit_confirmed_5m,
            "commit_confirmed_5m_reduction_pct": round(
                ((t_actual_total_min - commit_confirmed_5m) / t_actual_total_min) * 100.0, 1
            ),
            "commit_confirmed_10m_mttr_min": commit_confirmed_10m,
            "commit_confirmed_10m_reduction_pct": round(
                ((t_actual_total_min - commit_confirmed_10m) / t_actual_total_min) * 100.0, 1
            ),
            "serial_single_engineer_rollback_min": serial_rollback_min,
            "serial_single_engineer_total_mttr_min": serial_total_min,
            "coordinated_sharded_rollback_min": coordinated_rollback_min,
            "coordinated_sharded_total_mttr_min": coordinated_total_min,
            "coordinated_saved_vs_actual_min": round(t_actual_total_min - coordinated_total_min, 1),
            "coordinated_reduction_pct": round(
                ((t_actual_total_min - coordinated_total_min) / t_actual_total_min) * 100.0, 1
            ),
            "uncoordinated_scenarios": {
                "low_clash_w010": uncoord_low,
                "calibrated_clash_w019": uncoord_cal,
                "high_clash_w022": uncoord_high,
            },
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-04",
        "incident": "Cloudflare 2022-06-21 19-MCP Clos Spine BGP Policy Reorder Outage",
        "models": [
            model_pareto_blast_radius(),
            model_wave_rollout_exposure(),
            model_concurrent_rollback_mttr(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PM-04 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-04: Cloudflare 2022-06-21 Spine BGP Outage Quantitative Models ===\n")

    m1 = payload["models"][0]["results"]
    print("[Model 1] 4% Sites Carrying 50% Traffic (Pareto/Zipf Concentration & Multimog Overload)")
    print(f"  Avg MCP share (19 sites): {m1['avg_mcp_traffic_share_pct']}% | Avg legacy share ({m1['n_legacy_sites']} sites): {m1['avg_legacy_traffic_share_pct']}%")
    print(f"  Traffic density ratio (MCP vs legacy avg): {m1['mcp_vs_legacy_density_multiplier_x']}x (exact: 0.96/0.04)")
    print(f"  Calibrated Zipf exponent s={m1['calibrated_zipf_exponent_s']} | Gini={m1['gini_coefficient']}")
    print(f"  Top-1 MCP={m1['top1_mcp_share_pct']}%, Top-5 MCP={m1['top5_mcp_share_pct']}%, Rank-19 smallest MCP={m1['rank19_smallest_mcp_share_pct']}%, Median legacy={m1['median_legacy_share_pct']}% ({m1['top1_vs_median_legacy_x']}x ratio)")
    for sc in m1["multimog_overload_scenarios"]:
        print(
            f"  Multimog off @ {sc['mcp_avg_load_pct']}% MCP load: balanced={sc['with_multimog_util_pct']}% -> "
            f"unbalanced clusters={sc['without_multimog_cluster_utils_pct']}% (overloaded={sc['overloaded_clusters']}/4)"
        )
    print()

    m2 = payload["models"][1]["results"]
    print("[Model 2] Site-Count Waves (MCP Last) vs Architecture-Stratified Traffic Waves")
    print(f"  Strategy A (actual, MCP last): first MCP hit={m2['strategy_a_actual_first_hit_traffic_pct']}% ({m2['strategy_a_sites_hit']} sites), est lost={m2['strategy_a_est_lost_global_traffic_min']} global-traffic-min")
    print(f"  Strategy B (unstratified random): P(0 MCP in 1% wave)={m2['strategy_b_p_zero_mcp_in_1pct_wave']}%, P(0 MCP in 5% cum)={m2['strategy_b_p_zero_mcp_in_5pct_cum_wave']}%, E[traffic in 20% wave]={m2['strategy_b_expected_traffic_in_20pct_wave_pct']}%")
    w = m2["strategy_c_waves_traffic_pct"]
    print(
        f"  Strategy C (arch-stratified): W1(1 smallest MCP)={w['wave_1_smallest_1_mcp']}%, "
        f"W2(2 MCPs)={w['wave_2_next_2_mcps']}%, W3(6 MCPs)={w['wave_3_next_6_mcps']}%, "
        f"W4a(5 MCPs)={w['wave_4a_5_mcps']}%, W4b(top 5)={w['wave_4b_top_5_mcps']}%"
    )
    print(f"  First-hit blast radius reduction: {m2['first_hit_blast_reduction_smallest_mcp_x']}x (smallest MCP) | {m2['first_hit_blast_reduction_avg_mcp_x']}x (avg MCP)")
    print(f"  Lost global-traffic-min (W1 + 5m commit-confirmed): {m2['strategy_c_auto_5m_lost_global_traffic_min']} ({m2['lost_traffic_min_reduction_with_auto_rollback_x']}x reduction)\n")

    m3 = payload["models"][2]["results"]
    print("[Model 3] Uncoordinated Parallel Manual Rollback vs Locked Sharded vs Commit-Confirmed")
    print(f"  Actual observed MTTR: 75.0 min (31.0 min detect/RCA + 44.0 min rollback)")
    print(f"  Auto commit-confirmed: 5m timer -> {m3['commit_confirmed_5m_mttr_min']} min (-{m3['commit_confirmed_5m_reduction_pct']}%) | 10m default -> {m3['commit_confirmed_10m_mttr_min']} min (-{m3['commit_confirmed_10m_reduction_pct']}%)")
    print(f"  Serial 1-engineer rollback: {m3['serial_single_engineer_rollback_min']} min rollback -> {m3['serial_single_engineer_total_mttr_min']} min total")
    print(f"  Coordinated locked 4-engineer sharded: {m3['coordinated_sharded_rollback_min']} min rollback -> {m3['coordinated_sharded_total_mttr_min']} min total (-{m3['coordinated_reduction_pct']}%, saves {m3['coordinated_saved_vs_actual_min']} min)")
    for k, sc in m3["uncoordinated_scenarios"].items():
        print(
            f"  Uncoordinated ({k}, w={sc['stale_confusion_weight_w']}): E[ops]={sc['expected_site_ops']} "
            f"({sc['rollback_min']} min rollback -> {sc['total_mttr_min']} min MTTR, "
            f"{sc['vs_coordinated_slowdown_x']}x vs locked, ~{sc['expected_re_outage_flips']} re-flips, "
            f"last 3 sites={sc['last_3_sites_time_share_pct']}% of rollback)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
