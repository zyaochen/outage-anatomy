#!/usr/bin/env python3
"""Quantitative verification models for PM-05 (Cloudflare 2025-11-18 Bot Feature File Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors (Cloudflare official postmortem 2025-11-18):
- Hard preallocation cap in FL2 Bot Management module: 200 features (normal active use ~60).
- ClickHouse permissions rollout started at 11:05 UTC; core 5xx errors began 11:20 UTC
  (first customer HTTP errors logged in timeline table at 11:28 UTC; first automated alert 11:31 UTC).
- Feature file regenerated every 5 minutes by a ClickHouse metadata query (`system.columns`
  without `database` filter), causing alternating good/bad files during gradual cluster rollout
  until stabilizing in a continuous failing state around ~13:00 UTC.
- Core traffic restored at 14:30 UTC (after stopping generation at 14:24 UTC and pushing a known-good
  file); Dashboard had two degraded windows (11:30-13:10 UTC via Workers KV; 14:40-15:30 UTC via
  login retry backlog); full recovery at 17:06 UTC (5 h 46 min total from 11:20 UTC).
- Elevated CDN latency during impact was driven by high CPU consumption in debugging/observability
  systems enriching uncaught errors.

All parameters not explicitly published in the official postmortem are marked as illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_feature_limit_overflow() -> dict[str, Any]:
    """Model 1: Feature file row-count doubling vs 200 preallocated cap & memory trade-off."""
    cap = 200  # Primary-source anchor: FL2 Bot Management hard feature cap
    active_ml_features = 60  # Primary-source anchor: "~60 features" actively used

    # Critical baseline file row count above which a k-fold duplication breaches cap
    crit_k2 = cap // 2  # 100 rows -> 2x = 200 (safe), 101 -> 202 (panic!)
    crit_k3 = cap // 3  # 66 rows -> 3x = 198 (safe), 67 -> 201 (panic!)
    crit_k4 = cap // 4  # 50 rows

    # Scenario sweep: candidate rows in feature file before permissions change (illustrative)
    # Explaining why "~60 active features" + metadata/candidate entries or >2x expansion crosses 200.
    scenarios = []
    for label, base_rows, mult in [
        ("active_only_2x", 60, 2.0),
        ("active_only_3.5x", 60, 3.5),
        ("schema_plus_derived_2.0x", 105, 2.0),
        ("schema_plus_derived_2.2x", 110, 2.2),
        ("high_candidate_2.0x", 130, 2.0),
    ]:
        after_rows = round(base_rows * mult)
        headroom_before = cap - base_rows
        headroom_ratio = cap / base_rows
        overflow = after_rows - cap
        scenarios.append(
            {
                "scenario": label,
                "base_rows": base_rows,
                "multiplier_x": mult,
                "after_rows": after_rows,
                "headroom_before_rows": headroom_before,
                "headroom_ratio_x": round(headroom_ratio, 2),
                "breaches_cap": after_rows > cap,
                "overflow_rows": overflow,
            }
        )

    # Preallocation memory trade-off (illustrative struct size per feature slot)
    bytes_per_slot = 64  # Illustrative: feature name ptr/slice + value + metadata
    workers_per_server = 64  # Illustrative worker threads per edge server
    cap_200_per_thread_kib = (cap * bytes_per_slot) / 1024.0
    cap_200_per_server_kib = cap_200_per_thread_kib * workers_per_server
    cap_512_per_server_kib = ((512 * bytes_per_slot) / 1024.0) * workers_per_server
    delta_mem_kib_per_server = cap_512_per_server_kib - cap_200_per_server_kib

    return {
        "model": "feature_limit_overflow",
        "primary_source_anchors": {
            "hard_feature_cap": cap,
            "active_ml_features_approx": active_ml_features,
        },
        "illustrative_inputs": {
            "bytes_per_slot": bytes_per_slot,
            "workers_per_server": workers_per_server,
        },
        "results": {
            "critical_rows_for_2x_breach": crit_k2 + 1,
            "critical_rows_for_3x_breach": crit_k3 + 1,
            "critical_rows_for_4x_breach": crit_k4 + 1,
            "headroom_ratio_at_60_x": round(cap / active_ml_features, 2),
            "scenarios": scenarios,
            "cap_200_per_thread_kib": round(cap_200_per_thread_kib, 2),
            "cap_200_per_server_kib": round(cap_200_per_server_kib, 1),
            "cap_512_per_server_kib": round(cap_512_per_server_kib, 1),
            "delta_mem_200_to_512_kib_per_server": round(delta_mem_kib_per_server, 1),
        },
    }


def model_five_minute_oscillation() -> dict[str, Any]:
    """Model 2: 5-minute periodic generator over gradual ClickHouse rollout -> sawtooth 5xx."""
    gen_period_min = 5  # Primary-source anchor: regenerated every 5 minutes
    # Timeline anchors (all relative to 11:05 UTC rollout start)
    t_rollout_start = 0    # 11:05 UTC
    t_first_impact = 15    # 11:20 UTC
    t_first_http_err = 23  # 11:28 UTC
    t_plateau_start = 115  # ~13:00 UTC (stabilized failing plateau in official chart)
    t_main_resolved = 205  # 14:30 UTC
    t_full_resolved = 361  # 17:06 UTC

    core_outage_min = t_main_resolved - t_first_impact      # 190 min (3 h 10 min)
    total_outage_min = t_full_resolved - t_first_impact     # 346 min (5 h 46 min)
    osc_window_min = t_plateau_start - t_first_http_err     # 92 min (~18 five-min cycles)
    plateau_window_min = t_main_resolved - t_plateau_start  # 90 min (18 five-min cycles)
    longtail_window_min = t_full_resolved - t_main_resolved # 156 min (2 h 36 min)

    # Gradual ClickHouse rollout model (illustrative linear progression over 11:05 -> 13:00 UTC)
    # 23 five-minute cycles from t=0 to t=115 min; active customer impact cycles from t=25 to t=115 (19 points)
    n_rollout_cycles = t_plateau_start // gen_period_min  # 23 steps
    cycle_probs = []
    expected_bad_cycles = 0.0
    expected_flips = 0.0
    expected_good_to_bad_peaks = 0.0

    # Evaluate cycles from t=20 (11:25) to t=115 (13:00) inclusive: 20 windows
    active_ts = list(range(20, t_plateau_start + 1, gen_period_min))
    probs = [min(1.0, max(0.0, t / float(t_plateau_start))) for t in active_ts]

    for idx, (t, p) in enumerate(zip(active_ts, probs)):
        p_flip_here = 2.0 * p * (1.0 - p)
        expected_bad_cycles += p
        if idx > 0:
            p_prev = probs[idx - 1]
            # Transition probability between consecutive independent draws
            p_trans = p_prev * (1.0 - p) + (1.0 - p_prev) * p
            p_rising = (1.0 - p_prev) * p
            expected_flips += p_trans
            expected_good_to_bad_peaks += p_rising
        cycle_probs.append(
            {
                "utc": f"{11 + (5 + t) // 60:02d}:{(5 + t) % 60:02d}",
                "t_min_since_1105": t,
                "updated_node_pct": round(p * 100.0, 1),
                "flip_prob_at_p_pct": round(p_flip_here * 100.0, 1),
            }
        )

    # Peak flip probability occurs at p = 0.50 (50% nodes updated) -> 2 * 0.5 * 0.5 = 50%
    max_flip_prob = 0.5

    # Consecutive bad window probability at p = 0.5 vs p = 0.9
    prob_3_bad_at_50 = 0.5 ** 3
    prob_3_bad_at_90 = 0.9 ** 3

    # Illustrative cumulative 5xx request estimate calibrated to official 5xx chart
    # Official chart visual anchors: oscillating spikes 20M-29M req/s (avg ~10M req/s over 92 min),
    # plateau ~25M req/s over 90 min, long tail ~2M -> 0 req/s (avg ~1.0M req/s over 156 min).
    osc_avg_5xx_rps = 10.0e6
    plateau_avg_5xx_rps = 25.0e6
    tail_avg_5xx_rps = 1.0e6

    osc_failed_reqs = osc_avg_5xx_rps * (osc_window_min * 60.0)
    plateau_failed_reqs = plateau_avg_5xx_rps * (plateau_window_min * 60.0)
    tail_failed_reqs = tail_avg_5xx_rps * (longtail_window_min * 60.0)
    total_failed_reqs = osc_failed_reqs + plateau_failed_reqs + tail_failed_reqs

    # Compare instant global push vs Snapstone / HMD 4-stage canary (1% -> 10% -> 50% -> 100%)
    # If stage 1 (1% traffic cohort) halts and rolls back within 2 minutes:
    canary_cohort_frac = 0.01
    canary_halt_min = 2.0
    # Equivalent fleet-minutes of full outage
    actual_fleet_min_eq = (
        osc_window_min * (osc_avg_5xx_rps / plateau_avg_5xx_rps)
        + plateau_window_min * 1.0
        + longtail_window_min * (tail_avg_5xx_rps / plateau_avg_5xx_rps)
    )
    canary_fleet_min_eq = canary_cohort_frac * canary_halt_min
    blast_radius_reduction_x = actual_fleet_min_eq / canary_fleet_min_eq

    return {
        "model": "five_minute_oscillation",
        "primary_source_anchors": {
            "gen_period_min": gen_period_min,
            "core_outage_min_1120_to_1430": core_outage_min,
            "total_outage_min_1120_to_1706": total_outage_min,
        },
        "illustrative_inputs": {
            "rollout_duration_min_1105_to_1300": t_plateau_start,
            "osc_avg_5xx_rps": osc_avg_5xx_rps,
            "plateau_avg_5xx_rps": plateau_avg_5xx_rps,
            "tail_avg_5xx_rps": tail_avg_5xx_rps,
            "canary_stage1_frac": canary_cohort_frac,
            "canary_halt_min": canary_halt_min,
        },
        "results": {
            "oscillation_window_min": osc_window_min,
            "plateau_window_min": plateau_window_min,
            "longtail_window_min": longtail_window_min,
            "rollout_cycles_total": n_rollout_cycles,
            "active_osc_cycles": len(active_ts),
            "expected_bad_cycles_in_osc": round(expected_bad_cycles, 2),
            "expected_bad_fraction_in_osc_pct": round((expected_bad_cycles / len(active_ts)) * 100.0, 1),
            "expected_state_flips_in_osc": round(expected_flips, 2),
            "expected_rising_spikes_in_osc": round(expected_good_to_bad_peaks, 2),
            "max_single_step_flip_prob_pct": round(max_flip_prob * 100.0, 1),
            "prob_3_consecutive_bad_at_50pct": round(prob_3_bad_at_50 * 100.0, 2),
            "prob_3_consecutive_bad_at_90pct": round(prob_3_bad_at_90 * 100.0, 2),
            "est_osc_failed_reqs_billions": round(osc_failed_reqs / 1e9, 2),
            "est_plateau_failed_reqs_billions": round(plateau_failed_reqs / 1e9, 2),
            "est_tail_failed_reqs_billions": round(tail_failed_reqs / 1e9, 2),
            "est_total_failed_reqs_billions": round(total_failed_reqs / 1e9, 2),
            "actual_equivalent_full_outage_min": round(actual_fleet_min_eq, 2),
            "hmd_canary_equivalent_full_outage_min": round(canary_fleet_min_eq, 4),
            "hmd_blast_radius_reduction_x": round(blast_radius_reduction_x, 1),
            "sample_cycles": [cycle_probs[0], cycle_probs[5], cycle_probs[10], cycle_probs[15], cycle_probs[-1]],
        },
    }


def _erlang_c_wait_ratio(c: int, rho: float) -> tuple[float, float]:
    """Compute Erlang-C queueing probability P_Q and E[T]/E[S] for an M/M/c queue."""
    if rho >= 1.0:
        return 1.0, float("inf")
    a = c * rho
    # Sum_{k=0}^{c-1} a^k / k!
    term = 1.0
    s = 1.0
    for k in range(1, c):
        term *= a / k
        s += term
    last = term * (a / c) / (1.0 - rho)
    p_wait = last / (s + last)
    # E[W_q] / E[S] = p_wait / (c * (1 - rho))
    wq_over_s = p_wait / (c * (1.0 - rho))
    total_over_s = 1.0 + wq_over_s
    return p_wait, total_over_s


def model_panic_debug_cpu_amplification() -> dict[str, Any]:
    """Model 3: Uncaught panic + debug enrichment CPU spillover (M/M/c) & Dashboard login backlog."""
    # Part A: Edge proxy CPU amplification from debugging/observability error enrichment
    # Illustrative parameters anchored to Cloudflare's statement that debugging/observability
    # enriching uncaught errors consumed large amounts of CPU and raised CDN latency.
    cores = 16  # Illustrative CPU cores per FL2 worker pool slice
    base_cpu_util = 0.45  # Illustrative normal CPU utilization (45%)
    normal_req_cpu_ms = 0.20  # Illustrative normal request CPU time
    panic_debug_cpu_ms = 2.00  # Illustrative panic unwind + backtrace + debug enrichment CPU (10x)
    alpha_unsampled = panic_debug_cpu_ms / normal_req_cpu_ms  # 10.0x

    # With rate-limited/sampled backtrace capture (e.g., 1/1000 full enrich, minimal 1.05x avg)
    alpha_sampled = 1.05

    _, base_t_ratio = _erlang_c_wait_ratio(cores, base_cpu_util)

    sweep = []
    for err_pct in [0.01, 2.0, 5.0, 8.0, 10.0, 12.0, 13.0]:
        e = err_pct / 100.0
        rho_unsamp = base_cpu_util * ((1.0 - e) + e * alpha_unsampled)
        rho_samp = base_cpu_util * ((1.0 - e) + e * alpha_sampled)
        if rho_unsamp < 1.0:
            pw_u, tr_u = _erlang_c_wait_ratio(cores, rho_unsamp)
            lat_mult_u = tr_u / base_t_ratio
        else:
            pw_u, tr_u, lat_mult_u = 1.0, float("inf"), float("inf")
        pw_s, tr_s = _erlang_c_wait_ratio(cores, rho_samp)
        lat_mult_s = tr_s / base_t_ratio

        sweep.append(
            {
                "panic_rate_pct": err_pct,
                "unsampled_cpu_pct": round(rho_unsamp * 100.0, 2),
                "unsampled_p_queue_pct": round(pw_u * 100.0, 2),
                "unsampled_latency_vs_base_x": "SATURATED" if math.isinf(lat_mult_u) else round(lat_mult_u, 2),
                "sampled_cpu_pct": round(rho_samp * 100.0, 2),
                "sampled_latency_vs_base_x": round(lat_mult_s, 3),
            }
        )

    # Exact panic ratio that saturates 100% CPU: rho_0 * (1 + e * (alpha - 1)) = 1.0
    e_sat_unsampled = ((1.0 / base_cpu_util) - 1.0) / (alpha_unsampled - 1.0)

    # Part B: Dashboard second degradation window (14:40-15:30 UTC, 50 min) login backlog queue
    # Anchored to official postmortem: Turnstile blocked logins during ~11:20-14:30 (~190 min),
    # creating a login + retry surge at 14:40 until control-plane concurrency was scaled by 15:30.
    normal_login_rps = 100.0  # Illustrative steady-state dashboard login rate
    cp_capacity_base_rps = 160.0  # Illustrative normal control-plane login capacity (62.5% util)
    blocked_login_min = 190.0  # 11:20 to 14:30 UTC
    returning_user_frac = 0.25  # Illustrative 25% of blocked users still attempting login at 14:40
    retry_mult = 2.5  # Illustrative user/client retry factor when latency spikes
    backlog_attempts = normal_login_rps * (blocked_login_min * 60.0) * returning_user_frac * retry_mult

    # Drain time without scaling (excess capacity = 160 - 100 = 60 rps)
    excess_base_rps = cp_capacity_base_rps - normal_login_rps
    drain_base_min = (backlog_attempts / excess_base_rps) / 60.0

    # Drain time with 2.5x concurrency scale-up (400 rps -> excess 300 rps) after 10 min detection
    cp_capacity_scaled_rps = cp_capacity_base_rps * 2.5
    detect_scale_min = 10.0
    drained_during_detect = excess_base_rps * (detect_scale_min * 60.0)
    remaining_after_detect = max(0.0, backlog_attempts - drained_during_detect)
    excess_scaled_rps = cp_capacity_scaled_rps - normal_login_rps
    drain_after_scale_min = (remaining_after_detect / excess_scaled_rps) / 60.0
    total_scaled_drain_min = detect_scale_min + drain_after_scale_min

    return {
        "model": "panic_debug_cpu_amplification",
        "primary_source_anchors": {
            "dashboard_dip1_window_utc": "11:30-13:10",
            "dashboard_dip2_window_utc": "14:40-15:30",
            "dashboard_dip2_duration_min": 50,
        },
        "illustrative_inputs": {
            "cores": cores,
            "base_cpu_util": base_cpu_util,
            "normal_req_cpu_ms": normal_req_cpu_ms,
            "panic_debug_cpu_ms": panic_debug_cpu_ms,
            "alpha_unsampled_x": alpha_unsampled,
            "alpha_sampled_x": alpha_sampled,
            "normal_login_rps": normal_login_rps,
            "cp_capacity_base_rps": cp_capacity_base_rps,
            "cp_capacity_scaled_rps": cp_capacity_scaled_rps,
            "returning_user_frac": returning_user_frac,
            "retry_mult": retry_mult,
        },
        "results": {
            "cpu_saturation_panic_rate_pct": round(e_sat_unsampled * 100.0, 2),
            "cpu_latency_sweep": sweep,
            "dashboard_backlog_attempts": int(round(backlog_attempts)),
            "dashboard_drain_unscaled_min": round(drain_base_min, 1),
            "dashboard_drain_scaled_total_min": round(total_scaled_drain_min, 1),
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-05",
        "incident": "Cloudflare 2025-11-18 Bot Management Feature File Outage",
        "models": [
            model_feature_limit_overflow(),
            model_five_minute_oscillation(),
            model_panic_debug_cpu_amplification(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PM-05 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-05: Cloudflare 2025-11-18 Outage Quantitative Models ===\n")

    m1 = payload["models"][0]["results"]
    print("[Model 1] Feature File Row Doubling vs 200 Preallocation Cap")
    print(f"  Headroom at ~60 active features: {m1['headroom_ratio_at_60_x']}x (cap=200)")
    print(
        f"  Critical baseline rows to breach 200: 2x -> {m1['critical_rows_for_2x_breach']} rows, "
        f"3x -> {m1['critical_rows_for_3x_breach']} rows, 4x -> {m1['critical_rows_for_4x_breach']} rows"
    )
    for sc in m1["scenarios"]:
        flag = "PANIC" if sc["breaches_cap"] else "OK"
        print(
            f"    {sc['scenario']:26s}: {sc['base_rows']:3d} * {sc['multiplier_x']:.1f}x = {sc['after_rows']:3d} "
            f"(headroom={sc['headroom_ratio_x']:.2f}x, delta={sc['overflow_rows']:+4d}) -> {flag}"
        )
    print(
        f"  Memory trade-off (illustrative 64 B/slot, 64 workers/server): "
        f"cap=200 uses {m1['cap_200_per_thread_kib']} KiB/thread ({m1['cap_200_per_server_kib']} KiB/server); "
        f"raising to 512 adds only {m1['delta_mem_200_to_512_kib_per_server']} KiB/server\n"
    )

    m2 = payload["models"][1]["results"]
    print("[Model 2] 5-Minute Periodic Generator & Sawtooth Oscillation Under Gradual Rollout")
    print(
        f"  Windows: ramp-up=8 min (11:20-11:28) + oscillation={m2['oscillation_window_min']} min, "
        f"plateau={m2['plateau_window_min']} min, long-tail={m2['longtail_window_min']} min "
        f"(338 min customer-error + 8 min ramp-up = 346 min = 5 h 46 min)"
    )
    print(
        f"  Over {m2['active_osc_cycles']} active 5-min cycles (11:25-13:00): "
        f"E[bad]={m2['expected_bad_cycles_in_osc']} ({m2['expected_bad_fraction_in_osc_pct']}%), "
        f"E[flips]={m2['expected_state_flips_in_osc']}, E[rising spikes]={m2['expected_rising_spikes_in_osc']}"
    )
    print(
        f"  Max single-step flip prob (at p=50%): {m2['max_single_step_flip_prob_pct']}% | "
        f"P(3 consecutive bad): at p=50% -> {m2['prob_3_consecutive_bad_at_50pct']}%, at p=90% -> {m2['prob_3_consecutive_bad_at_90pct']}%"
    )
    print(
        f"  Illustrative failed HTTP requests (chart-calibrated): osc={m2['est_osc_failed_reqs_billions']}B + "
        f"plateau={m2['est_plateau_failed_reqs_billions']}B + tail={m2['est_tail_failed_reqs_billions']}B "
        f"= {m2['est_total_failed_reqs_billions']}B"
    )
    print(
        f"  Blast radius: actual={m2['actual_equivalent_full_outage_min']} fleet-min vs "
        f"HMD 1% canary halted in 2 min={m2['hmd_canary_equivalent_full_outage_min']} fleet-min "
        f"({m2['hmd_blast_radius_reduction_x']}x reduction)\n"
    )

    m3 = payload["models"][2]["results"]
    print("[Model 3] Uncaught Panic Debug CPU Spillover (M/M/16) & Dashboard Login Backlog")
    print(f"  Unsampled debug enrichment (10x CPU/panic) saturates 100% CPU at panic rate = {m3['cpu_saturation_panic_rate_pct']}%")
    for row in m3["cpu_latency_sweep"]:
        print(
            f"    panic={row['panic_rate_pct']:5.2f}% | unsampled: cpu={row['unsampled_cpu_pct']:6.2f}%, "
            f"P(Q)={row['unsampled_p_queue_pct']:6.2f}%, lat={str(row['unsampled_latency_vs_base_x']):>9s}x | "
            f"sampled: cpu={row['sampled_cpu_pct']:5.2f}%, lat={row['sampled_latency_vs_base_x']}x"
        )
    print(
        f"  Dashboard 14:40-15:30 login backlog (illustrative): {m3['dashboard_backlog_attempts']:,} attempts | "
        f"unscaled drain={m3['dashboard_drain_unscaled_min']} min vs 2.5x scaled drain={m3['dashboard_drain_scaled_total_min']} min"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
