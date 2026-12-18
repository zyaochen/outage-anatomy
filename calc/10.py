#!/usr/bin/env python3
"""PM-10 quantitative models for Google Cloud Incident #25005 & Cloudflare cross-cloud cascade (2025-06-12).

Pure Python 3 standard library. Run directly for formatted tables or pass --json for machine-readable output.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from typing import Any


def model_1_replication_vs_canary() -> dict[str, Any]:
    """Model 1: Global Spanner replication blast radius vs regional binary canary bypass."""
    # Calendar & official incident facts
    latent_days = 14  # 2025-05-29 binary rollout to 2025-06-12 trigger
    # Illustrative global region count (GCP operated ~40-42 regions in mid-2025; explicitly marked illustrative)
    regions_total = 40
    # Illustrative metadata replication latency ("within seconds" in Google Incident #25005)
    spanner_rep_sec = 5.0
    # Binary progressive canary rollout duration (days) and first-wave size
    binary_wave1_regions = 1
    binary_wave1_share = binary_wave1_regions / regions_total

    # Because no policy triggered the dormant path during the 14-day soak,
    # defect exposure probability during binary canary was 0 -> 100% regional coverage reached.
    coverage_at_trigger = 1.0
    simultaneous_affected_regions = int(regions_total * coverage_at_trigger)
    blast_amplification_vs_canary = simultaneous_affected_regions / binary_wave1_regions

    # Progressive data/policy wave rollout (illustrative: 1 -> 2 -> 5 -> 10 -> 40 regions, 30 min soak)
    policy_wave1_regions = 1
    policy_wave1_share = policy_wave1_regions / regions_total
    policy_soak_min = 30
    policy_breaker_detect_min = 2

    # Common-cause failure dominance analysis (illustrative probabilities)
    p_region_indep = 1e-3  # Independent single-region outage probability per window
    p_indep_2region = p_region_indep ** 2
    p_global_pill = 1e-4  # Correlated global config/policy poison-pill probability
    # System simultaneous dual-region failure = 1 - (1 - p_pill) * (1 - p_indep^2)
    p_dual_with_pill = 1.0 - (1.0 - p_global_pill) * (1.0 - p_indep_2region)
    common_cause_dominance_ratio = p_dual_with_pill / p_indep_2region

    return {
        "name": "Model 1: Global Spanner Replication vs Regional Code Canary",
        "parameters_illustrative": {
            "regions_total": regions_total,
            "spanner_rep_sec": spanner_rep_sec,
            "policy_soak_min": policy_soak_min,
            "policy_breaker_detect_min": policy_breaker_detect_min,
            "p_region_indep": p_region_indep,
            "p_global_pill": p_global_pill,
        },
        "facts": {
            "latent_days": latent_days,
            "binary_wave1_share_pct": round(binary_wave1_share * 100, 2),
        },
        "regimes": {
            "A_code_canary_only_global_data": {
                "affected_regions": simultaneous_affected_regions,
                "affected_share_pct": 100.0,
                "time_to_global_sec": spanner_rep_sec,
                "blast_amplification_x": round(blast_amplification_vs_canary, 1),
            },
            "B_progressive_policy_rollout_with_breaker": {
                "affected_regions": policy_wave1_regions,
                "affected_share_pct": round(policy_wave1_share * 100, 2),
                "halt_time_min": policy_breaker_detect_min,
                "blast_reduction_x": round(simultaneous_affected_regions / policy_wave1_regions, 1),
            },
            "C_schema_validation_plus_feature_flag": {
                "affected_regions_if_caught_at_write": 0,
                "affected_regions_if_flag_wave1": policy_wave1_regions,
                "affected_share_upper_pct": round(policy_wave1_share * 100, 2),
            },
        },
        "common_cause_dominance": {
            "p_indep_2region": p_indep_2region,
            "p_dual_with_pill": round(p_dual_with_pill, 10),
            "dominance_ratio_x": round(common_cause_dominance_ratio, 1),
        },
    }


def _simulate_recovery(
    strategy: str,
    n_tasks: int,
    rpcs_per_task: int,
    capacity_rps: float,
    base_load_rps: float,
    horizon_sec: int,
    seed: int = 20250612,
) -> dict[str, Any]:
    """Discrete 1-second tick simulation of restarting Service Control tasks hitting Spanner."""
    rng = random.Random(seed)
    # Each task has: next_attempt_sec (int), attempt_idx (int), done (bool)
    next_attempt = [0] * n_tasks
    attempts = [0] * n_tasks
    done = [False] * n_tasks

    # Initial scheduling for startup-jittered strategy
    if strategy == "full_jitter_plus_startup_spread":
        for i in range(n_tasks):
            next_attempt[i] = rng.randint(0, 29)
    elif strategy == "full_jitter_only":
        # All tasks still restart at t=0 (after kill switch), then use full jitter backoff on retry
        pass

    peak_rps = 0.0
    peak_second = 0
    overload_seconds = 0
    completed = 0
    t_99_sec: int | None = None
    total_rpcs_sent = 0

    base_delay = 2.0
    max_delay = 60.0

    for t in range(horizon_sec):
        active_indices = [i for i in range(n_tasks) if not done[i] and next_attempt[i] == t]
        demand_rps = len(active_indices) * rpcs_per_task
        total_rps = base_load_rps + demand_rps
        total_rpcs_sent += demand_rps

        if total_rps > peak_rps:
            peak_rps = total_rps
            peak_second = t

        if total_rps <= capacity_rps:
            success_prob = 1.0
        else:
            overload_seconds += 1
            # Metastable congestion collapse curve: goodput drops sharply above capacity
            overload_ratio = (total_rps - capacity_rps) / capacity_rps
            effective_avail = max(0.0, (capacity_rps - base_load_rps) * math.exp(-1.5 * overload_ratio))
            success_prob = min(1.0, effective_avail / demand_rps) if demand_rps > 0 else 1.0

        for i in active_indices:
            if rng.random() < success_prob:
                done[i] = True
                completed += 1
            else:
                k = attempts[i]
                attempts[i] = k + 1
                cap = min(max_delay, base_delay * (2 ** min(k, 6)))
                if strategy == "fixed_no_jitter":
                    delay = max(1, int(round(base_delay)))
                elif strategy == "exp_no_jitter":
                    delay = max(1, int(round(cap)))
                elif strategy == "equal_jitter":
                    delay = max(1, int(round(cap / 2.0 + rng.uniform(0.0, cap / 2.0))))
                elif strategy in ("full_jitter_only", "full_jitter_plus_startup_spread"):
                    delay = max(1, int(round(rng.uniform(1.0, cap + 1.0))))
                else:
                    raise ValueError(f"Unknown strategy: {strategy}")
                next_attempt[i] = t + delay

        if t_99_sec is None and completed >= int(0.99 * n_tasks):
            t_99_sec = t

    return {
        "strategy": strategy,
        "peak_rps": round(peak_rps, 1),
        "peak_to_capacity_x": round(peak_rps / capacity_rps, 2),
        "peak_second": peak_second,
        "overload_seconds": overload_seconds,
        "completed_at_120s": completed,
        "completed_pct_at_120s": round(completed / n_tasks * 100.0, 2),
        "t_99_sec": t_99_sec,
        "total_bootstrap_rpcs_sent": total_rpcs_sent,
        "rpc_amplification_x": round(total_rpcs_sent / (n_tasks * rpcs_per_task), 2),
    }


def model_2_thundering_herd() -> dict[str, Any]:
    """Model 2: us-central1 unjittered synchronized restart thundering herd vs jittered backoff."""
    # Exact official timeline durations (2025-06-12 UTC)
    # 17:49 UTC core start -> 19:48 UTC non-us-central1 mitigated -> 20:49 UTC core resolved -> 01:18 UTC (+1d) closed
    non_usc1_mitigation_min = 119  # 17:49 -> 19:48
    core_resolution_min = 180  # 17:49 -> 20:49
    usc1_herd_penalty_min = core_resolution_min - non_usc1_mitigation_min  # 61 min
    herd_share_of_core_pct = round(usc1_herd_penalty_min / core_resolution_min * 100.0, 1)
    long_tail_total_min = 449  # 17:49 -> next day 01:18 (7h 29m)

    # Illustrative us-central1 Spanner + Service Control restart parameters
    n_tasks = 12_000
    rpcs_per_task = 5
    capacity_rps = 15_000.0
    base_load_rps = 3_000.0
    horizon_sec = 120

    strategies = [
        "fixed_no_jitter",
        "exp_no_jitter",
        "equal_jitter",
        "full_jitter_only",
        "full_jitter_plus_startup_spread",
    ]
    results = {
        s: _simulate_recovery(s, n_tasks, rpcs_per_task, capacity_rps, base_load_rps, horizon_sec)
        for s in strategies
    }

    return {
        "name": "Model 2: us-central1 Thundering Herd vs Jittered Exponential Backoff",
        "official_durations": {
            "non_usc1_mitigation_min": non_usc1_mitigation_min,
            "core_resolution_min": core_resolution_min,
            "usc1_herd_penalty_min": usc1_herd_penalty_min,
            "herd_share_of_core_pct": herd_share_of_core_pct,
            "long_tail_total_min": long_tail_total_min,
            "long_tail_hours": round(long_tail_total_min / 60.0, 2),
        },
        "parameters_illustrative": {
            "n_tasks": n_tasks,
            "rpcs_per_task": rpcs_per_task,
            "single_wave_demand_rps": n_tasks * rpcs_per_task,
            "spanner_capacity_rps": capacity_rps,
            "base_load_rps": base_load_rps,
            "available_headroom_rps": capacity_rps - base_load_rps,
            "horizon_sec": horizon_sec,
        },
        "strategies": results,
    }


def model_3_cross_cloud_kv_availability() -> dict[str, Any]:
    """Model 3: Cross-cloud single-storage dependency (KV 90.22% failure) vs multi-cloud & static cache escape."""
    # Official Cloudflare incident facts (2025-06-12)
    cf_outage_min = 148  # 2h 28m
    observed_kv_fail_rate = 0.9022  # 90.22%
    observed_do_sqlite_peak_err = 0.22  # 22%

    # Calibrate edge-cache & write-ratio decomposition to match 90.22% observed failure
    # F_kv = (w + (1 - w) * (1 - h)) * p_origin = (1 - (1 - w) * h) * p_origin
    p_origin_outage = 0.99  # Illustrative GCP backing API 503 failure rate during Service Control crash loop
    write_ratio = 0.15  # Illustrative write share
    origin_dependent_share = observed_kv_fail_rate / p_origin_outage
    edge_cache_served_share = 1.0 - origin_dependent_share  # (1 - w) * h
    implied_read_hit_rate = edge_cache_served_share / (1.0 - write_ratio)

    # Annual error budget math (365 days = 525,600 min)
    minutes_per_year = 365 * 24 * 60
    budget_4_nines_min = minutes_per_year * (1.0 - 0.9999)  # 52.56 min/yr

    # Scenario 1: Single third-party cloud (actual incident state)
    s1_fail_rate = observed_kv_fail_rate
    s1_err_minutes = cf_outage_min * s1_fail_rate
    s1_annual_avail = 1.0 - (s1_err_minutes / minutes_per_year)
    s1_budget_burn_x = s1_err_minutes / budget_4_nines_min

    # Scenario 2: Extended edge static cache / stale-while-revalidate (read hit h=0.70, writes still fail)
    h_stale = 0.70
    s2_fail_rate = (write_ratio + (1.0 - write_ratio) * (1.0 - h_stale)) * p_origin_outage
    s2_err_minutes = cf_outage_min * s2_fail_rate
    s2_annual_avail = 1.0 - (s2_err_minutes / minutes_per_year)

    # Scenario 3: Stale-while-revalidate (h=0.70) + local async write-behind buffer for eventual KV
    s3_fail_rate = (1.0 - write_ratio) * (1.0 - h_stale) * p_origin_outage
    s3_err_minutes = cf_outage_min * s3_fail_rate
    s3_annual_avail = 1.0 - (s3_err_minutes / minutes_per_year)

    # Scenario 4: Active-active dual backing store (Cloud A + self-hosted R2 / Cloud B, 2-min failover detection)
    failover_detect_min = 2.0
    p_backup_err = 0.0001
    s4_err_minutes = failover_detect_min * s1_fail_rate + (cf_outage_min - failover_detect_min) * p_backup_err
    s4_fail_rate = s4_err_minutes / cf_outage_min
    s4_annual_avail = 1.0 - (s4_err_minutes / minutes_per_year)
    s4_err_reduction_x = s1_err_minutes / s4_err_minutes

    # Migration trough risk model (illustrative 180-day transition window)
    # Compare operating at M=1 provider during migration vs overlapping M=2 providers
    migration_days = 180
    lambda_major_outage_per_year = 1.0  # Illustrative: 1 multi-hour regional/global control-plane outage/yr/cloud
    p_outage_single_180d = 1.0 - math.exp(-lambda_major_outage_per_year * (migration_days / 365.0))
    # For M=2 independent clouds, simultaneous overlap probability of two 2.5h outages within 180 days:
    # Approximate overlap probability = 2 * lambda_A * lambda_B * (180/365) * (2.5 / 8760)
    outage_dur_yr = (cf_outage_min / 60.0) / 8760.0
    p_overlap_dual_180d = 2.0 * (lambda_major_outage_per_year ** 2) * (migration_days / 365.0) * outage_dur_yr
    migration_trough_risk_ratio = p_outage_single_180d / p_overlap_dual_180d

    return {
        "name": "Model 3: Cross-Cloud KV Failure Rate & Multi-Cloud / Static Cache Escape",
        "facts": {
            "cf_outage_min": cf_outage_min,
            "observed_kv_fail_pct": round(observed_kv_fail_rate * 100.0, 2),
            "observed_do_sqlite_peak_err_pct": round(observed_do_sqlite_peak_err * 100.0, 2),
        },
        "calibration_illustrative": {
            "p_origin_outage": p_origin_outage,
            "write_ratio": write_ratio,
            "origin_dependent_share_pct": round(origin_dependent_share * 100.0, 2),
            "edge_cache_served_share_pct": round(edge_cache_served_share * 100.0, 2),
            "implied_read_hit_rate_pct": round(implied_read_hit_rate * 100.0, 2),
            "budget_4_nines_min_per_year": round(budget_4_nines_min, 2),
        },
        "scenarios": {
            "S1_single_cloud_incident": {
                "window_fail_pct": round(s1_fail_rate * 100.0, 2),
                "effective_error_min": round(s1_err_minutes, 2),
                "annual_avail_pct": round(s1_annual_avail * 100.0, 4),
                "budget_4_nines_burn_x": round(s1_budget_burn_x, 2),
            },
            "S2_stale_cache_70pct_reads": {
                "window_fail_pct": round(s2_fail_rate * 100.0, 2),
                "effective_error_min": round(s2_err_minutes, 2),
                "annual_avail_pct": round(s2_annual_avail * 100.0, 4),
                "reduction_vs_S1_x": round(s1_err_minutes / s2_err_minutes, 2),
            },
            "S3_stale_cache_plus_write_buffer": {
                "window_fail_pct": round(s3_fail_rate * 100.0, 2),
                "effective_error_min": round(s3_err_minutes, 2),
                "annual_avail_pct": round(s3_annual_avail * 100.0, 4),
                "reduction_vs_S1_x": round(s1_err_minutes / s3_err_minutes, 2),
            },
            "S4_dual_cloud_or_r2_active_active": {
                "failover_detect_min": failover_detect_min,
                "window_fail_pct": round(s4_fail_rate * 100.0, 2),
                "effective_error_min": round(s4_err_minutes, 2),
                "annual_avail_pct": round(s4_annual_avail * 100.0, 4),
                "reduction_vs_S1_x": round(s4_err_reduction_x, 1),
            },
        },
        "migration_trough_180d_illustrative": {
            "p_single_provider_outage_pct": round(p_outage_single_180d * 100.0, 2),
            "p_dual_overlap_outage_pct": round(p_overlap_dual_180d * 100.0, 5),
            "risk_amplification_x": round(migration_trough_risk_ratio, 0),
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "article": "PM-10",
        "incident": "Google Cloud Incident #25005 & Cloudflare Cross-Cloud Cascade (2025-06-12)",
        "model_1": model_1_replication_vs_canary(),
        "model_2": model_2_thundering_herd(),
        "model_3": model_3_cross_cloud_kv_availability(),
    }


def print_human(data: dict[str, Any]) -> None:
    print(f"=== {data['article']}: {data['incident']} ===\n")

    m1 = data["model_1"]
    print(f"[{m1['name']}]")
    print(f"  Latent window: {m1['facts']['latent_days']} days; R = {m1['parameters_illustrative']['regions_total']} regions (illustrative)")
    for k, v in m1["regimes"].items():
        print(f"  {k}: {v}")
    print(f"  Common-cause dominance: {m1['common_cause_dominance']}\n")

    m2 = data["model_2"]
    print(f"[{m2['name']}]")
    print(f"  Official durations: {m2['official_durations']}")
    print(f"  Params (illustrative): N={m2['parameters_illustrative']['n_tasks']} tasks, "
          f"demand={m2['parameters_illustrative']['single_wave_demand_rps']} RPS, "
          f"capacity={m2['parameters_illustrative']['spanner_capacity_rps']} RPS")
    for k, v in m2["strategies"].items():
        print(f"  {k:32s} | peak={v['peak_rps']:8.1f} ({v['peak_to_capacity_x']:4.2f}x C) "
              f"| overload={v['overload_seconds']:3d}s | done@120s={v['completed_pct_at_120s']:6.2f}% "
              f"| t99={v['t_99_sec']} | amp={v['rpc_amplification_x']}x")
    print()

    m3 = data["model_3"]
    print(f"[{m3['name']}]")
    print(f"  Facts: {m3['facts']}")
    print(f"  Calibration (illustrative): {m3['calibration_illustrative']}")
    for k, v in m3["scenarios"].items():
        print(f"  {k:35s} | fail={v['window_fail_pct']:6.2f}% | err_min={v['effective_error_min']:6.2f} "
              f"| yr_avail={v['annual_avail_pct']:.4f}%")
    print(f"  Migration trough (180d, illustrative): {m3['migration_trough_180d_illustrative']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-10 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of human-readable tables.")
    args = parser.parse_args()
    data = run_all()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print_human(data)


if __name__ == "__main__":
    main()
