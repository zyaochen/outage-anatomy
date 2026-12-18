#!/usr/bin/env python3
"""Quantitative verification models for PM-08 (AWS us-east-1 2021-12-07 Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors (AWS official post-event summary, aws.amazon.com/message/12721/):
- 2021-12-07 15:30 UTC (07:30 PST): Automated scaling activity on main AWS network
  triggered unexpected behavior from a large number of clients in the internal AWS
  network, overwhelming bridging routing/NAT devices between the two networks.
- 15:33 UTC (07:33 PST): EC2 APIs and Support Contact Center case creation impaired.
- 16:22 UTC (08:22 PST): Service Health Dashboard updates resumed (52 min blind window).
- 17:28 UTC (09:28 PST): Internal DNS traffic moved off congested paths (118 min).
- 20:35 UTC (12:35 PST): Operators disabled EventBridge event delivery to shed load.
- 21:15 UTC (13:15 PST): EC2 API error rates/latencies began improving (345 min).
- 21:34 UTC (13:34 PST): Internal network congestion significantly improved (364 min).
- 22:22 UTC (14:22 PST): All network devices and AWS Console fully recovered (412 min).
- 22:25 UTC (14:25 PST): Support Contact Center restored (412 min from 15:33 UTC).
- 22:30 UTC (14:30 PST): Route 53 APIs recovered (420 min).
- 22:35 UTC (14:35 PST): EventBridge event delivery re-enabled (disabled 120 min).
- 22:40 UTC (14:40 PST): New EC2 instance launches recovered (430 min from 15:30 UTC).
- 00:28 UTC Dec 8 (16:28 PST): STS full recovery (538 min).
- 00:37 UTC Dec 8 (16:37 PST): API Gateway largely recovered (547 min).
- 00:41 UTC Dec 8 (16:41 PST): Amazon Connect resumed normal operations (551 min).
- 01:00 UTC Dec 8 (17:00 PST): Fargate API error rates returning to normal (570 min).
- 02:40 UTC Dec 8 (18:40 PST): EventBridge backlog cleared (670 min; 245 min drain).

Parameters not disclosed in the AWS postmortem are explicitly labeled illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from typing import Any


def model_reconnect_storm_amplification() -> dict[str, Any]:
    """Model 1: No-backoff reconnect storm vs Exponential Backoff + Full Jitter."""
    # Illustrative internal-network client fleet & shared routing/NAT bridge parameters
    n_clients = 50_000  # Illustrative clients inside internal AWS network
    steady_conn_per_client_s = 0.20  # Long-lived pooled connections, low normal churn
    bridge_capacity_conn_s = 120_000.0  # Bridge new-conn processing capacity (12x steady)
    pkts_per_normal_conn = 6.0  # SYN/SYN-ACK/ACK + TLS/keepalive setup control packets
    pkts_per_failed_attempt = 6.0  # Repeated SYN retransmissions + RST/ICMP timeouts
    avg_ctrl_pkt_bytes = 256.0  # Average control/handshake packet size (bytes)
    nat_state_hold_s = 60.0  # RFC 5382-like NAT half-open / TIME_WAIT state retention
    nat_table_capacity = 4_000_000  # Illustrative aggregate NAT translation entries

    steady_conn_s = n_clients * steady_conn_per_client_s  # 10,000 conn/s
    steady_util_pct = (steady_conn_s / bridge_capacity_conn_s) * 100.0  # 8.33%
    steady_pps = steady_conn_s * pkts_per_normal_conn  # 60,000 pps
    steady_bw_mbps = (steady_pps * avg_ctrl_pkt_bytes * 8.0) / 1e6
    steady_nat_entries = steady_conn_s * nat_state_hold_s  # 600,000 (15% of table)

    # Broken backoff (latent client bug): clients reconnect aggressively on error/timeout
    # Each client attempts 5.0 conn/s (every 200 ms without exponential backoff)
    broken_retry_per_client_s = 5.0
    # Plus TCP SYN retransmission amplification (3 SYNs per congested handshake attempt)
    tcp_syn_retx_mult = 3.0
    storm_conn_s = n_clients * broken_retry_per_client_s  # 250,000 conn/s
    conn_amp_x = storm_conn_s / steady_conn_s  # 25.0x
    storm_load_vs_cap_x = storm_conn_s / bridge_capacity_conn_s  # 2.08x capacity
    storm_pps = storm_conn_s * pkts_per_failed_attempt * tcp_syn_retx_mult  # 4,500,000 pps
    pps_amp_x = storm_pps / steady_pps  # 75.0x
    storm_bw_mbps = (storm_pps * avg_ctrl_pkt_bytes * 8.0) / 1e6  # 9,216 Mbps = 9.22 Gbps
    storm_nat_demand = storm_conn_s * nat_state_hold_s  # 15,000,000 (3.75x table capacity)
    nat_table_oversub_x = storm_nat_demand / nat_table_capacity

    # Metastability check after scaling trigger is removed:
    # Under saturation (offered > C), effective success prob collapses:
    # Even if bridge processes up to C conn/s, queue bloat + NAT drops reduce goodput
    # to eta * C where eta = 0.25 (illustrative congestion collapse efficiency).
    collapse_eta = 0.25
    effective_goodput_conn_s = bridge_capacity_conn_s * collapse_eta  # 30,000 conn/s
    fail_prob_metastable = 1.0 - (effective_goodput_conn_s / storm_conn_s)  # 88.0%
    # Sustaining offered load = steady + failed_clients * retry_rate
    # Since failed share = 88% of fleet still retrying aggressively -> 220,000 conn/s > 120,000 C
    sustained_retry_conn_s = fail_prob_metastable * storm_conn_s  # 220,000 conn/s > C!
    metastable_locked = sustained_retry_conn_s > bridge_capacity_conn_s

    # Discrete-time 30-second comparative simulation (deterministic seed=42)
    # Trigger: at t=0, the automated scaling event causes 50,000 clients x 3 connections
    # = 150,000 simultaneous reconnect requests (plus 10,000/s steady = 160,000 > 120,000 C),
    # pushing the bridge over capacity at t=0, after which the trigger ends.
    # Compare 3 client backoff strategies across 1-second buckets:
    #   (A) No backoff (broken client retries 3x per second on failure; new failures keep feeding)
    #   (B) Pure Exponential Backoff without jitter (base=1.0s, cap=30s -> synchronized waves)
    #   (C) Exponential Backoff + Full Jitter (Marc Brooker: uniform(0, min(cap, base*2^k)))
    #       + client retry budget capping retry rate below bridge headroom
    base_s = 1.0
    cap_s = 30.0
    max_attempts = 6
    sim_horizon_s = 30
    conns_per_client_burst = 3  # 50,000 * 3 = 150,000 initial burst connections

    def sim_strategy(mode: str) -> dict[str, Any]:
        rng = random.Random(42)
        # Scale down 1:100 for fast exact simulation (1,500 simulated connections * 100 = 150,000)
        scale = 100
        total_conns = (n_clients * conns_per_client_burst) // scale  # 1,500
        cap_per_tick = bridge_capacity_conn_s / scale  # 1,200/s
        steady_per_tick = steady_conn_s / scale  # 100/s

        next_time = [0.0] * total_conns
        attempts = [0] * total_conns
        done = [False] * total_conns

        peak_conn_s = 0.0
        total_attempts = 0
        congested_seconds = 0
        recovered_at_s: int | None = None

        for sec in range(sim_horizon_s):
            active = [i for i in range(total_conns) if not done[i] and next_time[i] < sec + 1.0]

            if mode == "no_backoff":
                # Broken client fires 3 attempts/s per failed connection, and steady traffic
                # failing under congestion also joins the retry pool.
                mult = 3.0 if sec > 0 else 1.0
                raw_offered = len(active) * mult + steady_per_tick
            elif mode == "full_jitter_budget":
                first_tries = [i for i in active if attempts[i] == 0]
                retries = [i for i in active if attempts[i] >= 1]
                # Retry budget caps retry volume to 50% of bridge capacity (600 cohorts/s)
                budget_limit = int(cap_per_tick * 0.50)
                admitted_retries = retries[:budget_limit]
                for i in retries[budget_limit:]:
                    next_time[i] = sec + 1.0 + rng.uniform(0.0, 2.0)
                active = first_tries + admitted_retries
                raw_offered = len(active) + steady_per_tick
            else:
                raw_offered = len(active) + steady_per_tick

            offered_conn_s = raw_offered * scale
            peak_conn_s = max(peak_conn_s, offered_conn_s)
            total_attempts += int(offered_conn_s)

            if offered_conn_s > bridge_capacity_conn_s:
                congested_seconds += 1
                # Congestion collapse: only eta * C effective goodput gets through
                avail = cap_per_tick * collapse_eta
                p_succ = min(1.0, avail / max(1.0, raw_offered))
            else:
                p_succ = 0.99

            for i in active:
                if rng.random() < p_succ:
                    done[i] = True
                else:
                    attempts[i] += 1
                    if mode == "no_backoff":
                        next_time[i] = sec + 1.0
                    elif mode == "exp_no_jitter":
                        if attempts[i] >= max_attempts:
                            done[i] = True
                        else:
                            # Deterministic integer power-of-2 backoff -> synchronized retry waves
                            wait = min(cap_s, base_s * (2 ** (attempts[i] - 1)))
                            next_time[i] = sec + wait
                    elif mode == "full_jitter_budget":
                        if attempts[i] >= max_attempts:
                            done[i] = True
                        else:
                            upper = min(cap_s, base_s * (2 ** attempts[i]))
                            next_time[i] = sec + 1.0 + rng.uniform(0.0, upper)

            remaining = sum(1 for d in done if not d)
            if remaining == 0 and recovered_at_s is None:
                recovered_at_s = sec + 1

        remaining_pct = (sum(1 for d in done if not d) / total_conns) * 100.0
        return {
            "mode": mode,
            "peak_conn_s": round(peak_conn_s, 1),
            "peak_vs_capacity_x": round(peak_conn_s / bridge_capacity_conn_s, 2),
            "total_30s_attempts": total_attempts,
            "congested_seconds_in_30s": congested_seconds,
            "unrecovered_conns_at_30s_pct": round(remaining_pct, 1),
            "recovered_at_s": recovered_at_s,
        }

    sim_no_backoff = sim_strategy("no_backoff")
    sim_exp_no_jitter = sim_strategy("exp_no_jitter")
    sim_full_jitter = sim_strategy("full_jitter_budget")

    # Analytic Full Jitter expected spacing across attempts 1..5
    fj_expected_waits = [
        round(0.5 * min(cap_s, base_s * (2 ** k)), 2) for k in range(1, max_attempts)
    ]

    return {
        "model": "reconnect_storm_amplification",
        "illustrative_inputs": {
            "n_clients": n_clients,
            "steady_conn_per_client_s": steady_conn_per_client_s,
            "bridge_capacity_conn_s": bridge_capacity_conn_s,
            "broken_retry_per_client_s": broken_retry_per_client_s,
            "tcp_syn_retx_mult": tcp_syn_retx_mult,
            "nat_state_hold_s": nat_state_hold_s,
            "nat_table_capacity": nat_table_capacity,
            "collapse_eta": collapse_eta,
            "backoff_base_s": base_s,
            "backoff_cap_s": cap_s,
        },
        "results": {
            "steady_conn_s": round(steady_conn_s, 1),
            "steady_util_pct": round(steady_util_pct, 2),
            "steady_pps": round(steady_pps, 1),
            "steady_bw_mbps": round(steady_bw_mbps, 2),
            "steady_nat_entries": int(steady_nat_entries),
            "storm_conn_s": round(storm_conn_s, 1),
            "conn_amplification_x": round(conn_amp_x, 1),
            "storm_load_vs_capacity_x": round(storm_load_vs_cap_x, 2),
            "storm_pps": round(storm_pps, 1),
            "pps_amplification_x": round(pps_amp_x, 1),
            "storm_bw_mbps": round(storm_bw_mbps, 1),
            "storm_bw_gbps": round(storm_bw_mbps / 1000.0, 2),
            "storm_nat_demand": int(storm_nat_demand),
            "nat_table_oversub_x": round(nat_table_oversub_x, 2),
            "metastable_goodput_conn_s": round(effective_goodput_conn_s, 1),
            "metastable_fail_prob_pct": round(fail_prob_metastable * 100.0, 1),
            "sustained_retry_conn_s": round(sustained_retry_conn_s, 1),
            "metastable_locked": metastable_locked,
            "full_jitter_expected_waits_s": fj_expected_waits,
            "simulation_30s": {
                "no_backoff": sim_no_backoff,
                "exp_no_jitter": sim_exp_no_jitter,
                "full_jitter_budget": sim_full_jitter,
            },
        },
    }


def model_monitoring_blindspot() -> dict[str, Any]:
    """Model 2: Packet-loss blindspot on real-time monitoring, false probes & EventBridge drain."""
    # Illustrative telemetry & health-probe parameters across congested routing/NAT bridge
    pkts_per_metric_rpc = 4  # TCP handshake + payload + ACK segments per metric push RPC
    transport_retries = 1  # Single transport retry before push interval times out
    missing_periods_for_blind = 3  # CloudWatch-like 3 consecutive missing datapoints -> INSUFFICIENT_DATA
    hb_pkts = 2  # Heartbeat / internal-network dependency call (request + response)
    consec_hb_fail_for_recycle = 3  # 3 consecutive failed calls -> mark API GW server unhealthy

    sweep_rows = []
    for p_loss in [0.001, 0.05, 0.15, 0.30, 0.50]:
        # Single RPC success probability without congestion timeout
        p_rpc_once = (1.0 - p_loss) ** pkts_per_metric_rpc
        p_rpc_with_retry = 1.0 - (1.0 - p_rpc_once) ** (transport_retries + 1)
        p_datapoint_miss = 1.0 - p_rpc_with_retry
        # Probability a metric stream drops 3 consecutive intervals -> blind / INSUFFICIENT_DATA
        p_blind_3_periods = p_datapoint_miss ** missing_periods_for_blind

        # Healthy main-network server (e.g. API Gateway) calling internal network
        p_hb_ok = (1.0 - p_loss) ** hb_pkts
        p_hb_fail = 1.0 - p_hb_ok
        # Probability of triggering false-unhealthy recycling in one 3-probe window
        p_false_recycle_window = p_hb_fail ** consec_hb_fail_for_recycle
        # Probability of surviving 10 consecutive windows (e.g. 10 min) without getting flagged
        p_flagged_within_10_windows = 1.0 - ((1.0 - p_false_recycle_window) ** 10)

        sweep_rows.append(
            {
                "packet_loss_pct": round(p_loss * 100.0, 2),
                "metric_rpc_success_pct": round(p_rpc_with_retry * 100.0, 2),
                "datapoint_miss_pct": round(p_datapoint_miss * 100.0, 2),
                "blind_3_consecutive_pct": round(p_blind_3_periods * 100.0, 2),
                "false_recycle_1window_pct": round(p_false_recycle_window * 100.0, 2),
                "flagged_unhealthy_10windows_pct": round(p_flagged_within_10_windows * 100.0, 2),
            }
        )

    # Primary-source anchored EventBridge fluid-queue backlog drain calculation:
    # Disabled 12:35 PM PST (20:35 UTC) -> Re-enabled 2:35 PM PST (22:35 UTC) = 120 min
    # Backlog latency cleared at 6:40 PM PST (02:40 UTC Dec 8) = 245 min after re-enable
    eb_disabled_min = 120.0
    eb_drain_min = 245.0
    # Fluid queue conservation: T_drain = (lambda * T_down) / (mu - lambda)
    # => mu / lambda = 1 + T_down / T_drain
    implied_headroom_ratio = eb_disabled_min / eb_drain_min  # 0.4898 (~49.0% excess capacity)
    implied_mu_over_lambda = 1.0 + implied_headroom_ratio  # 1.49x

    # API Gateway recycling backlog anchored to AWS timeline:
    # Impaired ~15:30 UTC -> EC2 APIs improving 21:15 UTC -> API GW recovery begins 21:35 UTC
    # Largely recovered 00:37 UTC Dec 8 = 182 min recycling window (3 h 02 min)
    apigw_blocked_before_recycle_min = 365.0  # 15:30 -> 21:35 UTC
    apigw_recycle_window_min = 182.0  # 21:35 UTC -> 00:37 UTC Dec 8
    # Illustrative API GW fleet of 4,000 servers with 60% poisoned (2,400 servers)
    # needing EC2 replacement at 13.2 servers/min -> 182 min
    illustrative_apigw_poisoned_servers = 2400
    implied_recycle_rate_per_min = illustrative_apigw_poisoned_servers / apigw_recycle_window_min

    return {
        "model": "monitoring_blindspot",
        "illustrative_inputs": {
            "pkts_per_metric_rpc": pkts_per_metric_rpc,
            "transport_retries": transport_retries,
            "missing_periods_for_blind": missing_periods_for_blind,
            "hb_pkts": hb_pkts,
            "consec_hb_fail_for_recycle": consec_hb_fail_for_recycle,
            "illustrative_apigw_poisoned_servers": illustrative_apigw_poisoned_servers,
        },
        "primary_source_anchors": {
            "eventbridge_disabled_min": eb_disabled_min,
            "eventbridge_drain_min": eb_drain_min,
            "apigw_blocked_before_recycle_min": apigw_blocked_before_recycle_min,
            "apigw_recycle_window_min": apigw_recycle_window_min,
        },
        "results": {
            "packet_loss_sweep": sweep_rows,
            "eventbridge_implied_excess_headroom_pct": round(implied_headroom_ratio * 100.0, 1),
            "eventbridge_implied_drain_to_arrival_x": round(implied_mu_over_lambda, 2),
            "apigw_illustrative_recycle_rate_per_min": round(implied_recycle_rate_per_min, 2),
        },
    }


def model_isolation_and_mttr() -> dict[str, Any]:
    """Model 3: Primary-source MTTR decomposition vs decoupled OOB & shuffle-sharded bridge."""
    # Exact primary-source timeline durations from aws.amazon.com/message/12721/ (UTC)
    actual_network_phases = {
        "blind_log_triage_and_dns_migration_1530_1728_min": 118,
        "low_visibility_isolation_and_capacity_add_1728_2134_min": 246,
        "tail_network_device_recovery_2134_2222_min": 48,
    }
    actual_network_mttr_min = sum(actual_network_phases.values())  # 412 min (6 h 52 min)

    service_durations_from_1530_min = {
        "shd_first_update_1622": 52,
        "internal_dns_recovered_1728": 118,
        "ec2_apis_improving_2115": 345,
        "congestion_significantly_improved_2134": 364,
        "all_network_devices_and_console_2222": 412,
        "support_center_restored_2225_from_1533": 412,
        "route53_apis_recovered_2230": 420,
        "ec2_new_launches_recovered_2240": 430,
        "sts_full_recovery_0028": 538,
        "api_gateway_largely_recovered_0037": 547,
        "amazon_connect_resumed_0041": 551,
        "fargate_api_errors_normal_0100": 570,
        "eventbridge_backlog_cleared_0240": 670,
    }

    # Counterfactual A (Illustrative): Independent OOB Monitoring + Independent Deploy Plane
    # Eliminates blind DNS detour (118 min) and deploy-tool impairment drag.
    cf_a_phases = {
        "realtime_oob_detect_and_source_id_min": 10,
        "disable_scaling_and_isolate_offender_min": 25,
        "bridge_queue_drain_and_verify_min": 20,
    }
    cf_a_mttr_min = sum(cf_a_phases.values())  # 55 min
    cf_a_reduction_pct = ((actual_network_mttr_min - cf_a_mttr_min) / actual_network_mttr_min) * 100.0

    # Counterfactual B (Illustrative): Shuffle-Sharded Bridge Pools + Per-Service Rate Limit
    # B = 16 bridge device pairs, each internal service assigned k = 2 dedicated pairs.
    # Full collision probability between noisy offender and monitoring/DNS = 1 / C(16, 2)
    b_pools = 16
    k_assigned = 2
    total_combos = math.comb(b_pools, k_assigned)  # 120
    full_overlap_prob_pct = (1.0 / total_combos) * 100.0  # 0.83%
    zero_overlap_prob_pct = (math.comb(b_pools - k_assigned, k_assigned) / total_combos) * 100.0  # 75.83%
    partial_overlap_prob_pct = 100.0 - full_overlap_prob_pct - zero_overlap_prob_pct  # 23.33%

    # With per-service bridge quota + shuffle sharding, monitoring/DNS/EC2 stay unaffected (0 min cross-service),
    # and the offending service recovers locally in ~15 min once scaling is halted.
    cf_b_local_mttr_min = 15
    cf_b_reduction_pct = ((actual_network_mttr_min - cf_b_local_mttr_min) / actual_network_mttr_min) * 100.0

    return {
        "model": "isolation_and_mttr",
        "primary_source_anchors": {
            "actual_network_phases_min": actual_network_phases,
            "actual_network_mttr_min": actual_network_mttr_min,
            "service_durations_from_1530_min": service_durations_from_1530_min,
        },
        "illustrative_inputs": {
            "shuffle_shard_pools_B": b_pools,
            "shuffle_shard_assigned_k": k_assigned,
            "cf_a_phases_min": cf_a_phases,
            "cf_b_local_mttr_min": cf_b_local_mttr_min,
        },
        "results": {
            "actual_network_mttr_min": actual_network_mttr_min,
            "actual_full_tail_min": service_durations_from_1530_min["eventbridge_backlog_cleared_0240"],
            "cf_a_oob_mon_deploy_mttr_min": cf_a_mttr_min,
            "cf_a_mttr_reduction_pct": round(cf_a_reduction_pct, 1),
            "shuffle_shard_combinations": total_combos,
            "shuffle_shard_full_overlap_pct": round(full_overlap_prob_pct, 2),
            "shuffle_shard_partial_overlap_pct": round(partial_overlap_prob_pct, 2),
            "shuffle_shard_zero_overlap_pct": round(zero_overlap_prob_pct, 2),
            "cf_b_local_mttr_min": cf_b_local_mttr_min,
            "cf_b_mttr_reduction_pct": round(cf_b_reduction_pct, 1),
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-08",
        "incident": "AWS us-east-1 2021-12-07 Internal Network Congestion Outage",
        "models": [
            model_reconnect_storm_amplification(),
            model_monitoring_blindspot(),
            model_isolation_and_mttr(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PM-08 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-08: AWS us-east-1 2021-12-07 Quantitative Models ===\n")

    m1 = payload["models"][0]["results"]
    print("[Model 1] Reconnect Storm Amplification vs Exponential Backoff + Full Jitter")
    print(f"  Steady bridge load: {m1['steady_conn_s']} conn/s ({m1['steady_util_pct']}% cap), {m1['steady_pps']} pps, {m1['steady_bw_mbps']} Mbps, NAT entries={m1['steady_nat_entries']}")
    print(f"  Broken-backoff storm: {m1['storm_conn_s']} conn/s ({m1['conn_amplification_x']}x steady, {m1['storm_load_vs_capacity_x']}x cap), {m1['storm_pps']} pps ({m1['pps_amplification_x']}x), {m1['storm_bw_gbps']} Gbps")
    print(f"  NAT table demand: {m1['storm_nat_demand']} ({m1['nat_table_oversub_x']}x capacity)")
    print(f"  Metastable state: goodput={m1['metastable_goodput_conn_s']} conn/s, fail={m1['metastable_fail_prob_pct']}%, sustained_retry={m1['sustained_retry_conn_s']} conn/s, locked={m1['metastable_locked']}")
    print(f"  Full Jitter expected waits (attempts 1..5): {m1['full_jitter_expected_waits_s']} s")
    for k, s in m1["simulation_30s"].items():
        print(
            f"    Sim [{k:18s}]: peak={s['peak_conn_s']:8.1f} conn/s ({s['peak_vs_capacity_x']:4.2f}x cap) "
            f"| 30s_attempts={s['total_30s_attempts']:8d} | congested_s={s['congested_seconds_in_30s']:2d}/30 "
            f"| unrec_30s={s['unrecovered_conns_at_30s_pct']:5.1f}% | rec_s={s['recovered_at_s']}"
        )
    print()

    m2 = payload["models"][1]["results"]
    print("[Model 2] Monitoring Blindspot, False-Unhealthy Recycling & Backlog Drain")
    for row in m2["packet_loss_sweep"]:
        print(
            f"    loss={row['packet_loss_pct']:5.2f}% | rpc_ok={row['metric_rpc_success_pct']:6.2f}% "
            f"| miss={row['datapoint_miss_pct']:6.2f}% | 3-period_blind={row['blind_3_consecutive_pct']:6.2f}% "
            f"| 1win_recycle={row['false_recycle_1window_pct']:6.2f}% | 10win_flagged={row['flagged_unhealthy_10windows_pct']:6.2f}%"
        )
    print(f"  EventBridge drain (120 min off -> 245 min drain): implied excess headroom={m2['eventbridge_implied_excess_headroom_pct']}% (mu/lambda={m2['eventbridge_implied_drain_to_arrival_x']}x)")
    print(f"  API Gateway recycling (182 min window, illustrative 2,400 servers): {m2['apigw_illustrative_recycle_rate_per_min']} servers/min\n")

    m3 = payload["models"][2]["results"]
    print("[Model 3] Bridge Isolation & MTTR Comparison")
    print(f"  Actual 2021-12-07 network MTTR: {m3['actual_network_mttr_min']} min (6 h 52 min; 118 + 246 + 48); full tail: {m3['actual_full_tail_min']} min (11 h 10 min)")
    print(f"  Counterfactual A (OOB monitoring + independent deploy): {m3['cf_a_oob_mon_deploy_mttr_min']} min (-{m3['cf_a_mttr_reduction_pct']}%)")
    print(f"  Counterfactual B (B=16, k=2 shuffle-sharded bridge + rate limit): combos={m3['shuffle_shard_combinations']}, full_overlap={m3['shuffle_shard_full_overlap_pct']}%, zero_overlap={m3['shuffle_shard_zero_overlap_pct']}%, local_mttr={m3['cf_b_local_mttr_min']} min (-{m3['cf_b_mttr_reduction_pct']}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
