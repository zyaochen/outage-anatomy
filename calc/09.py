#!/usr/bin/env python3
"""Quantitative verification models for PM-09 (AWS us-east-1 2025-10-19/20 DynamoDB DNS & EC2 DWFM Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors (https://aws.amazon.com/message/101925/):
- Total incident window: 2025-10-20 06:48 UTC (Oct 19 11:48 PM PDT) to 21:20 UTC (Oct 20 2:20 PM PDT) = 14 h 32 min (872 min).
- DynamoDB DNS automation: 1 DNS Planner + 3 independent DNS Enactors across 3 AZs.
- DynamoDB DNS restoration: 09:25 UTC; DNS cache expiry recovery window: 09:25-09:40 UTC = 15 min (900 s).
- DWFM lease timeouts: 06:48-09:24 UTC (156 min); congestive collapse: 09:25-11:14 UTC (109 min);
  throttled restart recovery: 11:14-12:28 UTC (74 min).
- EC2 new instance launch failure window: 09:25-17:36 UTC = 8 h 11 min (491 min);
  Network Manager backlog drain: 12:28-17:36 UTC = 5 h 08 min (308 min);
  Full EC2 recovery: 20:50 UTC = 14 h 02 min (842 min).
- NLB health-check connection errors: 12:30-21:09 UTC (auto-failover disabled at 16:36 UTC, 4 h 06 min).
- Redshift host-replacement workflow long-tail recovery: 2025-10-21 11:05 UTC (28 h 17 min from onset).

Parameters not disclosed in the AWS Post-Event Summary are explicitly marked as illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from typing import Any


def model_enactor_toctou_race() -> dict[str, Any]:
    """Model 1: 3-AZ async DNS Enactor TOCTOU interleaving & empty-record deletion probability."""
    # Primary-source structural anchor: 3 independent Enactors across 3 AZs
    n_enactors = 3

    # Illustrative operational parameters (not disclosed by AWS)
    planner_period_s = 60.0  # Planner emits a new DNS plan generation every 60 s
    cleanup_age_gens = 10  # Plans >= 10 generations older than active plan are eligible for cleanup
    min_stall_s = planner_period_s * cleanup_age_gens  # 600 s (10 min) minimum Enactor 1 stall
    enactor2_cleanup_vuln_s = 12.0  # Vulnerable window between E2 regional apply & E2 cleanup sweep
    heavy_stall_rate_per_enactor_per_yr = 0.25  # Illustrative rate of >=10 min retry-stall per Enactor/yr

    # Closed-form conditional probability that a stalled Enactor 1's regional write lands
    # inside Enactor 2's vulnerable post-apply / pre-cleanup window within a planner cycle
    p_hit_given_stall = enactor2_cleanup_vuln_s / planner_period_s  # 0.20 (20.0%)

    # Deterministic Monte Carlo verification (20,000 stall events, fixed seed)
    rng = random.Random(20251020)
    trials = 20000
    hits = 0
    for _ in range(trials):
        # Uniform random landing offset of Enactor 1's delayed regional write within E2's 60 s cycle
        offset = rng.uniform(0.0, planner_period_s)
        if offset < enactor2_cleanup_vuln_s:
            hits += 1
    mc_p_hit = hits / trials

    # Fleet hazard rate across 3 independent AZ Enactors: lambda_race = N * lambda_stall * p_hit
    lambda_race_per_yr = n_enactors * heavy_stall_rate_per_enactor_per_yr * p_hit_given_stall
    p_1yr = 1.0 - math.exp(-lambda_race_per_yr * 1.0)
    p_3yr = 1.0 - math.exp(-lambda_race_per_yr * 3.0)
    p_5yr = 1.0 - math.exp(-lambda_race_per_yr * 5.0)
    mtbf_yr = 1.0 / lambda_race_per_yr

    # Contrast with fencing token (atomic per-endpoint CAS: new_gen > applied_gen) + non-empty RRset guard
    p_with_fencing_and_guard = 0.0

    return {
        "model": "enactor_toctou_race",
        "primary_source_anchors": {
            "n_enactors_across_azs": n_enactors,
            "freshness_check_mode": "one-time check at plan start (non-atomic across endpoint retries)",
        },
        "illustrative_inputs": {
            "planner_period_s": planner_period_s,
            "cleanup_age_gens": cleanup_age_gens,
            "enactor2_cleanup_vuln_s": enactor2_cleanup_vuln_s,
            "heavy_stall_rate_per_enactor_per_yr": heavy_stall_rate_per_enactor_per_yr,
            "monte_carlo_trials": trials,
        },
        "results": {
            "min_stall_for_cleanup_eligibility_s": round(min_stall_s, 1),
            "min_stall_for_cleanup_eligibility_min": round(min_stall_s / 60.0, 1),
            "conditional_collision_prob_analytic_pct": round(p_hit_given_stall * 100.0, 2),
            "conditional_collision_prob_mc_pct": round(mc_p_hit * 100.0, 2),
            "fleet_race_hazard_per_yr": round(lambda_race_per_yr, 4),
            "expected_mtbf_yr": round(mtbf_yr, 2),
            "cum_prob_1yr_pct": round(p_1yr * 100.0, 2),
            "cum_prob_3yr_pct": round(p_3yr * 100.0, 2),
            "cum_prob_5yr_pct": round(p_5yr * 100.0, 2),
            "with_per_endpoint_cas_and_nonempty_guard_pct": p_with_fencing_and_guard,
        },
    }


def model_dns_15min_cache_drain() -> dict[str, Any]:
    """Model 2: DNS 15-min negative-cache drain curve & recovery reconnect-rate trade-off."""
    # Primary-source anchors (UTC)
    onset_to_diag_min = 50  # 06:48 -> 07:38 UTC
    onset_to_internal_mit_min = 87  # 06:48 -> 08:15 UTC
    onset_to_dns_restore_min = 157  # 06:48 -> 09:25 UTC
    onset_to_global_tables_catchup_min = 164  # 06:48 -> 09:32 UTC
    onset_to_full_ddb_recovery_min = 172  # 06:48 -> 09:40 UTC
    observed_cache_expiry_window_min = 15  # 09:25 -> 09:40 UTC
    observed_cache_expiry_window_s = observed_cache_expiry_window_min * 60.0  # 900 s

    # Illustrative resolver cohort mix honoring RFC 2308 negative-cache caps
    # Uniform worst-case cohort: 100% cache NODATA for full 900 s (15 min)
    # Heterogeneous cohort (illustrative): 30% cap at 60 s, 30% cap at 300 s, 40% honor full 900 s
    cohorts = [
        {"weight": 0.30, "ncache_ttl_s": 60.0},
        {"weight": 0.30, "ncache_ttl_s": 300.0},
        {"weight": 0.40, "ncache_ttl_s": 900.0},
    ]

    sample_minutes = [0, 1, 2, 5, 10, 15]
    drain_curve = []
    for m in sample_minutes:
        t_s = m * 60.0
        uniform_900_recovered = min(1.0, t_s / observed_cache_expiry_window_s)
        hetero_recovered = sum(
            c["weight"] * min(1.0, t_s / c["ncache_ttl_s"]) for c in cohorts
        )
        drain_curve.append(
            {
                "minutes_after_0925_utc": m,
                "utc_clock": f"09:{25 + m:02d}",
                "uniform_900s_recovered_pct": round(uniform_900_recovered * 100.0, 1),
                "heterogeneous_recovered_pct": round(hetero_recovered * 100.0, 1),
            }
        )

    # Reconnect-rate trade-off: illustrative 900,000 clients reconnecting to regional DynamoDB endpoint
    clients = 900_000
    rate_900s_cps = clients / 900.0  # 1,000 new connections/s under uniform 15-min drain
    rate_60s_cps = clients / 60.0  # 15,000 new connections/s under 60-s TTL
    rate_burst_multiplier = rate_60s_cps / rate_900s_cps  # 15.0x

    # Heterogeneous cohort peak reconnect rate during first 60 s (all 3 cohorts expiring concurrently)
    hetero_first_min_cps = sum(
        (clients * c["weight"]) / c["ncache_ttl_s"] for c in cohorts
    )

    return {
        "model": "dns_15min_cache_drain",
        "primary_source_anchors": {
            "onset_to_diagnosis_min": onset_to_diag_min,
            "onset_to_internal_mitigation_min": onset_to_internal_mit_min,
            "onset_to_dns_restore_min": onset_to_dns_restore_min,
            "onset_to_global_tables_catchup_min": onset_to_global_tables_catchup_min,
            "onset_to_full_ddb_recovery_min": onset_to_full_ddb_recovery_min,
            "observed_dns_cache_expiry_window_min": observed_cache_expiry_window_min,
        },
        "illustrative_inputs": {
            "total_reconnecting_clients": clients,
            "heterogeneous_cohorts": cohorts,
        },
        "results": {
            "drain_curve": drain_curve,
            "uniform_900s_reconnect_cps": round(rate_900s_cps, 1),
            "short_60s_reconnect_cps": round(rate_60s_cps, 1),
            "short_vs_900s_burst_multiplier_x": round(rate_burst_multiplier, 1),
            "heterogeneous_first_min_reconnect_cps": round(hetero_first_min_cps, 1),
            "heterogeneous_vs_uniform_peak_x": round(hetero_first_min_cps / rate_900s_cps, 2),
        },
    }


def model_dwfm_congestive_collapse_and_drain() -> dict[str, Any]:
    """Model 3: DWFM lease congestive collapse, Network Manager backlog drain, and NLB AZ failover load."""
    # Primary-source duration anchors (all exact UTC intervals from AWS Post-Event Summary)
    dwfm_timeout_phase_min = 156  # 06:48 -> 09:24 UTC
    dwfm_collapse_phase_min = 109  # 09:25 -> 11:14 UTC
    dwfm_recovery_phase_min = 74  # 11:14 -> 12:28 UTC
    nm_backlog_phase_min = 308  # 12:28 -> 17:36 UTC (5 h 08 min)
    ec2_launch_impairment_min = 491  # 09:25 -> 17:36 UTC (8 h 11 min)
    ec2_total_impact_min = 842  # 06:48 -> 20:50 UTC (14 h 02 min)
    nlb_autofailover_impairment_min = 246  # 12:30 -> 16:36 UTC (4 h 06 min until disabled)
    total_event_min = 872  # 06:48 -> 21:20 UTC (14 h 32 min)
    redshift_longtail_min = 1697  # Oct 20 06:48 -> Oct 21 11:05 UTC (28 h 17 min)

    # Sub-model 3A: DWFM congestive collapse & throttled drain (illustrative shard parameters)
    droplets_per_unit = 12_000  # Illustrative droplets managed by a DWFM scheduling unit
    service_rate_per_min = 180.0  # 3.0 leases/s sustainable capacity
    service_rate_per_s = service_rate_per_min / 60.0
    rpc_timeout_s = 30.0  # Lease establishment workflow timeout
    critical_queue_depth = service_rate_per_s * rpc_timeout_s  # 90 queued requests -> W_q == 30 s

    unthrottled_burst_queued = 1_000  # Illustrative simultaneous burst in FIFO queue at 09:25 UTC
    unthrottled_wait_s = unthrottled_burst_queued / service_rate_per_s  # 333.3 s >> 30 s
    unthrottled_goodput_per_min = 0.0  # Every FIFO head item is already expired -> congestive collapse

    # Post-11:14 UTC: selective restart flushes stale queue + admission throttled below mu
    throttled_admit_per_min = 165.0  # rho = 165 / 180 = 0.917
    throttled_rho = throttled_admit_per_min / service_rate_per_min
    # M/M/1 mean wait for throttled steady state: E[W] = 1 / (mu - lambda)
    throttled_mean_wait_s = 60.0 / (service_rate_per_min - throttled_admit_per_min)  # 4.0 s << 30 s
    throttled_drain_min = droplets_per_unit / throttled_admit_per_min  # 72.7 min (~74 min observed)

    # Sub-model 3B: Network Manager backlog drain (illustrative propagation rates)
    nm_normal_arrival_per_min = 800.0
    nm_capacity_per_min = 1_200.0
    nm_net_drain_per_min = nm_capacity_per_min - nm_normal_arrival_per_min  # 400 ops/min
    # Deferred mutations accumulated across 5 h 40 min of outage/re-launches (~2.5 h equiv full rate)
    nm_backlog_ops = 120_000.0
    nm_drain_min = nm_backlog_ops / nm_net_drain_per_min  # 300.0 min (~308 min observed)

    # Sub-model 3C: NLB multi-AZ health-check flapping load amplification (3-AZ illustrative NLB)
    az_total = 3
    baseline_util_pct = 65.0  # Illustrative steady-state per-AZ backend utilization
    util_after_1_az_removed_pct = baseline_util_pct * (az_total / (az_total - 1))  # 97.5%
    util_after_2_az_removed_pct = baseline_util_pct * (az_total / (az_total - 2))  # 195.0% (collapse)
    # With velocity control capping automatic removal at 25% of fleet capacity (fail-open beyond cap)
    velocity_cap_removed_frac = 0.25
    util_with_velocity_cap_pct = baseline_util_pct / (1.0 - velocity_cap_removed_frac)  # 86.7%

    return {
        "model": "dwfm_congestive_collapse_and_drain",
        "primary_source_anchors": {
            "dwfm_timeout_phase_min": dwfm_timeout_phase_min,
            "dwfm_collapse_phase_min": dwfm_collapse_phase_min,
            "dwfm_recovery_phase_min": dwfm_recovery_phase_min,
            "nm_backlog_phase_min": nm_backlog_phase_min,
            "ec2_launch_impairment_min": ec2_launch_impairment_min,
            "ec2_total_impact_min": ec2_total_impact_min,
            "nlb_autofailover_impairment_min": nlb_autofailover_impairment_min,
            "total_event_min": total_event_min,
            "redshift_longtail_min": redshift_longtail_min,
            "cascade_amplification_vs_ddb_x": round(total_event_min / 172.0, 2),
        },
        "illustrative_inputs": {
            "droplets_per_unit": droplets_per_unit,
            "dwfm_service_rate_per_min": service_rate_per_min,
            "dwfm_rpc_timeout_s": rpc_timeout_s,
            "dwfm_unthrottled_burst_queued": unthrottled_burst_queued,
            "dwfm_throttled_admit_per_min": throttled_admit_per_min,
            "nm_normal_arrival_per_min": nm_normal_arrival_per_min,
            "nm_capacity_per_min": nm_capacity_per_min,
            "nm_backlog_ops": nm_backlog_ops,
            "nlb_baseline_util_pct": baseline_util_pct,
            "nlb_velocity_cap_removed_frac": velocity_cap_removed_frac,
        },
        "results": {
            "dwfm_critical_queue_depth_for_collapse": round(critical_queue_depth, 1),
            "dwfm_unthrottled_fifo_wait_s": round(unthrottled_wait_s, 1),
            "dwfm_unthrottled_wait_vs_timeout_x": round(unthrottled_wait_s / rpc_timeout_s, 2),
            "dwfm_unthrottled_goodput_per_min": unthrottled_goodput_per_min,
            "dwfm_throttled_utilization_rho": round(throttled_rho, 3),
            "dwfm_throttled_mean_wait_s": round(throttled_mean_wait_s, 2),
            "dwfm_throttled_drain_min": round(throttled_drain_min, 1),
            "nm_net_drain_rate_per_min": round(nm_net_drain_per_min, 1),
            "nm_estimated_drain_min": round(nm_drain_min, 1),
            "nm_estimated_drain_h": round(nm_drain_min / 60.0, 2),
            "nlb_util_1_az_removed_pct": round(util_after_1_az_removed_pct, 1),
            "nlb_util_2_az_removed_pct": round(util_after_2_az_removed_pct, 1),
            "nlb_util_with_25pct_velocity_cap_pct": round(util_with_velocity_cap_pct, 1),
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-09",
        "incident": "AWS us-east-1 2025-10-19/20 DynamoDB DNS Enactor Race & EC2 DWFM Collapse",
        "models": [
            model_enactor_toctou_race(),
            model_dns_15min_cache_drain(),
            model_dwfm_congestive_collapse_and_drain(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PM-09 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-09: AWS us-east-1 2025-10-19/20 DynamoDB DNS & EC2 DWFM Quantitative Models ===\n")

    m1 = payload["models"][0]["results"]
    print("[Model 1] 3-AZ Async DNS Enactor TOCTOU Race & Empty-Record Deletion Probability")
    print(f"  Min Enactor 1 stall to hit cleanup age (10 gens x 60 s): {m1['min_stall_for_cleanup_eligibility_s']} s ({m1['min_stall_for_cleanup_eligibility_min']} min)")
    print(f"  Conditional collision prob given stall: analytic={m1['conditional_collision_prob_analytic_pct']}%, Monte Carlo (20k)={m1['conditional_collision_prob_mc_pct']}%")
    print(f"  3-AZ fleet latent hazard: {m1['fleet_race_hazard_per_yr']}/yr (MTBF={m1['expected_mtbf_yr']} yr)")
    print(f"  Cumulative trigger prob: 1 yr={m1['cum_prob_1yr_pct']}%, 3 yr={m1['cum_prob_3yr_pct']}%, 5 yr={m1['cum_prob_5yr_pct']}%")
    print(f"  With per-endpoint CAS fencing token + non-empty RRset guard: {m1['with_per_endpoint_cas_and_nonempty_guard_pct']}%\n")

    m2 = payload["models"][1]["results"]
    a2 = payload["models"][1]["primary_source_anchors"]
    print("[Model 2] DNS 15-min Negative Cache Drain & Recovery Reconnect-Rate Trade-off")
    print(f"  Primary anchors: diag=+{a2['onset_to_diagnosis_min']}m, internal=+{a2['onset_to_internal_mitigation_min']}m, DNS restore=+{a2['onset_to_dns_restore_min']}m, Global Tables=+{a2['onset_to_global_tables_catchup_min']}m, full DDB=+{a2['onset_to_full_ddb_recovery_min']}m (cache drain={a2['observed_dns_cache_expiry_window_min']}m)")
    for row in m2["drain_curve"]:
        print(
            f"    +{row['minutes_after_0925_utc']:2d}m ({row['utc_clock']} UTC): "
            f"uniform-900s={row['uniform_900s_recovered_pct']:5.1f}% | "
            f"heterogeneous(60/300/900s)={row['heterogeneous_recovered_pct']:5.1f}%"
        )
    print(
        f"  Reconnect burst (900k clients): uniform 900s={m2['uniform_900s_reconnect_cps']} cps | "
        f"short 60s={m2['short_60s_reconnect_cps']} cps ({m2['short_vs_900s_burst_multiplier_x']}x) | "
        f"heterogeneous 1st-min={m2['heterogeneous_first_min_reconnect_cps']} cps ({m2['heterogeneous_vs_uniform_peak_x']}x)\n"
    )

    m3 = payload["models"][2]["results"]
    a3 = payload["models"][2]["primary_source_anchors"]
    print("[Model 3] DWFM Lease Congestive Collapse, Network Manager Backlog & NLB AZ Failover")
    print(f"  Primary durations: DDB=172m, DWFM collapse=109m, DWFM drain=74m, NM backlog=308m, EC2 launch=491m (8h11m), total=872m (14h32m, {a3['cascade_amplification_vs_ddb_x']}x DDB), Redshift tail=1697m (28h17m)")
    print(f"  DWFM collapse threshold: Q_crit={m3['dwfm_critical_queue_depth_for_collapse']} queued leases; 1000-burst wait={m3['dwfm_unthrottled_fifo_wait_s']} s ({m3['dwfm_unthrottled_wait_vs_timeout_x']}x 30s timeout) -> goodput={m3['dwfm_unthrottled_goodput_per_min']}/min")
    print(f"  DWFM throttled recovery (165/180 min^-1, rho={m3['dwfm_throttled_utilization_rho']}): E[W]={m3['dwfm_throttled_mean_wait_s']} s, full drain={m3['dwfm_throttled_drain_min']} min (observed 74 min)")
    print(f"  Network Manager drain (120k ops @ 400 ops/min net): {m3['nm_estimated_drain_min']} min ({m3['nm_estimated_drain_h']} h; observed 308 min / 5h08m)")
    print(f"  NLB 3-AZ flapping (65% base): 1 AZ out={m3['nlb_util_1_az_removed_pct']}%, 2 AZs out={m3['nlb_util_2_az_removed_pct']}% | with 25% velocity cap={m3['nlb_util_with_25pct_velocity_cap_pct']}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
