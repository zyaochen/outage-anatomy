#!/usr/bin/env python3
"""Quantitative verification models for PM-07 (AWS Kinesis 2020-11-25 US-EAST-1 Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors (https://aws.amazon.com/message/11201/):
- Routine front-end capacity addition: 2020-11-25 10:44–11:47 UTC (02:44–03:47 PST).
- Up to 1 hour for existing front-end servers to discover new peers and create OS threads.
- First alarms fired at 13:15 UTC (05:15 PST); Kinesis fully recovered at 2020-11-26 06:23 UTC
  (22:23 PST) -> 1,028 min (17 h 8 min).
- Root cause narrowed to full-fleet restart at 15:51 UTC (07:51 PST); confirmed OS thread limit
  at 17:39 UTC (09:39 PST); first restarted batch took traffic at 18:07 UTC (10:07 PST).
- Front-end fleet has "many thousands of servers", restored at "a few hundred per hour".
- Cascading dependents: CloudWatch (13:15–06:31 UTC, 17 h 16 min), Cognito (major spike 15:01,
  normal 22:18 UTC), Lambda (14:15–18:36 UTC, 4 h 21 min), EventBridge/ECS/EKS (13:15–00:15 UTC,
  11 h 0 min), AutoScaling reactive policies (13:15–01:47 UTC, 12 h 32 min).

Parameters not disclosed in primary postmortems are explicitly marked as illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_full_mesh_thread_cliff() -> dict[str, Any]:
    """Model 1: Full-mesh O(N) per-host / O(N^2) fleet-wide thread growth & OS limit cliff."""
    # Linux kernel default reference thresholds (x86_64)
    # Classic Linux pid_max default is 32,768; RLIMIT_NPROC / threads-max can also bind.
    # Kernel initializes threads-max so task structures occupy <= 1/8 of RAM (16 KiB stack).
    thread_struct_bytes = 16 * 1024  # Illustrative 16 KiB kernel stack per task on x86_64
    kernel_ram_gib_cases = [16, 32, 64]
    threads_max_by_ram = {
        f"{gib}GiB": int((gib * (1024 ** 3)) // (8 * thread_struct_bytes))
        for gib in kernel_ram_gib_cases
    }

    # Illustrative Kinesis front-end fleet calibrated to "many thousands of servers"
    # and a "relatively small addition of capacity" crossing the OS thread ceiling.
    os_thread_limit = 32768  # Classic Linux pid_max / RLIMIT_NPROC default ceiling
    t_base = 800  # Illustrative baseline threads (HTTP/TLS, GC, DynamoDB, membership, workers)
    k_per_peer = 4  # Illustrative OS threads per peer front-end server (send/recv/ctrl/hb)

    n_crit = (os_thread_limit - t_base) // k_per_peer + 1  # Max N before exceeding limit: 7,993
    n_before = 7850  # Illustrative pre-incident fleet size ("many thousands of servers")
    delta_n = 250  # Illustrative small routine capacity addition (+3.18%)
    n_after = n_before + delta_n  # 8,100 servers

    t_host_before = t_base + k_per_peer * (n_before - 1)
    t_host_after = t_base + k_per_peer * (n_after - 1)
    headroom_threads_before = os_thread_limit - t_host_before
    headroom_servers_before = headroom_threads_before // k_per_peer
    overflow_threads_after = t_host_after - os_thread_limit

    t_fleet_before = n_before * t_host_before
    t_fleet_after = n_after * t_host_after
    peer_threads_fleet_before = n_before * k_per_peer * (n_before - 1)
    peer_threads_fleet_after = n_after * k_per_peer * (n_after - 1)

    # Quadratic fleet growth table from N=1,000 to N=8,100
    growth_curve = []
    for n in [1000, 2000, 4000, 6000, 7850, 7993, 8100]:
        th = t_base + k_per_peer * (n - 1)
        tf_peer = n * k_per_peer * (n - 1)
        growth_curve.append(
            {
                "fleet_size_n": n,
                "threads_per_host": th,
                "util_pct_of_32768": round((th / os_thread_limit) * 100.0, 2),
                "fleet_peer_threads_millions": round(tf_peer / 1e6, 2),
                "exceeds_limit": th > os_thread_limit,
            }
        )

    # Sensitivity of critical fleet size N_crit across k and OS limits
    sensitivity = []
    for limit in [32768, 65536]:
        for k in [2, 4, 6]:
            nc = (limit - t_base) // k + 1
            sensitivity.append(
                {
                    "os_limit": limit,
                    "threads_per_peer_k": k,
                    "n_crit_servers": nc,
                }
            )

    return {
        "model": "full_mesh_thread_cliff",
        "primary_source_anchors": {
            "peer_discovery_lag_max_min": 60,
            "fleet_scale_phrase": "many thousands of servers",
            "trigger_phrase": "relatively small addition of capacity",
            "linux_default_pid_max_x86_64": 32768,
            "linux_threads_max_ram_fraction": "1/8 of RAM pages",
        },
        "illustrative_inputs": {
            "os_thread_limit": os_thread_limit,
            "t_base": t_base,
            "k_per_peer": k_per_peer,
            "n_before": n_before,
            "delta_n": delta_n,
            "n_after": n_after,
        },
        "results": {
            "threads_max_by_ram": threads_max_by_ram,
            "n_crit_servers": n_crit,
            "capacity_addition_pct": round((delta_n / n_before) * 100.0, 2),
            "t_host_before": t_host_before,
            "t_host_before_util_pct": round((t_host_before / os_thread_limit) * 100.0, 2),
            "headroom_threads_before": headroom_threads_before,
            "headroom_servers_before": headroom_servers_before,
            "t_host_after": t_host_after,
            "t_host_after_util_pct": round((t_host_after / os_thread_limit) * 100.0, 2),
            "overflow_threads_after": overflow_threads_after,
            "t_fleet_before_millions": round(t_fleet_before / 1e6, 2),
            "t_fleet_after_millions": round(t_fleet_after / 1e6, 2),
            "peer_threads_fleet_before_millions": round(peer_threads_fleet_before / 1e6, 2),
            "peer_threads_fleet_after_millions": round(peer_threads_fleet_after / 1e6, 2),
            "quadratic_ratio_8100_vs_1000_x": round(
                (8100 * 8099) / (1000 * 999), 2
            ),
            "growth_curve": growth_curve,
            "sensitivity": sensitivity,
        },
    }


def model_cellularization_comparison() -> dict[str, Any]:
    """Model 2: Thread reduction & blast-radius comparison across AWS mitigations."""
    os_thread_limit = 32768
    n_total = 8100  # Illustrative post-addition equivalent compute fleet
    k_per_peer = 4
    t_base = 800

    baseline_host = t_base + k_per_peer * (n_total - 1)
    baseline_fleet_peer = n_total * k_per_peer * (n_total - 1)

    scenarios = []

    def add_scenario(
        name: str,
        fleet_n: int,
        cells: int,
        host_threads: int,
        fleet_peer_threads: int,
        scaling_order: str,
    ) -> None:
        scenarios.append(
            {
                "name": name,
                "total_servers": fleet_n,
                "cells": cells,
                "servers_per_cell": math.ceil(fleet_n / cells),
                "threads_per_host": host_threads,
                "util_pct_of_32768": round((host_threads / os_thread_limit) * 100.0, 2),
                "host_thread_reduction_pct": round(
                    ((baseline_host - host_threads) / baseline_host) * 100.0, 2
                ),
                "fleet_peer_threads_millions": round(fleet_peer_threads / 1e6, 2),
                "fleet_peer_reduction_pct": round(
                    ((baseline_fleet_peer - fleet_peer_threads) / baseline_fleet_peer) * 100.0, 2
                ),
                "single_fault_blast_radius_pct": round(100.0 / cells, 2),
                "scaling_order": scaling_order,
            }
        )

    # 0. Baseline monolithic full-mesh front-end fleet
    add_scenario(
        "monolithic_full_mesh_baseline",
        n_total,
        1,
        baseline_host,
        baseline_fleet_peer,
        "O(N) per host / O(N^2) fleet",
    )

    # 1. Short-term AWS fix: 2x larger CPU/RAM instances (half server count, slightly higher base threads)
    n_2x = math.ceil(n_total / 2)
    t_base_2x = 1000
    h_2x = t_base_2x + k_per_peer * (n_2x - 1)
    add_scenario(
        "vertical_scale_2x_instances",
        n_2x,
        1,
        h_2x,
        n_2x * k_per_peer * (n_2x - 1),
        "O(N/2) per host / O(N^2/4) fleet",
    )

    # 2. Short-term AWS fix: 4x larger CPU/RAM instances
    n_4x = math.ceil(n_total / 4)
    t_base_4x = 1200
    h_4x = t_base_4x + k_per_peer * (n_4x - 1)
    add_scenario(
        "vertical_scale_4x_instances",
        n_4x,
        1,
        h_4x,
        n_4x * k_per_peer * (n_4x - 1),
        "O(N/4) per host / O(N^2/16) fleet",
    )

    # 3. Medium-term AWS fix: Cellularization into C=16 bounded cells
    for c in [16, 32]:
        n_cell = math.ceil(n_total / c)
        h_cell = t_base + k_per_peer * (n_cell - 1)
        fp_cell = c * n_cell * k_per_peer * (n_cell - 1)
        add_scenario(
            f"cellularized_{c}_cells",
            n_total,
            c,
            h_cell,
            fp_cell,
            f"O(N/{c}) bounded per cell",
        )

    # 4. Dedicated shard-map cache tier / O(log N) SWIM gossip (fixed small pool P=16)
    pool_p = 16
    h_ded = t_base + k_per_peer * pool_p
    fp_ded = n_total * k_per_peer * pool_p
    add_scenario(
        "dedicated_cache_tier_plus_32_cells",
        n_total,
        32,
        h_ded,
        fp_ded,
        "O(1) per host / O(N) fleet",
    )

    return {
        "model": "cellularization_comparison",
        "illustrative_inputs": {
            "baseline_fleet_n": n_total,
            "k_per_peer": k_per_peer,
            "t_base": t_base,
            "os_thread_limit": os_thread_limit,
            "dedicated_cache_pool_p": pool_p,
        },
        "results": {
            "scenarios": scenarios,
        },
    }


def model_cascade_and_recovery_mttr() -> dict[str, Any]:
    """Model 3: Official UTC timeline durations, cold-restart pacing & CloudWatch-blind MTTR drag."""
    # Primary-source exact durations from https://aws.amazon.com/message/11201/
    # All PST (UTC-8) converted to UTC on 2020-11-25 / 2020-11-26.
    exact_durations_min = {
        "capacity_addition_1044_1147": 63,
        "discovery_to_first_alarm_1147_1315": 88,
        "alarm_to_restart_decision_1315_1551": 156,
        "decision_to_root_cause_confirmed_1551_1739": 108,
        "total_diagnosis_and_scale_down_1315_1739": 264,
        "confirmed_to_first_batch_online_1739_1807": 28,
        "controlled_fleet_restart_1807_0623": 736,
        "kinesis_total_outage_1315_0623": 1028,
        "cloudwatch_total_outage_1315_0631": 1036,
        "cognito_outage_from_start_1315_2218": 543,
        "cognito_severe_to_normal_1501_2218": 437,
        "lambda_memory_contention_1415_1836": 261,
        "eventbridge_ecs_eks_1315_0015": 660,
        "autoscaling_reactive_delay_1315_0147": 752,
    }

    # Cold restart pacing math
    # AWS: "many thousands of servers", "a few hundred per hour" over 736 min (12.267 h)
    restart_hours = exact_durations_min["controlled_fleet_restart_1807_0623"] / 60.0
    fleet_cases_restart = []
    for n_fleet in [4000, 6000, 7850]:
        rate_per_hour = n_fleet / restart_hours
        fleet_cases_restart.append(
            {
                "fleet_size": n_fleet,
                "implied_servers_per_hour": round(rate_per_hour, 1),
                "wrong_hypothesis_doubled_restart_min": exact_durations_min[
                    "controlled_fleet_restart_1807_0623"
                ]
                * 2,
                "wrong_hypothesis_total_outage_min": exact_durations_min[
                    "kinesis_total_outage_1315_0623"
                ]
                + exact_durations_min["controlled_fleet_restart_1807_0623"],
            }
        )

    # Counterfactual MTTR decomposition: impact of CloudWatch blindness + noisy symptoms + slow cold start
    # Observed (anchored to official timestamps): 264 min diagnose/remove + 28 min prep + 736 min restart = 1,028 min
    observed_mttr = {
        "detect_and_blind_triage_min": 264,  # 13:15 -> 17:39 UTC (CloudWatch degraded + noisy errors)
        "config_prep_and_first_wave_min": 28,  # 17:39 -> 18:07 UTC
        "controlled_cold_restart_min": 736,  # 18:07 -> 06:23 UTC
    }
    observed_total = sum(observed_mttr.values())

    # Counterfactual A: Independent meta-monitoring + OS thread utilization alarm (cuts triage blindness only)
    # Still monolithic fleet, still slow cold restart (736 min)
    cf_meta_mon = {
        "detect_and_independent_triage_min": 45,  # Illustrative: thread alarm + independent metrics
        "scale_down_and_first_wave_min": 65,  # Illustrative: remove 250 servers + bootstrap prep
        "controlled_cold_restart_min": 736,  # Same monolithic cold-start bottleneck
    }
    cf_meta_mon_total = sum(cf_meta_mon.values())

    # Counterfactual B: Independent meta-monitoring + Dedicated shard-map cache tier (fast cold start ~1,500/h for 7,850)
    fast_restart_min = round((7850 / 1500.0) * 60.0)  # 314 min
    cf_fast_cold = {
        "detect_and_independent_triage_min": 45,
        "scale_down_and_first_wave_min": 45,
        "fast_cold_restart_min": fast_restart_min,
    }
    cf_fast_cold_total = sum(cf_fast_cold.values())

    # Counterfactual C: 16-cell cellularized fleet + independent meta-monitoring (only 1 cell of 507 servers hit!)
    cell_restart_min = round((507 / 400.0) * 60.0)  # 76 min even at conservative 400/h rate
    cf_cell_16 = {
        "detect_and_independent_triage_min": 20,  # Illustrative: canary cell alarm fires immediately
        "scale_down_and_first_wave_min": 20,
        "single_cell_restart_min": cell_restart_min,
    }
    cf_cell_16_total = sum(cf_cell_16.values())

    # Serial dependency availability vs statically stable decoupling (illustrative 24h incident window)
    # During the 17.13 h incident window, illustrative effective availability of Kinesis = 0.25
    # Serial path: Kinesis -> Cognito -> SHD Publisher
    a_kinesis_window = 0.25
    a_cognito_local_ok = 0.9999
    a_shd_local_ok = 0.9999
    a_cw_local_ok = 0.9999
    a_lambda_local_ok = 0.9999

    # Coupled serial availability for 2-hop dependents during Kinesis impairment
    a_shd_coupled = a_kinesis_window * a_cognito_local_ok * a_shd_local_ok
    a_lambda_coupled = a_kinesis_window * a_cw_local_ok * a_lambda_local_ok

    # Decoupled (non-blocking drop-on-full best-effort buffer / 3-hour local CloudWatch store / independent SHD tool)
    a_shd_decoupled = a_shd_local_ok
    a_lambda_decoupled = a_lambda_local_ok

    # Annualized availability impact of one 17.13h regional outage (8760 h/year)
    annual_hours = 8760.0
    kinesis_annual_avail_pct = (1.0 - (observed_total / 60.0) / annual_hours) * 100.0
    cell16_weighted_outage_hours = (cf_cell_16_total / 60.0) / 16.0  # Customer-weighted outage
    cell16_annual_avail_pct = (1.0 - cell16_weighted_outage_hours / annual_hours) * 100.0

    return {
        "model": "cascade_and_recovery_mttr",
        "primary_source_anchors": {
            "exact_durations_min": exact_durations_min,
            "restart_window_hours": round(restart_hours, 2),
        },
        "results": {
            "fleet_cases_restart": fleet_cases_restart,
            "observed_mttr_min": observed_total,
            "cf_meta_monitoring_mttr_min": cf_meta_mon_total,
            "cf_meta_monitoring_saved_min": observed_total - cf_meta_mon_total,
            "cf_meta_monitoring_reduction_pct": round(
                ((observed_total - cf_meta_mon_total) / observed_total) * 100.0, 1
            ),
            "cf_fast_cold_start_mttr_min": cf_fast_cold_total,
            "cf_fast_cold_start_reduction_pct": round(
                ((observed_total - cf_fast_cold_total) / observed_total) * 100.0, 1
            ),
            "cf_cell16_mttr_min": cf_cell_16_total,
            "cf_cell16_reduction_pct": round(
                ((observed_total - cf_cell_16_total) / observed_total) * 100.0, 1
            ),
            "cf_cell16_blast_radius_pct": 6.25,
            "customer_weighted_impact_reduction_x": round(
                (observed_total * 1.0) / (cf_cell_16_total * (1.0 / 16.0)), 1
            ),
            "serial_avail_shd_coupled_pct": round(a_shd_coupled * 100.0, 2),
            "serial_avail_shd_decoupled_pct": round(a_shd_decoupled * 100.0, 2),
            "serial_avail_lambda_coupled_pct": round(a_lambda_coupled * 100.0, 2),
            "serial_avail_lambda_decoupled_pct": round(a_lambda_decoupled * 100.0, 2),
            "single_incident_annual_avail_monolith_pct": round(kinesis_annual_avail_pct, 4),
            "single_incident_annual_avail_cell16_pct": round(cell16_annual_avail_pct, 5),
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-07",
        "incident": "AWS Kinesis 2020-11-25 US-EAST-1 Thread Exhaustion Outage",
        "models": [
            model_full_mesh_thread_cliff(),
            model_cellularization_comparison(),
            model_cascade_and_recovery_mttr(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PM-07 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-07: AWS Kinesis 2020-11-25 US-EAST-1 Outage Quantitative Models ===\n")

    m1 = payload["models"][0]["results"]
    print("[Model 1] Full-Mesh Fleet Thread Scaling & Linux OS Limit Critical Phase Transition")
    print(f"  Linux kernel default threads-max (1/8 RAM, 16 KiB stack): {m1['threads_max_by_ram']}")
    print(f"  Binding OS ceiling (classic pid_max / RLIMIT_NPROC): 32,768 | Critical fleet size N_crit: {m1['n_crit_servers']}")
    print(
        f"  Pre-incident (N=7,850): {m1['t_host_before']} threads/host ({m1['t_host_before_util_pct']}%), "
        f"headroom={m1['headroom_threads_before']} threads ({m1['headroom_servers_before']} servers)"
    )
    print(
        f"  Post-addition (N=8,100, +{m1['capacity_addition_pct']}%): {m1['t_host_after']} threads/host "
        f"({m1['t_host_after_util_pct']}%), overflow=+{m1['overflow_threads_after']} threads -> 100% fleet EAGAIN"
    )
    print(
        f"  Fleet-wide peer threads: {m1['peer_threads_fleet_before_millions']}M -> "
        f"{m1['peer_threads_fleet_after_millions']}M (N=8,100 vs N=1,000 quadratic ratio={m1['quadratic_ratio_8100_vs_1000_x']}x)\n"
    )

    m2 = payload["models"][1]["results"]
    print("[Model 2] Vertical Consolidation vs Cellularization vs Dedicated Cache Tier")
    for s in m2["scenarios"]:
        print(
            f"  {s['name']:36s} | N={s['total_servers']:4d} | cells={s['cells']:2d} "
            f"| host_th={s['threads_per_host']:5d} ({s['util_pct_of_32768']:6.2f}%, -{s['host_thread_reduction_pct']:5.2f}%) "
            f"| fleet_peer={s['fleet_peer_threads_millions']:6.2f}M | blast={s['single_fault_blast_radius_pct']:6.2f}%"
        )
    print()

    m3_anc = payload["models"][2]["primary_source_anchors"]
    m3 = payload["models"][2]["results"]
    print("[Model 3] Official UTC Durations, Cold-Restart Pacing & CloudWatch-Blind MTTR Drag")
    d = m3_anc["exact_durations_min"]
    print(
        f"  Exact UTC durations: add={d['capacity_addition_1044_1147']}m | diagnose={d['total_diagnosis_and_scale_down_1315_1739']}m "
        f"| restart={d['controlled_fleet_restart_1807_0623']}m ({m3_anc['restart_window_hours']}h) "
        f"| Kinesis total={d['kinesis_total_outage_1315_0623']}m (17h 8m) | CloudWatch={d['cloudwatch_total_outage_1315_0631']}m (17h 16m)"
    )
    print(
        f"  Dependents: Cognito={d['cognito_outage_from_start_1315_2218']}m (severe {d['cognito_severe_to_normal_1501_2218']}m) "
        f"| Lambda={d['lambda_memory_contention_1415_1836']}m | EventBridge/ECS/EKS={d['eventbridge_ecs_eks_1315_0015']}m "
        f"| AutoScaling={d['autoscaling_reactive_delay_1315_0147']}m"
    )
    for fc in m3["fleet_cases_restart"]:
        print(
            f"  Restart pacing (N={fc['fleet_size']}): {fc['implied_servers_per_hour']} servers/h "
            f"| wrong-fix 2x restart -> {fc['wrong_hypothesis_total_outage_min']}m total outage"
        )
    print(
        f"  MTTR counterfactuals: observed={m3['observed_mttr_min']}m "
        f"| +meta-mon={m3['cf_meta_monitoring_mttr_min']}m (-{m3['cf_meta_monitoring_reduction_pct']}%) "
        f"| +fast-cold={m3['cf_fast_cold_start_mttr_min']}m (-{m3['cf_fast_cold_start_reduction_pct']}%) "
        f"| +16-cells={m3['cf_cell16_mttr_min']}m (-{m3['cf_cell16_reduction_pct']}%, "
        f"customer-weighted impact {m3['customer_weighted_impact_reduction_x']}x lower)"
    )
    print(
        f"  Serial 2-hop window avail: SHD coupled={m3['serial_avail_shd_coupled_pct']}% vs decoupled={m3['serial_avail_shd_decoupled_pct']}% "
        f"| Lambda coupled={m3['serial_avail_lambda_coupled_pct']}% vs decoupled={m3['serial_avail_lambda_decoupled_pct']}%"
    )
    print(
        f"  Single-incident annual avail: monolith={m3['single_incident_annual_avail_monolith_pct']}% "
        f"vs 16-cell weighted={m3['single_incident_annual_avail_cell16_pct']}%"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
