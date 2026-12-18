#!/usr/bin/env python3
"""Quantitative verification models for PM-01 (Meta 2021-10-04 Global Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors:
- Cloudflare 1.1.1.1 observed 30x DNS query amplification and 10 s upstream DNS timeout.
- Kentik reported ~3.5B combined users and >1.2 trillion person-minutes (>=5.5 h outage).
- Meta Engineering reported tens of megawatts power dips per data center and staged
  storm-drill restoration.
Parameters not disclosed in primary postmortems are explicitly marked as illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_dns_retry_amplification() -> dict[str, Any]:
    """Model 1: Authoritative DNS withdrawal -> 30x recursive query storm & Little's Law."""
    # Illustrative client/resolver parameters calibrated to Cloudflare's observed 30x & 10s timeout
    ttl_pos_s = 300.0  # Illustrative normal positive cache TTL (5 min)
    app_retry_s = 15.0  # Illustrative automated mobile/web retry cadence on SERVFAIL
    human_reload_s = 30.0  # Illustrative manual user reload / app relaunch cadence

    baseline_qps_per_client = 1.0 / ttl_pos_s
    app_qps_per_client = 1.0 / app_retry_s
    human_qps_per_client = 1.0 / human_reload_s
    outage_qps_per_client = app_qps_per_client + human_qps_per_client

    amp_app = app_qps_per_client / baseline_qps_per_client
    amp_human = human_qps_per_client / baseline_qps_per_client
    amp_total = outage_qps_per_client / baseline_qps_per_client

    # Resolver POP concurrency via Little's Law (L = lambda * W)
    pop_baseline_qps = 2000.0  # Illustrative baseline FB-family QPS at one resolver POP
    normal_cache_hit = 0.99
    normal_upstream_rtt_s = 0.02  # 20 ms
    timeout_s = 10.0  # Primary-source anchor: Cloudflare 10 s DNS timeout limit

    normal_miss_qps = pop_baseline_qps * (1.0 - normal_cache_hit)
    normal_inflight = normal_miss_qps * normal_upstream_rtt_s

    outage_inbound_qps = pop_baseline_qps * amp_total
    naive_inflight = outage_inbound_qps * timeout_s

    # With RFC 2308 SERVFAIL short negative cache + in-flight query coalescing
    servfail_cache_ttl_s = 30.0  # Illustrative short negative cache (<= 5 min RFC 2308 max)
    distinct_hot_qnames = 200  # Illustrative hot Facebook-family qnames per POP
    coalesced_probe_period_s = servfail_cache_ttl_s + timeout_s
    coalesced_upstream_qps = distinct_hot_qnames / coalesced_probe_period_s
    coalesced_inflight = coalesced_upstream_qps * timeout_s
    timeout_affected_pct = (coalesced_upstream_qps / outage_inbound_qps) * 100.0

    # Global person-minutes ("tera-lapse") anchored to Kentik's 3.5B users
    users = 3.5e9
    duration_min_5h45 = 345.0  # 15:39 to 21:24 UTC (5 h 45 min)
    duration_min_6h00 = 360.0  # 6 h 0 min
    person_min_5h45 = users * duration_min_5h45
    person_min_6h00 = users * duration_min_6h00

    return {
        "model": "dns_retry_amplification",
        "illustrative_inputs": {
            "ttl_pos_s": ttl_pos_s,
            "app_retry_s": app_retry_s,
            "human_reload_s": human_reload_s,
            "pop_baseline_qps": pop_baseline_qps,
            "normal_cache_hit": normal_cache_hit,
            "normal_upstream_rtt_s": normal_upstream_rtt_s,
            "servfail_cache_ttl_s": servfail_cache_ttl_s,
            "distinct_hot_qnames": distinct_hot_qnames,
        },
        "primary_source_anchors": {
            "observed_dns_amplification_x": 30.0,
            "dns_timeout_s": timeout_s,
            "combined_users": users,
        },
        "results": {
            "app_amplification_x": round(amp_app, 2),
            "human_amplification_x": round(amp_human, 2),
            "total_amplification_x": round(amp_total, 2),
            "normal_miss_qps": round(normal_miss_qps, 2),
            "normal_inflight_queries": round(normal_inflight, 2),
            "outage_inbound_qps": round(outage_inbound_qps, 2),
            "naive_inflight_queries": round(naive_inflight, 1),
            "naive_inflight_multiplier_x": round(naive_inflight / normal_inflight, 1),
            "coalesced_upstream_qps": round(coalesced_upstream_qps, 2),
            "coalesced_inflight_queries": round(coalesced_inflight, 2),
            "coalesced_reduction_x": round(naive_inflight / coalesced_inflight, 1),
            "client_queries_hitting_10s_timeout_pct": round(timeout_affected_pct, 4),
            "person_minutes_345m": person_min_5h45,
            "tera_lapse_345m": round(person_min_5h45 / 1e12, 3),
            "tera_lapse_360m": round(person_min_6h00 / 1e12, 3),
        },
    }


def model_recovery_power_ramp() -> dict[str, Any]:
    """Model 2: Data center multi-wave restoration vs instant flip (MW ramp & cold-cache surge)."""
    # Illustrative hyperscale DC campus anchored to Meta's "tens of megawatts" power dip
    p_peak_mw = 60.0  # Illustrative peak IT load
    p_idle_mw = 24.0  # Illustrative zero-external-traffic floor load (40%)
    power_dip_mw = p_peak_mw - p_idle_mw  # 36.0 MW ("tens of megawatts")
    safe_ramp_mw_per_min = 3.0  # Illustrative electrical/chiller safe ramp rate (5%/min)

    # Cold-cache origin miss amplification
    h_warm = 0.98  # 98% warm cache hit rate -> 2% origin miss
    h_cold = 0.92  # 92% cold cache hit rate after 6h outage -> 8% origin miss
    reconnect_backlog_factor = 1.5  # Illustrative client reconnect surge on full flip

    # Strategy A: Instant full BGP flip (1 minute)
    instant_ramp_mw_per_min = power_dip_mw / 1.0
    instant_ramp_vs_safe_x = instant_ramp_mw_per_min / safe_ramp_mw_per_min
    cold_miss_amp_x = (1.0 - h_cold) / (1.0 - h_warm)  # 4.0x
    instant_origin_load_x = cold_miss_amp_x * reconnect_backlog_factor  # 6.0x

    # Strategy B: 5-wave Storm-drill staged restoration (4 min per wave = 20 min total)
    waves_target_frac = [0.10, 0.25, 0.50, 0.75, 1.00]
    wave_duration_min = 4.0
    tau_waves = 1.5  # Illustrative cache warmup time constant in waves

    wave_rows = []
    prev_frac = 0.0
    max_wave_ramp = 0.0
    max_wave_origin_load_x = 0.0

    for idx, target in enumerate(waves_target_frac, start=1):
        delta_frac = target - prev_frac
        delta_mw = power_dip_mw * delta_frac
        ramp_rate = delta_mw / wave_duration_min
        end_power_mw = p_idle_mw + power_dip_mw * target

        # Cache hit rate at the start of wave idx (after idx-1 waves of warmup)
        # Wave 1 enters completely cold; subsequent waves benefit from prior warmup.
        h_wave = h_warm - (h_warm - h_cold) * math.exp(-(idx - 1) / tau_waves)
        miss_amp = (1.0 - h_wave) / (1.0 - h_warm)
        # Backlog decays across early waves as returning users are admitted gradually
        backlog_mult = 1.0 + 0.5 * math.exp(-(idx - 1) / 1.2)
        origin_load_x = target * miss_amp * backlog_mult

        max_wave_ramp = max(max_wave_ramp, ramp_rate)
        max_wave_origin_load_x = max(max_wave_origin_load_x, origin_load_x)

        wave_rows.append(
            {
                "wave": idx,
                "traffic_pct": round(target * 100, 1),
                "delta_mw": round(delta_mw, 2),
                "end_power_mw": round(end_power_mw, 2),
                "ramp_mw_per_min": round(ramp_rate, 2),
                "cache_hit_pct": round(h_wave * 100, 2),
                "origin_load_vs_normal_x": round(origin_load_x, 2),
            }
        )
        prev_frac = target

    return {
        "model": "recovery_power_ramp",
        "illustrative_inputs": {
            "p_peak_mw": p_peak_mw,
            "p_idle_mw": p_idle_mw,
            "safe_ramp_mw_per_min": safe_ramp_mw_per_min,
            "h_warm": h_warm,
            "h_cold": h_cold,
            "reconnect_backlog_factor": reconnect_backlog_factor,
            "wave_duration_min": wave_duration_min,
            "tau_waves": tau_waves,
        },
        "results": {
            "power_dip_mw": round(power_dip_mw, 2),
            "instant_ramp_mw_per_min": round(instant_ramp_mw_per_min, 2),
            "instant_ramp_vs_safe_x": round(instant_ramp_vs_safe_x, 2),
            "cold_cache_miss_amp_x": round(cold_miss_amp_x, 2),
            "instant_origin_load_x": round(instant_origin_load_x, 2),
            "staged_total_min": round(len(waves_target_frac) * wave_duration_min, 1),
            "staged_max_ramp_mw_per_min": round(max_wave_ramp, 2),
            "staged_ramp_vs_safe_pct": round((max_wave_ramp / safe_ramp_mw_per_min) * 100, 1),
            "staged_peak_origin_load_x": round(max_wave_origin_load_x, 2),
            "waves": wave_rows,
        },
    }


def model_oob_coupling_and_gates() -> dict[str, Any]:
    """Model 3: Coupled vs independent OOB recovery MTTR & multi-gate blast-radius math."""
    # Illustrative MTTR decomposition aligned to observed ~345 min window (15:39-21:24 UTC)
    coupled_mttr = {
        "detect_and_blind_triage_min": 45,
        "physical_dispatch_and_hardened_access_min": 180,
        "local_console_confirm_and_rollback_min": 75,
        "bgp_dns_propagation_and_staged_ramp_min": 45,
    }
    coupled_total_min = sum(coupled_mttr.values())

    decoupled_mttr = {
        "detect_and_external_synth_triage_min": 10,
        "break_glass_oob_auth_min": 5,
        "remote_console_rollback_min": 15,
        "bgp_dns_propagation_and_staged_ramp_min": 20,
    }
    decoupled_total_min = sum(decoupled_mttr.values())
    mttr_reduction_pct = ((coupled_total_min - decoupled_total_min) / coupled_total_min) * 100.0

    # Conditional lockout probability given global production backbone outage
    # Coupled: OOB & internal DNS share fate with production backbone -> lockout prob = 1.0
    p_lockout_coupled = 1.0

    # Independent single-carrier OOB + independent break-glass auth + static IP/external DNS
    q_oob_single = 0.01
    q_auth_indep = 0.01
    q_dns_ext = 0.005
    p_remote_ok_single = (1.0 - q_oob_single) * (1.0 - q_auth_indep) * (1.0 - q_dns_ext)
    p_lockout_single_oob = 1.0 - p_remote_ok_single

    # Dual-carrier independent OOB (e.g., independent ISP fiber + LTE/5G cellular)
    q_oob_dual = q_oob_single ** 2  # 0.0001 assuming independent carriers
    p_remote_ok_dual = (1.0 - q_oob_dual) * (1.0 - q_auth_indep) * (1.0 - q_dns_ext)
    p_lockout_dual_oob = 1.0 - p_remote_ok_dual

    # Defense-in-depth change gates against global wipeout command
    q_audit_tool = 0.05  # Illustrative probability audit-tool regex/logic bug misses bad command
    q_plane_canary = 0.02  # Illustrative probability plane-by-plane canary fails to halt
    q_bgp_circuit_breaker = 0.01  # Illustrative probability router-side max-withdrawal guard fails
    p_escape_single_gate = q_audit_tool
    p_escape_three_gates = q_audit_tool * q_plane_canary * q_bgp_circuit_breaker

    return {
        "model": "oob_coupling_and_gates",
        "illustrative_inputs": {
            "q_oob_single": q_oob_single,
            "q_auth_indep": q_auth_indep,
            "q_dns_ext": q_dns_ext,
            "q_audit_tool": q_audit_tool,
            "q_plane_canary": q_plane_canary,
            "q_bgp_circuit_breaker": q_bgp_circuit_breaker,
        },
        "results": {
            "coupled_mttr_breakdown": coupled_mttr,
            "coupled_mttr_total_min": coupled_total_min,
            "decoupled_mttr_breakdown": decoupled_mttr,
            "decoupled_mttr_total_min": decoupled_total_min,
            "mttr_reduction_pct": round(mttr_reduction_pct, 1),
            "p_lockout_coupled_pct": round(p_lockout_coupled * 100, 2),
            "p_lockout_single_oob_pct": round(p_lockout_single_oob * 100, 2),
            "p_lockout_dual_oob_pct": round(p_lockout_dual_oob * 100, 2),
            "p_escape_single_gate_pct": round(p_escape_single_gate * 100, 4),
            "p_escape_three_gates_pct": round(p_escape_three_gates * 100, 6),
            "gate_risk_reduction_x": round(p_escape_single_gate / p_escape_three_gates, 1),
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-01",
        "incident": "Meta 2021-10-04 Global Outage",
        "models": [
            model_dns_retry_amplification(),
            model_recovery_power_ramp(),
            model_oob_coupling_and_gates(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PM-01 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-01: Meta 2021-10-04 Global Outage Quantitative Models ===\n")

    m1 = payload["models"][0]["results"]
    print("[Model 1] DNS Retry Amplification & Resolver Concurrency (Little's Law)")
    print(f"  Client query amplification: app={m1['app_amplification_x']}x + human={m1['human_amplification_x']}x = {m1['total_amplification_x']}x")
    print(f"  Normal POP upstream: miss_qps={m1['normal_miss_qps']} qps, in-flight={m1['normal_inflight_queries']}")
    print(f"  Outage inbound QPS: {m1['outage_inbound_qps']} qps")
    print(f"  Naive resolver (no SERVFAIL cache/coalescing): in-flight={m1['naive_inflight_queries']} ({m1['naive_inflight_multiplier_x']}x normal)")
    print(f"  Coalesced resolver (30s SERVFAIL cache, 200 hot qnames): upstream={m1['coalesced_upstream_qps']} qps, in-flight={m1['coalesced_inflight_queries']} ({m1['coalesced_reduction_x']}x lower)")
    print(f"  Client queries experiencing 10s timeout: {m1['client_queries_hitting_10s_timeout_pct']}%")
    print(f"  Global person-minutes (3.5B users): 345m={m1['tera_lapse_345m']}T, 360m={m1['tera_lapse_360m']}T\n")

    m2 = payload["models"][1]["results"]
    print("[Model 2] Recovery Data Center Power Ramp & Cold-Cache Origin Surge")
    print(f"  Power dip (illustrative 60 MW -> 24 MW): {m2['power_dip_mw']} MW")
    print(f"  Instant 1-min flip: ramp={m2['instant_ramp_mw_per_min']} MW/min ({m2['instant_ramp_vs_safe_x']}x safe limit), origin load={m2['instant_origin_load_x']}x (cold miss amp={m2['cold_cache_miss_amp_x']}x)")
    print(f"  5-wave staged recovery ({m2['staged_total_min']} min): max_ramp={m2['staged_max_ramp_mw_per_min']} MW/min ({m2['staged_ramp_vs_safe_pct']}% of safe limit), peak_origin_load={m2['staged_peak_origin_load_x']}x")
    for w in m2["waves"]:
        print(
            f"    Wave {w['wave']} ({w['traffic_pct']:5.1f}%): +{w['delta_mw']:4.1f} MW -> {w['end_power_mw']:4.1f} MW "
            f"| ramp={w['ramp_mw_per_min']:4.2f} MW/min | hit={w['cache_hit_pct']:5.2f}% | origin={w['origin_load_vs_normal_x']:4.2f}x"
        )
    print()

    m3 = payload["models"][2]["results"]
    print("[Model 3] OOB Recovery Coupling & Defense-in-Depth Change Gates")
    print(f"  Coupled MTTR (physical fallback): {m3['coupled_mttr_total_min']} min | Decoupled OOB MTTR: {m3['decoupled_mttr_total_min']} min (-{m3['mttr_reduction_pct']}%)")
    print(f"  Conditional remote lockout prob | backbone down: coupled={m3['p_lockout_coupled_pct']}%, single-OOB={m3['p_lockout_single_oob_pct']}%, dual-OOB={m3['p_lockout_dual_oob_pct']}%")
    print(f"  Global wipeout escape prob: 1 gate={m3['p_escape_single_gate_pct']}%, 3 independent gates={m3['p_escape_three_gates_pct']}% ({m3['gate_risk_reduction_x']}x reduction)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
