#!/usr/bin/env python3
"""Quantitative verification models for PM-03 (Fastly 2021-06-08 Global 503 Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors:
- Fastly official summary (2021-06-08): May 12 software deploy -> 27-day latent window
  -> June 8 09:47 UTC trigger by a single valid customer config -> 85% network returning
  errors -> detected in 1 min (09:48 UTC) -> config identified at 10:27 UTC (T+40 min)
  -> recovery started at 10:36 UTC and 95% normal within 49 min -> majority recovered
  at 11:00 UTC (T+73 min) -> mitigated at 12:35 UTC (T+168 min) -> permanent fix deploy
  started at 17:25 UTC (T+458 min).
- Kentik telemetry (2021-06-08): 75% traffic volume drop observed from 09:49 to 10:39 UTC.
- GOV.UK incident report (2021-06-11): ~93% cache hit ratio; detected in 4 min, 15 min
  observation hold, 30 min DNS failover execution (reaching failover right as Fastly
  began recovering).
Parameters not disclosed in primary postmortems are explicitly marked as illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_latent_bug_trigger() -> dict[str, Any]:
    """Model 1: 27-day latent defect trigger probability & shuffle-sharding blast radius."""
    # Primary-source anchors
    latent_days = 27  # 2021-05-12 to 2021-06-08
    observed_blast_pct = 85.0  # 85% of Fastly's network returned errors

    # Illustrative fleet config-activation rate & rare boundary-condition probability
    daily_activations = 5000.0  # Illustrative global valid VCL/config activations per day
    p_trigger_per_activation = 1.0e-5  # Illustrative rare config-combination probability
    rate_per_day = daily_activations * p_trigger_per_activation  # lambda = 0.05 / day

    # Pre-production / canary testing blind spot
    canary_test_configs = 500  # Illustrative QA/staging config test corpus
    p_detect_qa = 1.0 - (1.0 - p_trigger_per_activation) ** canary_test_configs
    p_miss_qa = 1.0 - p_detect_qa

    # Cumulative trigger probability across elapsed production days: P(T) = 1 - exp(-lambda * T)
    horizons = {}
    for days in (1, 3, 7, 14, 27, 60):
        prob = 1.0 - math.exp(-rate_per_day * days)
        horizons[f"day_{days}"] = {
            "days": days,
            "cumulative_activations": int(daily_activations * days),
            "trigger_prob_pct": round(prob * 100.0, 2),
        }

    expected_days = 1.0 / rate_per_day
    median_days = math.log(2.0) / rate_per_day

    # Sensitivity scan across rare probabilities p at T = 27 days
    p_sensitivity = []
    for p_val in (1e-6, 5e-6, 1e-5, 2e-5, 5e-5):
        lam = daily_activations * p_val
        p_24h = 1.0 - math.exp(-lam * 1.0)
        p_27d = 1.0 - math.exp(-lam * latent_days)
        p_qa = 1.0 - (1.0 - p_val) ** canary_test_configs
        p_sensitivity.append(
            {
                "p_per_activation": p_val,
                "qa_500_detect_pct": round(p_qa * 100.0, 3),
                "canary_24h_trigger_pct": round(p_24h * 100.0, 2),
                "day_27_trigger_pct": round(p_27d * 100.0, 2),
            }
        )

    # Multi-tenant shared runtime vs Shuffle Sharding cell isolation
    # (anchored to AWS Builders' Library shuffle-sharding combinatorics)
    isolation_models = []
    for name, total_cells, cells_per_tenant in (
        ("shared_global_fleet_baseline", 1, 1),
        ("shuffle_shard_16c_k2", 16, 2),
        ("shuffle_shard_32c_k2", 32, 2),
        ("shuffle_shard_64c_k4", 64, 4),
    ):
        combos = math.comb(total_cells, cells_per_tenant)
        if total_cells == 1:
            blast_pct = observed_blast_pct
            exact_overlap_pct = 100.0
            any_overlap_pct = 100.0
        else:
            blast_pct = (cells_per_tenant / total_cells) * 100.0
            exact_overlap_pct = (1.0 / combos) * 100.0
            no_overlap = math.comb(total_cells - cells_per_tenant, cells_per_tenant) / combos
            any_overlap_pct = (1.0 - no_overlap) * 100.0
        isolation_models.append(
            {
                "architecture": name,
                "total_cells": total_cells,
                "cells_per_tenant": cells_per_tenant,
                "unique_shards": combos,
                "single_tenant_max_blast_pct": round(blast_pct, 2),
                "exact_shard_overlap_pct": round(exact_overlap_pct, 5),
                "any_cell_overlap_pct": round(any_overlap_pct, 2),
            }
        )

    return {
        "model": "latent_bug_trigger_and_isolation",
        "primary_source_anchors": {
            "may12_to_jun08_latent_days": latent_days,
            "observed_error_network_pct": observed_blast_pct,
        },
        "illustrative_inputs": {
            "daily_valid_config_activations": daily_activations,
            "p_trigger_per_activation": p_trigger_per_activation,
            "canary_test_configs": canary_test_configs,
        },
        "results": {
            "daily_trigger_rate_lambda": round(rate_per_day, 4),
            "qa_detect_prob_pct": round(p_detect_qa * 100.0, 3),
            "qa_miss_prob_pct": round(p_miss_qa * 100.0, 3),
            "expected_days_to_trigger": round(expected_days, 2),
            "median_days_to_trigger": round(median_days, 2),
            "horizons": horizons,
            "p_sensitivity": p_sensitivity,
            "isolation_comparison": isolation_models,
        },
    }


def model_single_vs_multi_cdn_failover() -> dict[str, Any]:
    """Model 2: Single CDN 85% blast radius vs Multi-CDN DNS/BGP failover & SLO budget."""
    # Primary-source anchors
    core_outage_min = 49.0  # 09:47 UTC -> 95% normal within 49 min (Fastly)
    majority_recovery_min = 73.0  # 09:47 -> 11:00 UTC
    full_mitigation_min = 168.0  # 09:47 -> 12:35 UTC (2 h 48 min)
    fastly_error_ratio = 0.85  # 85% of Fastly network returning errors
    kentik_drop_ratio = 0.75  # Kentik observed 75% traffic volume drop
    annual_9999_budget_min = 365.0 * 24.0 * 60.0 * 0.0001  # 52.56 min/year
    annual_9995_budget_min = 365.0 * 24.0 * 60.0 * 0.0005  # 262.80 min/year

    # GOV.UK primary-source failover timing
    govuk_detect_min = 4.0
    govuk_hold_min = 15.0
    govuk_dns_exec_min = 30.0
    govuk_total_failover_min = govuk_detect_min + govuk_hold_min + govuk_dns_exec_min  # 49.0 min

    # Scenario comparison across the 49-min primary disruption window
    # Each scenario computes effective full-outage minutes = integral(error_rate(t) dt)
    # Assuming traffic shifts linearly during the DNS drain segment for automated DNS models.
    scenarios_spec = [
        {
            "name": "single_cdn_affected_pop_100pct",
            "label": "单 CDN（站点全落入 85% 受损 POP）",
            "traffic_on_fastly": 1.00,
            "error_rate_on_fastly": 1.00,
            "pre_drain_min": core_outage_min,
            "drain_min": 0.0,
        },
        {
            "name": "single_cdn_global_85pct",
            "label": "单 CDN（按全网 85% 报错面加权）",
            "traffic_on_fastly": 1.00,
            "error_rate_on_fastly": fastly_error_ratio,
            "pre_drain_min": core_outage_min,
            "drain_min": 0.0,
        },
        {
            "name": "active_passive_manual_govuk_like",
            "label": "主备双 CDN 人工观察切流（4+15+30=49 min）",
            "traffic_on_fastly": 1.00,
            "error_rate_on_fastly": fastly_error_ratio,
            "pre_drain_min": govuk_total_failover_min,
            "drain_min": 0.0,
        },
        {
            "name": "active_passive_auto_dns_60s",
            "label": "主备双 CDN 自动 DNS 逃逸（检测 2m + 切流 2m + 排空 2m）",
            "traffic_on_fastly": 1.00,
            "error_rate_on_fastly": fastly_error_ratio,
            "pre_drain_min": 4.0,
            "drain_min": 2.0,
        },
        {
            "name": "active_active_50_50_auto_dns",
            "label": "双活多 CDN（50/50 权重 + 3 min 自动摘流）",
            "traffic_on_fastly": 0.50,
            "error_rate_on_fastly": fastly_error_ratio,
            "pre_drain_min": 2.0,
            "drain_min": 2.0,
        },
        {
            "name": "multi_cdn_bgp_or_client_race",
            "label": "端侧容灾/BGP Anycast 秒级逃逸（1 min 收敛）",
            "traffic_on_fastly": 0.50,
            "error_rate_on_fastly": fastly_error_ratio,
            "pre_drain_min": 0.5,
            "drain_min": 1.0,
        },
    ]

    scenario_results = []
    baseline_eq_min = core_outage_min * fastly_error_ratio  # 41.65 min
    for sc in scenarios_spec:
        pre = min(sc["pre_drain_min"], core_outage_min)
        rem = max(0.0, core_outage_min - pre)
        drain = min(sc["drain_min"], rem)
        # During linear drain, average exposed fraction is 0.5
        effective_exposed_min = pre + 0.5 * drain
        eq_downtime_min = (
            effective_exposed_min * sc["traffic_on_fastly"] * sc["error_rate_on_fastly"]
        )
        budget_9999_pct = (eq_downtime_min / annual_9999_budget_min) * 100.0
        budget_9995_pct = (eq_downtime_min / annual_9995_budget_min) * 100.0
        reduction_vs_85_pct = (1.0 - eq_downtime_min / baseline_eq_min) * 100.0
        scenario_results.append(
            {
                "name": sc["name"],
                "label": sc["label"],
                "effective_exposed_min": round(effective_exposed_min, 2),
                "equivalent_full_outage_min": round(eq_downtime_min, 2),
                "annual_9999_budget_consumed_pct": round(budget_9999_pct, 1),
                "annual_9995_budget_consumed_pct": round(budget_9995_pct, 1),
                "reduction_vs_single_cdn_85_pct": round(reduction_vs_85_pct, 1),
            }
        )

    # DNS TTL tail-drain model (RFC 1034 uniform remaining TTL + 10% sticky ISP floor=300s)
    sticky_isp_share = 0.10  # Illustrative share of recursive resolvers clamping min TTL to 300s
    sticky_floor_s = 300.0
    dns_ttl_table = []
    for ttl_s in (30, 60, 300, 1800, 3600):
        # Compliant resolvers (90%) drain linearly over [0, ttl_s]; sticky resolvers drain over max(ttl_s, 300s)
        eff_sticky_s = max(float(ttl_s), sticky_floor_s)
        # Time when 95% of traffic has migrated (i.e. remaining fraction <= 0.05)
        # Scan in 1-second increments for exactness
        t_90 = 0
        t_95 = 0
        for t in range(0, int(eff_sticky_s) + 1):
            rem_compliant = max(0.0, 1.0 - t / ttl_s) if ttl_s > 0 else 0.0
            rem_sticky = max(0.0, 1.0 - t / eff_sticky_s)
            rem_total = (1.0 - sticky_isp_share) * rem_compliant + sticky_isp_share * rem_sticky
            if t_90 == 0 and rem_total <= 0.10:
                t_90 = t
            if t_95 == 0 and rem_total <= 0.05:
                t_95 = t
                break
        dns_ttl_table.append(
            {
                "configured_ttl_s": ttl_s,
                "time_to_90pct_shift_s": t_90,
                "time_to_95pct_shift_s": t_95,
                "time_to_95pct_shift_min": round(t_95 / 60.0, 2),
                "full_drain_s": int(eff_sticky_s),
            }
        )

    return {
        "model": "single_vs_multi_cdn_failover",
        "primary_source_anchors": {
            "core_outage_to_95pct_min": core_outage_min,
            "majority_recovery_min": majority_recovery_min,
            "full_mitigation_min": full_mitigation_min,
            "fastly_error_ratio": fastly_error_ratio,
            "kentik_traffic_drop_ratio": kentik_drop_ratio,
            "govuk_timing_min": {
                "detect": govuk_detect_min,
                "observation_hold": govuk_hold_min,
                "dns_execution": govuk_dns_exec_min,
                "total": govuk_total_failover_min,
            },
        },
        "slo_budgets_min": {
            "annual_9999": round(annual_9999_budget_min, 2),
            "annual_9995": round(annual_9995_budget_min, 2),
        },
        "results": {
            "kentik_weighted_lost_min_49m": round(core_outage_min * kentik_drop_ratio, 2),
            "scenarios": scenario_results,
            "dns_ttl_drain": dns_ttl_table,
        },
    }


def model_origin_surge_amplification() -> dict[str, Any]:
    """Model 3: Instantaneous origin回源 amplification during CDN failover & recovery."""
    # Primary-source anchor: GOV.UK ~93% CDN cache hit ratio (7% baseline origin pass-through)
    # Fastly recovery notice: customers experienced increased origin load & lower cache hit ratio.
    backlog_retry_factor = 1.5  # Illustrative post-outage user reload & asset refetch surge
    edge_pop_count = 60  # Illustrative global POP fleet size hitting a hot key simultaneously

    profiles = []
    for label, h0 in (
        ("GOV.UK 一手基线 (H0=93%)", 0.93),
        ("典型内容/电商站点示意 (H0=95%)", 0.95),
        ("高静态占比新闻/媒体示意 (H0=98%)", 0.98),
        ("软件包仓库/静态资产示意 (H0=99%)", 0.99),
    ):
        baseline_origin_share = 1.0 - h0

        # Case A: Direct cutover to origin (bypassing CDN completely, H_cold = 0%)
        direct_origin_pure_x = 1.0 / baseline_origin_share
        direct_origin_with_backlog_x = direct_origin_pure_x * backlog_retry_factor

        # Case B: Failover to cold secondary CDN (initial H_cold = 20% from minimal overlap)
        h_cold_cdn = 0.20
        cold_cdn_pure_x = (1.0 - h_cold_cdn) / baseline_origin_share
        cold_cdn_with_backlog_x = cold_cdn_pure_x * backlog_retry_factor

        # Case C: Failover to warm active-active secondary CDN (5-10% shadow/live traffic keeps hot keys warm, H_warm = 80%)
        h_warm_cdn = 0.80
        warm_cdn_pure_x = (1.0 - h_warm_cdn) / baseline_origin_share
        warm_cdn_with_backlog_x = warm_cdn_pure_x * backlog_retry_factor

        # Case D: Warm CDN + stale-if-error (RFC 5861) + Origin Shield keeping effective hit rate at 90%
        h_shield_stale = 0.90
        shield_stale_pure_x = (1.0 - h_shield_stale) / baseline_origin_share
        shield_stale_with_backlog_x = shield_stale_pure_x * backlog_retry_factor

        profiles.append(
            {
                "profile": label,
                "baseline_hit_ratio_pct": round(h0 * 100.0, 1),
                "baseline_origin_share_pct": round(baseline_origin_share * 100.0, 1),
                "direct_to_origin_pure_x": round(direct_origin_pure_x, 2),
                "direct_to_origin_with_backlog_x": round(direct_origin_with_backlog_x, 2),
                "cold_secondary_cdn_pure_x": round(cold_cdn_pure_x, 2),
                "cold_secondary_cdn_with_backlog_x": round(cold_cdn_with_backlog_x, 2),
                "warm_secondary_cdn_pure_x": round(warm_cdn_pure_x, 2),
                "warm_secondary_cdn_with_backlog_x": round(warm_cdn_with_backlog_x, 2),
                "warm_plus_shield_stale_with_backlog_x": round(shield_stale_with_backlog_x, 2),
            }
        )

    # Hot-key thundering herd collapse across 60 POPs (illustrative 100 concurrent misses/POP)
    concurrent_misses_per_pop = 100
    raw_hotkey_origin_reqs = edge_pop_count * concurrent_misses_per_pop  # 6,000
    after_intra_pop_clustering = edge_pop_count  # 60 (1 per POP via consistent hashing fetch node)
    after_single_origin_shield = 1  # 1 (collapsed again at Shield POP)
    after_dual_origin_shield = 2  # 2 (HA dual-shield topology)

    hotkey_collapsing = {
        "illustrative_edge_pops": edge_pop_count,
        "illustrative_concurrent_misses_per_pop": concurrent_misses_per_pop,
        "no_collapsing_origin_reqs": raw_hotkey_origin_reqs,
        "intra_pop_clustering_origin_reqs": after_intra_pop_clustering,
        "single_shield_origin_reqs": after_single_origin_shield,
        "dual_shield_origin_reqs": after_dual_origin_shield,
        "clustering_reduction_x": round(raw_hotkey_origin_reqs / after_intra_pop_clustering, 1),
        "dual_shield_total_reduction_x": round(raw_hotkey_origin_reqs / after_dual_origin_shield, 1),
        "single_shield_vs_clustering_reduction_x": round(
            after_intra_pop_clustering / after_single_origin_shield, 1
        ),
    }

    return {
        "model": "origin_surge_amplification",
        "primary_source_anchors": {
            "govuk_cache_hit_ratio_pct": 93.0,
            "fastly_recovery_tail_min": 119.0,  # 10:36 -> 12:35 UTC
        },
        "illustrative_inputs": {
            "backlog_retry_factor": backlog_retry_factor,
            "cold_cdn_initial_hit_pct": 20.0,
            "warm_cdn_initial_hit_pct": 80.0,
            "warm_shield_stale_hit_pct": 90.0,
        },
        "results": {
            "site_profiles": profiles,
            "hotkey_collapsing": hotkey_collapsing,
        },
    }


def build_report() -> dict[str, Any]:
    return {
        "chapter": "PM-03",
        "incident": "Fastly 2021-06-08 Global 503 Outage",
        "models": {
            "latent_bug_trigger": model_latent_bug_trigger(),
            "single_vs_multi_cdn_failover": model_single_vs_multi_cdn_failover(),
            "origin_surge_amplification": model_origin_surge_amplification(),
        },
    }


def print_human(report: dict[str, Any]) -> None:
    m1 = report["models"]["latent_bug_trigger"]["results"]
    m2 = report["models"]["single_vs_multi_cdn_failover"]["results"]
    m3 = report["models"]["origin_surge_amplification"]["results"]

    print("=== PM-03 Fastly 2021-06-08 Quantitative Verification ===")
    print("\n[Model 1] 27-Day Latent Bug Trigger Probability & Isolation")
    print(
        f"  QA (500 configs, p=1e-5): detect={m1['qa_detect_prob_pct']}%, "
        f"miss={m1['qa_miss_prob_pct']}%"
    )
    print(
        f"  Production (5000 activations/d, lambda={m1['daily_trigger_rate_lambda']}/d): "
        f"E[T]={m1['expected_days_to_trigger']}d, Median={m1['median_days_to_trigger']}d"
    )
    for k, h in m1["horizons"].items():
        print(
            f"    {k:>6s}: {h['cumulative_activations']:>7d} activations -> "
            f"P(trigger)={h['trigger_prob_pct']}%"
        )
    print("  Shuffle Sharding Blast Radius:")
    for iso in m1["isolation_comparison"]:
        print(
            f"    {iso['architecture']:<28s}: cells={iso['total_cells']:>2d}, k={iso['cells_per_tenant']}, "
            f"shards={iso['unique_shards']:>7d}, max_blast={iso['single_tenant_max_blast_pct']:>5.2f}%, "
            f"exact_overlap={iso['exact_shard_overlap_pct']}%"
        )

    print("\n[Model 2] Single CDN (85%) vs Multi-CDN Failover (49-min Core Window)")
    print(
        f"  Annual SLO budgets: 99.99% = {report['models']['single_vs_multi_cdn_failover']['slo_budgets_min']['annual_9999']} min, "
        f"99.95% = {report['models']['single_vs_multi_cdn_failover']['slo_budgets_min']['annual_9995']} min"
    )
    for sc in m2["scenarios"]:
        print(
            f"    {sc['label']}: eq_outage={sc['equivalent_full_outage_min']:>5.2f} min, "
            f"99.99% budget={sc['annual_9999_budget_consumed_pct']:>5.1f}%, "
            f"vs_single_85={sc['reduction_vs_single_cdn_85_pct']:>+5.1f}%"
        )
    print("  DNS TTL Tail Drain (10% sticky ISP floor=300s):")
    for row in m2["dns_ttl_drain"]:
        print(
            f"    TTL={row['configured_ttl_s']:>4d}s -> 90% in {row['time_to_90pct_shift_s']:>4d}s, "
            f"95% in {row['time_to_95pct_shift_s']:>4d}s ({row['time_to_95pct_shift_min']} min)"
        )

    print("\n[Model 3] Origin Surge Amplification & Request Collapsing")
    for p in m3["site_profiles"]:
        print(
            f"    {p['profile']}: direct={p['direct_to_origin_pure_x']}x "
            f"(w/1.5x backlog={p['direct_to_origin_with_backlog_x']}x), "
            f"cold_cdn={p['cold_secondary_cdn_pure_x']}x (w/backlog={p['cold_secondary_cdn_with_backlog_x']}x), "
            f"warm_cdn={p['warm_secondary_cdn_pure_x']}x (w/backlog={p['warm_secondary_cdn_with_backlog_x']}x), "
            f"warm+shield+stale(w/backlog)={p['warm_plus_shield_stale_with_backlog_x']}x"
        )
    hk = m3["hotkey_collapsing"]
    print(
        f"  Hot-key collapse (60 POPs x 100 misses): raw={hk['no_collapsing_origin_reqs']} -> "
        f"clustering={hk['intra_pop_clustering_origin_reqs']} ({hk['clustering_reduction_x']}x) -> "
        f"dual_shield={hk['dual_shield_origin_reqs']} ({hk['dual_shield_total_reduction_x']}x)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-03 Fastly 2021 quantitative models")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output")
    args = parser.parse_args()
    report = build_report()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human(report)


if __name__ == "__main__":
    main()
