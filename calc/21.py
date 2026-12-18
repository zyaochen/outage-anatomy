#!/usr/bin/env python3
"""Quantitative verification models for PM-21 (OpenAI 2024-12-11 K8s Telemetry & CoreDNS Outage).

Pure Python 3 standard library. Supports direct execution and `--json` output.

Grounded facts from OpenAI official postmortem (https://status.openai.com/incidents/ctrsv3lwd797):
- Core outage window: 2024-12-11 23:16 UTC to 2024-12-12 03:38 UTC (4 h 22 min = 262 min).
- Change merged: 22:23 UTC; full rollout window: 22:51-23:20 UTC (29 min; main push ~23:12 UTC).
- Alert fired: 23:13 UTC; initial customer impact: 23:16 UTC; traffic drain start: 23:27 UTC.
- Peak impact: 23:40 UTC (20 min after 23:20 UTC rollout end, matching ~20 min DNS cache window).
- First large cluster recovered: 00:36 UTC (80 min after initial impact).
- Substantial recovery: API 01:36 UTC, ChatGPT 01:45 UTC; full recovery: ChatGPT/Sora 03:01 UTC, all API 03:38 UTC.

All cluster-internal sizing numbers (node count, pods/node, object size, APF seats) are explicitly
marked as illustrative (示意参数) because OpenAI did not publish raw internal cluster specs.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_1_quadratic_api_amplification() -> dict[str, Any]:
    """Model 1: Staging (50 nodes) vs Production (5,000 nodes) O(N^2) API Server serialization & memory."""
    pods_per_node = 40  # illustrative: pods + endpoint/lease objects per node
    obj_size_kib = 4.0  # illustrative: serialized JSON/object size per Pod/Endpoint
    poll_window_s = 30.0  # illustrative: bursty LIST / Watch-reconnect window
    api_replicas = 12  # illustrative: large prod cluster API Server replicas
    api_ser_cap_gib_s = 1.5  # illustrative: sustainable serialization throughput per API Server
    api_ram_gib = 64.0  # illustrative: RAM limit per API Server replica
    go_alloc_factor = 3.0  # illustrative: Go JSON/struct decode+encode heap amplification
    inflight_per_api = 200  # illustrative: concurrent LIST requests per API server under storm

    node_scales = [50, 200, 500, 1000, 2500, 5000]
    rows: list[dict[str, Any]] = []

    base_total_mib = None
    for n in node_scales:
        total_objs = n * pods_per_node
        single_resp_mib = (total_objs * obj_size_kib) / 1024.0
        fleet_cycle_mib = n * single_resp_mib
        fleet_cycle_gib = fleet_cycle_mib / 1024.0
        bw_gib_s = fleet_cycle_gib / poll_window_s
        bw_gbps = bw_gib_s * 8.0 * (1024.0**3) / 1e9

        if base_total_mib is None:
            base_total_mib = fleet_cycle_mib
        amp_vs_staging = fleet_cycle_mib / base_total_mib

        # Cluster API capacity (assume staging has 3 replicas, prod scales up to 12)
        replicas = 3 if n <= 200 else (6 if n <= 1000 else api_replicas)
        cluster_cap_gib_s = replicas * api_ser_cap_gib_s
        overload_ratio = bw_gib_s / cluster_cap_gib_s

        # In-flight heap demand per API server if burst hits simultaneously
        effective_conc = min(inflight_per_api, max(1.0, n / replicas))
        heap_per_api_gib = (effective_conc * single_resp_mib * go_alloc_factor) / 1024.0
        ram_utilization = heap_per_api_gib / api_ram_gib

        rows.append(
            {
                "nodes": n,
                "objects": total_objs,
                "single_list_mib": round(single_resp_mib, 2),
                "fleet_cycle_gib": round(fleet_cycle_gib, 2),
                "agg_bw_gib_s": round(bw_gib_s, 3),
                "agg_bw_gbps": round(bw_gbps, 2),
                "amp_vs_staging": round(amp_vs_staging, 1),
                "api_replicas": replicas,
                "cluster_cap_gib_s": round(cluster_cap_gib_s, 1),
                "overload_ratio": round(overload_ratio, 2),
                "peak_heap_per_api_gib": round(heap_per_api_gib, 2),
                "ram_ratio_vs_64gib": round(ram_utilization, 2),
            }
        )

    # Critical node threshold where O(N^2) bandwidth exceeds 12-replica cluster capacity (18.0 GiB/s)
    # (N^2 * pods_per_node * obj_size_kib / 1024^2) / poll_window_s = api_replicas * api_ser_cap_gib_s
    cap_total_gib_s = api_replicas * api_ser_cap_gib_s
    coeff_gib_per_n2 = (pods_per_node * obj_size_kib) / (1024.0 * 1024.0)
    n_crit_bw = math.sqrt((cap_total_gib_s * poll_window_s) / coeff_gib_per_n2)

    # Critical node threshold under H_api(N) = min(c_conc, N/A) * S(N) * alpha = R_api
    # Piecewise exact solution:
    # - Unstaturated concurrency (N/A < c_conc): N = sqrt(A * R_api / (alpha * coeff))
    # - Saturated concurrency (N/A >= c_conc):   N = R_api / (c_conc * alpha * coeff)
    def _solve_n_crit_ram(replicas: int) -> float:
        n_unsat = math.sqrt((replicas * api_ram_gib) / (go_alloc_factor * coeff_gib_per_n2))
        if n_unsat / replicas < inflight_per_api:
            return n_unsat
        return api_ram_gib / (inflight_per_api * coeff_gib_per_n2 * go_alloc_factor)

    n_crit_ram_6api = _solve_n_crit_ram(6)
    n_crit_ram_12api = _solve_n_crit_ram(api_replicas)
    n_crit_ram_sat200 = api_ram_gib / (inflight_per_api * coeff_gib_per_n2 * go_alloc_factor)

    return {
        "model": "M1_O_N2_API_Amplification",
        "illustrative_assumptions": {
            "pods_per_node": pods_per_node,
            "obj_size_kib": obj_size_kib,
            "poll_window_s": poll_window_s,
            "prod_api_replicas": api_replicas,
            "api_ser_cap_gib_s": api_ser_cap_gib_s,
            "api_ram_gib": api_ram_gib,
            "go_alloc_factor": go_alloc_factor,
            "inflight_per_api": inflight_per_api,
        },
        "staging_vs_prod_amp": rows[-1]["amp_vs_staging"],
        "n_crit_bandwidth_12api": round(n_crit_bw, 0),
        "n_crit_ram_64gib_6api": round(n_crit_ram_6api, 0),
        "n_crit_ram_64gib_12api": round(n_crit_ram_12api, 0),
        "n_crit_ram_64gib_saturated_200conc": round(n_crit_ram_sat200, 0),
        "scale_table": rows,
    }


def model_2_dns_cache_masking_race() -> dict[str, Any]:
    """Model 2: 20-min NodeLocal DNS cache masking window vs 29-min rollout speed."""
    # Exact official UTC anchors (in minutes from 22:51 UTC rollout start)
    t_rollout_min = 29.0  # 22:51 -> 23:20 UTC
    t_main_push_min = 21.0  # 23:12 UTC
    t_alert_min = 22.0  # 23:13 UTC
    t_initial_impact_min = 25.0  # 23:16 UTC
    t_peak_impact_min = 49.0  # 23:40 UTC
    t_dns_mask_min = 20.0  # ~20 min node-level DNS cache masking window
    fleet_clusters = 200  # illustrative: "hundreds of Kubernetes clusters"

    # Under uniform rollout over 29 minutes:
    # Fraction poisoned at time t = min(1, t / t_rollout_min)
    # Fraction whose 20-min DNS cache has expired at time t = clamp((t - t_dns_mask_min) / t_rollout_min, 0, 1)
    checkpoints = [
        ("22:51 UTC (T+0 min: rollout start)", 0.0),
        ("23:01 UTC (T+10 min: mid-rollout, still masked)", 10.0),
        ("23:11 UTC (T+20 min: earliest DNS cache expires)", 20.0),
        ("23:13 UTC (T+22 min: first alert triggers)", t_alert_min),
        ("23:16 UTC (T+25 min: initial customer impact)", t_initial_impact_min),
        ("23:20 UTC (T+29 min: rollout 100% complete)", t_rollout_min),
        ("23:32 UTC (T+41 min: main push + 20 min cliff)", t_main_push_min + t_dns_mask_min),
        ("23:40 UTC (T+49 min: peak customer impact)", t_peak_impact_min),
    ]

    timeline_points: list[dict[str, Any]] = []
    for label, t in checkpoints:
        poisoned_frac = min(1.0, max(0.0, t / t_rollout_min))
        dns_expired_frac = min(1.0, max(0.0, (t - t_dns_mask_min) / t_rollout_min))
        masked_gap_frac = max(0.0, poisoned_frac - dns_expired_frac)
        timeline_points.append(
            {
                "checkpoint": label,
                "t_min": t,
                "poisoned_pct": round(poisoned_frac * 100.0, 2),
                "poisoned_clusters": round(poisoned_frac * fleet_clusters),
                "dns_expired_pct": round(dns_expired_frac * 100.0, 2),
                "dns_expired_clusters": round(dns_expired_frac * fleet_clusters),
                "hidden_poisoned_pct": round(masked_gap_frac * 100.0, 2),
            }
        )

    # Compare rollout strategies
    strategies = [
        {
            "strategy": "S0_actual_29min_unbuffered",
            "rollout_window_min": 29.0,
            "canary_pct": 100.0,
            "soak_min": 0.0,
            "signal_type": "Lagging DNS/customer error (20+ min mask)",
            "detect_time_min": 22.0,
            "blast_radius_pct": 100.0,
            "impacted_clusters_of_200": 200,
            "customer_dns_cliff_triggered": True,
        },
        {
            "strategy": "S1_slow_linear_120min_no_cp_gate",
            "rollout_window_min": 120.0,
            "canary_pct": 100.0,
            "soak_min": 0.0,
            "signal_type": "Lagging DNS/customer error (20+2 min)",
            "detect_time_min": 22.0,
            "blast_radius_pct": round((22.0 / 120.0) * 100.0, 2),
            "impacted_clusters_of_200": round(200 * 22.0 / 120.0),
            "customer_dns_cliff_triggered": True,
        },
        {
            "strategy": "S2_wave_canary_2pct_30min_soak",
            "rollout_window_min": 30.0,
            "canary_pct": 2.0,
            "soak_min": 30.0,
            "signal_type": "Soak > 1.5x DNS TTL (30 min > 20 min)",
            "detect_time_min": 22.0,
            "blast_radius_pct": 2.0,
            "impacted_clusters_of_200": 4,
            "customer_dns_cliff_triggered": True,
        },
        {
            "strategy": "S3_canary_1pct_leading_cp_gate",
            "rollout_window_min": 30.0,
            "canary_pct": 1.0,
            "soak_min": 30.0,
            "signal_type": "Leading CP metric (API 429/p99 + CoreDNS watch lag)",
            "detect_time_min": 2.0,
            "blast_radius_pct": 1.0,
            "impacted_clusters_of_200": 2,
            "customer_dns_cliff_triggered": False,
        },
    ]

    return {
        "model": "M2_DNS_Cache_Masking_vs_Rollout_Speed",
        "official_constants": {
            "rollout_window_min": t_rollout_min,
            "dns_mask_window_min": t_dns_mask_min,
            "alert_after_rollout_start_min": t_alert_min,
            "peak_after_rollout_end_min": t_peak_impact_min - t_rollout_min,
            "illustrative_fleet_clusters": fleet_clusters,
        },
        "blind_ratio_at_alert_pct": round((t_alert_min / t_rollout_min) * 100.0, 2),
        "blind_ratio_at_impact_pct": round((t_initial_impact_min / t_rollout_min) * 100.0, 2),
        "timeline_points": timeline_points,
        "strategies": strategies,
    }


def model_3_apf_and_breakglass_rollback() -> dict[str, Any]:
    """Model 3: APF quota isolation + Break-Glass exempt seats on admin rollback latency."""
    total_seats = 600  # illustrative: standard K8s max-requests-inflight (400+200)
    storm_req_s = 2400.0  # illustrative: storm LIST arrival rate per API server
    storm_svc_s = 4.0  # illustrative: heavy LIST mean service time under contention
    storm_offered_conc = storm_req_s * storm_svc_s  # 9,600 offered concurrency

    admin_steps = 12  # illustrative: API calls to inspect, patch/delete DaemonSet, verify
    admin_svc_s = 0.08  # illustrative: normal mutating API call service time (80 ms)
    client_timeout_s = 30.0  # illustrative: kubectl/controller request timeout

    # Scenario A: No APF isolation (shared FIFO/random pool of 600 seats flooded by 9,600 offered load)
    # Offered load is 16x capacity -> queue saturation, 429/504 and OOM restart cycles.
    # Probability a single admin call wins an open seat within timeout window under 16x storm
    # and periodic API Server OOM restarts (effective admission share ~ 1 / (1 + storm_offered_conc/total_seats)
    # reduced further by OOM crash-loop duty cycle 0.25):
    oversub_ratio = storm_offered_conc / total_seats  # 16.0x
    p_single_step_a = (1.0 / (1.0 + oversub_ratio)) * 0.25  # ~0.0147
    p_all_12_steps_no_retry_a = p_single_step_a**admin_steps
    # Expected time per step if retrying every 30s timeout until success (geometric mean tries = 1/p):
    exp_tries_per_step_a = 1.0 / p_single_step_a
    exp_api_only_rollback_min_a = (admin_steps * exp_tries_per_step_a * client_timeout_s) / 60.0
    # In reality, OpenAI had to bypass API lockout via 3-way out-of-band rescue:
    # 23:16 UTC (initial impact) -> 00:36 UTC (first large cluster recovered) = 80 min.
    actual_first_cluster_recovery_min = 80.0

    # Scenario B: Standard APF Isolation (Telemetry restricted to workload-low 10% = 60 seats;
    # Admin/control operations mapped to workload-high 25% = 150 seats + leader-election)
    apf_telemetry_seats = int(total_seats * 0.10)  # 60 seats
    apf_admin_seats = int(total_seats * 0.25)  # 150 seats
    apf_telemetry_reject_pct = (1.0 - (apf_telemetry_seats / storm_offered_conc)) * 100.0
    # Even under heavy CPU overhead from fast-rejecting 429s (2.5x latency inflation on admin calls):
    admin_svc_s_b = admin_svc_s * 2.5  # 0.20 s
    rollback_api_s_b = admin_steps * admin_svc_s_b  # 2.4 s
    # Including human/automation trigger + pod termination + CoreDNS re-sync (~4.0 min illustrative):
    first_cluster_recovery_min_b = 4.0

    # Scenario C: Dedicated Break-Glass `exempt` PriorityLevel + Isolated Admin API Server Pool
    # `exempt` bypasses APF queues completely; isolated admin API Server pool shares no heap with node CIDRs.
    admin_svc_s_c = admin_svc_s * 1.1  # 0.088 s (only etcd read/write mild contention)
    rollback_api_s_c = admin_steps * admin_svc_s_c  # 1.06 s
    # Including automated circuit-breaker/break-glass execution + DaemonSet rollback (~2.0 min illustrative):
    first_cluster_recovery_min_c = 2.0

    return {
        "model": "M3_APF_and_BreakGlass_Rollback",
        "illustrative_assumptions": {
            "total_apf_seats": total_seats,
            "storm_req_s": storm_req_s,
            "storm_svc_s": storm_svc_s,
            "storm_offered_concurrency": storm_offered_conc,
            "oversubscription_ratio": round(oversub_ratio, 2),
            "admin_rollback_api_calls": admin_steps,
            "baseline_admin_call_s": admin_svc_s,
            "client_timeout_s": client_timeout_s,
        },
        "scenarios": [
            {
                "name": "A_No_APF_Shared_Pool_SelfLockout",
                "telemetry_seats": total_seats,
                "admin_reserved_seats": 0,
                "single_call_success_prob": round(p_single_step_a, 4),
                "all_12_calls_first_try_prob": f"{p_all_12_steps_no_retry_a:.2e}",
                "expected_api_only_rollback_min": round(exp_api_only_rollback_min_a, 1),
                "observed_oob_first_cluster_recovery_min": actual_first_cluster_recovery_min,
                "compression_vs_actual": "1.0x (baseline)",
            },
            {
                "name": "B_APF_Quota_Isolation_10pct_Telemetry",
                "telemetry_seats": apf_telemetry_seats,
                "admin_reserved_seats": apf_admin_seats,
                "telemetry_fast_429_reject_pct": round(apf_telemetry_reject_pct, 2),
                "admin_12_calls_api_time_s": round(rollback_api_s_b, 2),
                "estimated_first_cluster_recovery_min": first_cluster_recovery_min_b,
                "compression_vs_actual": f"{actual_first_cluster_recovery_min / first_cluster_recovery_min_b:.1f}x faster",
            },
            {
                "name": "C_BreakGlass_Exempt_Plus_Isolated_Admin_API",
                "telemetry_seats": apf_telemetry_seats,
                "admin_reserved_seats": "exempt (unbounded) + dedicated admin API pool",
                "telemetry_fast_429_reject_pct": round(apf_telemetry_reject_pct, 2),
                "admin_12_calls_api_time_s": round(rollback_api_s_c, 2),
                "estimated_first_cluster_recovery_min": first_cluster_recovery_min_c,
                "compression_vs_actual": f"{actual_first_cluster_recovery_min / first_cluster_recovery_min_c:.1f}x faster",
            },
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-21 OpenAI 2024 K8s Telemetry Outage Quantitative Models")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    results = {
        "case": "PM-21 OpenAI 2024-12-11 Kubernetes Telemetry & CoreDNS Outage",
        "official_duration_min": 262,
        "model_1": model_1_quadratic_api_amplification(),
        "model_2": model_2_dns_cache_masking_race(),
        "model_3": model_3_apf_and_breakglass_rollback(),
    }

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return

    print("=== PM-21 Quantitative Verification (OpenAI 2024-12-11 K8s Telemetry Outage) ===\n")

    m1 = results["model_1"]
    print("[Model 1] Staging (50 nodes) vs Prod (5,000 nodes) O(N^2) API Serialization & Memory (示意参数)")
    print(
        f"  Amplification (5,000 vs 50 nodes): {m1['staging_vs_prod_amp']:,.1f}x | "
        f"N_crit (12-API 18 GiB/s BW): {m1['n_crit_bandwidth_12api']:.0f} nodes | "
        f"N_crit (64 GiB RAM: A=6 -> {m1['n_crit_ram_64gib_6api']:.0f}, "
        f"A=12 -> {m1['n_crit_ram_64gib_12api']:.0f}, sat-200conc -> {m1['n_crit_ram_64gib_saturated_200conc']:.0f} nodes)"
    )
    print(
        f"  {'Nodes':>6} | {'Objects':>8} | {'1xLIST(MiB)':>11} | {'Cycle(GiB)':>10} | "
        f"{'BW(GiB/s)':>9} | {'Amp':>8} | {'Overload':>8} | {'Heap/API(GiB)':>13}"
    )
    for r in m1["scale_table"]:
        print(
            f"  {r['nodes']:>6} | {r['objects']:>8} | {r['single_list_mib']:>11.2f} | "
            f"{r['fleet_cycle_gib']:>10.2f} | {r['agg_bw_gib_s']:>9.3f} | "
            f"{r['amp_vs_staging']:>7.1f}x | {r['overload_ratio']:>7.2f}x | "
            f"{r['peak_heap_per_api_gib']:>13.2f}"
        )

    print("\n[Model 2] 20-min NodeLocal DNS Cache Masking Window vs 29-min Global Rollout")
    m2 = results["model_2"]
    print(
        f"  Poisoned at alert (23:13 UTC, T+22m): {m2['blind_ratio_at_alert_pct']:.2f}% | "
        f"Poisoned at initial impact (23:16 UTC, T+25m): {m2['blind_ratio_at_impact_pct']:.2f}% | "
        f"Peak (23:40) - Rollout end (23:20) = {m2['official_constants']['peak_after_rollout_end_min']:.0f} min"
    )
    for p in m2["timeline_points"]:
        print(
            f"  {p['checkpoint']:<46} | Poisoned: {p['poisoned_pct']:>6.2f}% ({p['poisoned_clusters']:>3}/200) | "
            f"DNS Expired: {p['dns_expired_pct']:>6.2f}% | Masked Gap: {p['hidden_poisoned_pct']:>6.2f}%"
        )
    print("  Strategy comparison:")
    for s in m2["strategies"]:
        print(
            f"    - {s['strategy']:<34}: detect={s['detect_time_min']:>4.1f}m, "
            f"blast={s['blast_radius_pct']:>6.2f}% ({s['impacted_clusters_of_200']:>3}/200 clusters), "
            f"DNS cliff={s['customer_dns_cliff_triggered']}"
        )

    print("\n[Model 3] APF Quota Isolation + Break-Glass Exempt Seats vs Unbounded Contention (示意参数)")
    m3 = results["model_3"]
    ass = m3["illustrative_assumptions"]
    print(
        f"  Pool={ass['total_apf_seats']} seats, Storm offered concurrency={ass['storm_offered_concurrency']:,.0f} "
        f"({ass['oversubscription_ratio']}x oversubscribed), Admin sequence={ass['admin_rollback_api_calls']} API calls"
    )
    for sc in m3["scenarios"]:
        print(f"  - {sc['name']}:")
        for k, v in sc.items():
            if k != "name":
                print(f"      {k}: {v}")


if __name__ == "__main__":
    main()
