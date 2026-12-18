#!/usr/bin/env python3
"""Quantitative verification models for PM-02 (Cloudflare 2019-07-02 WAF Regex Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors:
- Cloudflare 2019-07-02 & 2019-07-12 official postmortems (John Graham-Cumming):
  * Outage window: 13:42 UTC deploy -> 14:09 UTC full traffic/CPU recovery (27 min);
    WAF re-enabled globally at 14:52 UTC (45 min WAF-off window from 14:07 kill switch).
  * Traffic drop: 80% reported internally during incident, 82% at worst.
  * CPU: ~100% on every HTTP/HTTPS serving core worldwide; frontline servers emitted 502.
  * Quicksilver propagation: >180 cities, avg ~350 changes/s, p99 = 2.29 s.
  * WAF operational cadence: 476 change requests in 60 days, 3,868 managed rules inspected.
  * Perl Regexp::Debugger anchors for `.*.*=.*`: x=x (23), x=xx (33), x=xxx (45),
    x=+20 x's (555), 20 x's without '=' (4,067); `.*.*=.*;`: x=x (90), x=+20 x's (5,353).
- Cloudflare Quicksilver blog (2020-03-30): >14M HTTP RPS peak network traffic.
Parameters not disclosed in primary postmortems are explicitly marked as illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def _thompson_nfa_steps_dotstar_eq(text: str) -> tuple[bool, int]:
    """Exact Thompson NFA lock-step simulation for `.*.*=.*` (5 states: 0..4).

    States:
      0 -> eps -> {1, 2}
      1 --any--> 1, 1 -> eps -> 2
      2 --any--> 2, 2 --'='--> 3
      3 -> eps -> 4, 3 --any--> 3
      4 = accepting state
    Counts state-transition evaluations per input byte (strictly O(n * |Q|)).
    """
    # Epsilon closure of {0} is {1, 2}
    active = {1, 2}
    ops = 0
    for ch in text:
        nxt: set[int] = set()
        for st in active:
            ops += 1
            if st == 1:
                nxt.add(1)
                nxt.add(2)
            elif st == 2:
                nxt.add(2)
                if ch == "=":
                    nxt.add(3)
                    nxt.add(4)
            elif st == 3:
                nxt.add(3)
                nxt.add(4)
            elif st == 4:
                nxt.add(4)
        active = nxt
    return (4 in active), ops


def _backtrack_pairs_unanchored_two_dotstar_fail(n: int) -> int:
    """Exact number of (first .*, second .*) split states explored by unanchored
    backtracking PCRE on a non-matching n-character string (no '=' present) for `.*.*=.*`.

    At starting offset s (remaining length m = n - s), the two adjacent greedy `.*`
    explore sum_{i=0..m} (m - i + 1) = (m+1)(m+2)/2 split pairs.
    Summing m = 0..n yields C(n+3, 3) = (n+1)(n+2)(n+3)/6 = Theta(n^3).
    """
    return (n + 1) * (n + 2) * (n + 3) // 6


def _erlang_c(c: int, a: float) -> float:
    """Exact Erlang-C waiting probability P(wait > 0) for M/M/c with traffic a = c*rho < c."""
    rho = a / c
    if rho >= 1.0:
        return 1.0
    # Compute terms iteratively to avoid factorial overflow
    term = 1.0
    sum_terms = 1.0
    for k in range(1, c):
        term *= a / k
        sum_terms += term
    last_term = term * (a / c) / (1.0 - rho)
    return last_term / (sum_terms + last_term)


def model_regex_backtracking_vs_dfa() -> dict[str, Any]:
    """Model 1: Catastrophic backtracking complexity vs Thompson NFA / DFA linear time."""
    # Primary-source Perl Regexp::Debugger step anchors from Cloudflare 2019-07-12 postmortem
    cf_debugger_anchors = {
        "pattern_dotstar_eq_dotstar": {
            "x=x": 23,
            "x=xx": 33,
            "x=xxx": 45,
            "x_eq_20x": 555,
            "20x_no_eq": 4067,
        },
        "pattern_dotstar_eq_dotstar_semi": {
            "x=x": 90,
            "x_eq_20x": 5353,
        },
    }

    # Exact cubic state-pair explosion for unanchored `.*.*=.*` on non-matching input of length n
    # Illustrative engine cost: 10 ns per backtrack state evaluation (2.5 GHz core, ~25 cycles)
    ns_per_bt_state = 10.0
    ns_per_dfa_byte = 2.0  # Illustrative cached DFA table lookup (~5 cycles/byte)

    lengths = [20, 100, 250, 500, 1000, 2000]
    scaling_rows = []
    for n in lengths:
        bt_states = _backtrack_pairs_unanchored_two_dotstar_fail(n)
        _, nfa_ops = _thompson_nfa_steps_dotstar_eq("x" * n)
        bt_ms = (bt_states * ns_per_bt_state) / 1e6
        dfa_ms = (n * ns_per_dfa_byte) / 1e6
        nfa_ms = (nfa_ops * ns_per_bt_state) / 1e6
        scaling_rows.append(
            {
                "input_bytes": n,
                "backtrack_states_cubic": bt_states,
                "thompson_nfa_ops": nfa_ops,
                "dfa_byte_steps": n,
                "bt_vs_nfa_ratio": round(bt_states / nfa_ops, 1),
                "bt_vs_dfa_ratio": round(bt_states / n, 1),
                "illustrative_bt_ms": round(bt_ms, 4),
                "illustrative_nfa_ms": round(nfa_ms, 6),
                "illustrative_dfa_ms": round(dfa_ms, 6),
            }
        )

    # Classic exponential backtracking reference (Russ Cox 2007: a?^n a^n vs a^n -> 2^n paths)
    exp_n29_paths = 2**29
    exp_n30_paths = 2**30

    # PCRE match_limit circuit breaker effect (illustrative cap = 10,000 steps)
    pcre_match_limit = 10_000
    capped_worst_ms = (pcre_match_limit * ns_per_bt_state) / 1e6
    uncapped_1000b_ms = (
        _backtrack_pairs_unanchored_two_dotstar_fail(1000) * ns_per_bt_state
    ) / 1e6

    return {
        "model": "regex_backtracking_vs_dfa",
        "primary_source_anchors": cf_debugger_anchors,
        "illustrative_inputs": {
            "ns_per_bt_state": ns_per_bt_state,
            "ns_per_dfa_byte": ns_per_dfa_byte,
            "pcre_match_limit": pcre_match_limit,
        },
        "results": {
            "scaling_by_input_bytes": scaling_rows,
            "russ_cox_exp_2_pow_29": exp_n29_paths,
            "russ_cox_exp_2_pow_30": exp_n30_paths,
            "pcre_capped_worst_ms": round(capped_worst_ms, 3),
            "uncapped_1000b_ms": round(uncapped_1000b_ms, 2),
            "match_limit_speedup_at_1000b_x": round(uncapped_1000b_ms / capped_worst_ms, 1),
        },
    }


def model_edge_cpu_saturation_and_502() -> dict[str, Any]:
    """Model 2: Edge proxy CPU saturation (M/M/c queueing) & 80%-82% 502 error window."""
    # Illustrative single edge server HTTP/WAF worker pool
    cores = 32  # Illustrative HTTP/WAF worker cores per edge host
    offered_rps = 12_800.0  # Illustrative 400 RPS per core
    normal_service_ms = 1.0  # Illustrative 1.0 ms mean CPU service time per request
    bad_regex_ms = 250.0  # Illustrative mean backtracking CPU cost when a request triggers rule

    rps_per_core = offered_rps / cores
    rho_normal = (offered_rps * (normal_service_ms / 1000.0)) / cores  # 0.40

    # Critical trigger fraction p_crit where rho reaches 1.0:
    # (1 - p) * s0 + p * s_bad = 1000 / rps_per_core
    target_mean_ms_at_sat = 1000.0 / rps_per_core  # 2.50 ms
    p_crit = (target_mean_ms_at_sat - normal_service_ms) / (
        bad_regex_ms - normal_service_ms
    )

    # Sweep trigger fraction p across sub-saturation (M/M/c) and overload (502 shed) regimes
    sweep_pcts = [0.0, 0.2, 0.4, 0.5, 0.55, 0.58, 0.60, 1.0, 2.0, 4.0, 4.8]
    sweep_rows = []
    for p_pct in sweep_pcts:
        p = p_pct / 100.0
        mean_s_ms = (1.0 - p) * normal_service_ms + p * bad_regex_ms
        rho = (offered_rps * (mean_s_ms / 1000.0)) / cores
        max_capacity_rps = cores / (mean_s_ms / 1000.0)
        if rho < 1.0:
            a = cores * rho
            p_wait = _erlang_c(cores, a)
            wq_ms = p_wait * (mean_s_ms / (cores * (1.0 - rho)))
            total_w_ms = mean_s_ms + wq_ms
            loss_pct = 0.0
        else:
            p_wait = 1.0
            wq_ms = float("inf")
            total_w_ms = float("inf")
            loss_pct = max(0.0, (1.0 - max_capacity_rps / offered_rps) * 100.0)

        sweep_rows.append(
            {
                "trigger_pct": p_pct,
                "mean_service_ms": round(mean_s_ms, 3),
                "cpu_utilization_rho": round(rho, 4),
                "max_sustainable_rps": round(max_capacity_rps, 1),
                "erlang_c_p_wait": round(p_wait, 4),
                "queue_wait_ms": None if math.isinf(wq_ms) else round(wq_ms, 3),
                "mean_response_ms": None if math.isinf(total_w_ms) else round(total_w_ms, 3),
                "http_502_loss_pct": round(loss_pct, 2),
            }
        )

    # Exact trigger fraction needed to reproduce Cloudflare's 80% and 82% traffic loss
    # At loss fraction L: max_capacity / offered = 1 - L => mean_s_ms = target_mean_ms_at_sat / (1 - L)
    mean_ms_at_80_loss = target_mean_ms_at_sat / (1.0 - 0.80)  # 12.5 ms
    p_at_80_loss = (mean_ms_at_80_loss - normal_service_ms) / (
        bad_regex_ms - normal_service_ms
    )
    mean_ms_at_82_loss = target_mean_ms_at_sat / (1.0 - 0.82)  # 13.889 ms
    p_at_82_loss = (mean_ms_at_82_loss - normal_service_ms) / (
        bad_regex_ms - normal_service_ms
    )

    # Network-wide failed requests estimate anchored to Cloudflare's 14M peak RPS (Quicksilver blog)
    # and 27 min (1,620 s) outage window (13:42-14:09 UTC)
    outage_min = 27.0
    outage_s = outage_min * 60.0
    peak_network_rps = 14_000_000.0  # Primary-source anchor [4]
    illustrative_avg_rps = 10_000_000.0  # Illustrative average global RPS during UTC afternoon
    est_failed_reqs_at_80 = illustrative_avg_rps * 0.80 * outage_s

    return {
        "model": "edge_cpu_saturation_and_502",
        "primary_source_anchors": {
            "outage_duration_min": outage_min,
            "observed_traffic_drop_pct_range": [80.0, 82.0],
            "peak_network_http_rps": peak_network_rps,
        },
        "illustrative_inputs": {
            "worker_cores": cores,
            "offered_rps_per_host": offered_rps,
            "normal_service_ms": normal_service_ms,
            "bad_regex_ms": bad_regex_ms,
            "illustrative_avg_global_rps": illustrative_avg_rps,
        },
        "results": {
            "normal_cpu_rho": round(rho_normal, 3),
            "saturation_mean_service_ms": round(target_mean_ms_at_sat, 3),
            "critical_trigger_pct_for_100pct_cpu": round(p_crit * 100.0, 3),
            "trigger_pct_for_80pct_502_loss": round(p_at_80_loss * 100.0, 2),
            "trigger_pct_for_82pct_502_loss": round(p_at_82_loss * 100.0, 2),
            "illustrative_failed_requests_billion": round(est_failed_reqs_at_80 / 1e9, 2),
            "sweep": sweep_rows,
        },
    }


def model_global_push_vs_staged_rollout() -> dict[str, Any]:
    """Model 3: Global Quicksilver push vs DOG/PIG/Canary staged rollout blast radius & MTTR."""
    # Primary-source anchors from Cloudflare 2019-07-12 postmortem
    pops_global = 180  # ">180 cities"
    quicksilver_p99_s = 2.29
    quicksilver_changes_per_s = 350.0
    crs_in_60d = 476
    rules_inspected = 3868
    avg_hours_between_crs = (60.0 * 24.0) / crs_in_60d

    # Exact primary-source UTC timeline breakdown (13:42 -> 14:09 = 27 min)
    actual_mttr = {
        "deploy_to_first_synthetic_page_min": 3,  # 13:42 -> 13:45
        "triage_attack_vs_waf_localization_min": 15,  # 13:45 -> 14:00
        "kill_switch_decision_min": 2,  # 14:00 -> 14:02
        "access_lockout_and_bypass_scramble_min": 5,  # 14:02 -> 14:07
        "global_terminate_propagation_and_drain_min": 2,  # 14:07 -> 14:09
    }
    actual_total_min = sum(actual_mttr.values())  # 27 min
    waf_disabled_window_min = 45  # 14:07 -> 14:52

    # Traffic-weighted outage metric: global-traffic-minutes = traffic_share * loss_rate * duration_min
    loss_rate = 0.80  # 80% global traffic drop anchor
    actual_gtm = 1.00 * loss_rate * actual_total_min  # 21.6 global-traffic-minutes

    # Counterfactual rollout scenarios (illustrative stage shares & detection windows)
    scenarios = [
        {
            "name": "actual_global_push_2019_07_02",
            "stage_caught": "Global (180+ PoPs)",
            "customer_traffic_share_pct": 100.0,
            "exposure_min": 27.0,
            "loss_rate_pct": 80.0,
        },
        {
            "name": "global_push_with_oob_kill_switch_and_fast_alert",
            "stage_caught": "Global (OOB 4 min halt)",
            "customer_traffic_share_pct": 100.0,
            "exposure_min": 4.0,  # 1 min fast alert + 2 min triage + 1 min OOB kill switch
            "loss_rate_pct": 80.0,
        },
        {
            "name": "staged_caught_at_canary_3_pops",
            "stage_caught": "Canary (3 PoPs)",
            "customer_traffic_share_pct": 2.0,  # Illustrative 2% global traffic
            "exposure_min": 7.0,  # Illustrative 5 min detect + 2 min auto-rollback
            "loss_rate_pct": 80.0,
        },
        {
            "name": "staged_caught_at_pig_nonpaying_pop",
            "stage_caught": "PIG (1 non-paying PoP)",
            "customer_traffic_share_pct": 0.2,  # Illustrative 0.2% global traffic
            "exposure_min": 7.0,
            "loss_rate_pct": 80.0,
        },
        {
            "name": "staged_caught_at_dog_employee_pop",
            "stage_caught": "DOG (employee-only PoP)",
            "customer_traffic_share_pct": 0.0,
            "exposure_min": 5.0,
            "loss_rate_pct": 0.0,
        },
    ]

    scenario_results = []
    for sc in scenarios:
        gtm = (
            (sc["customer_traffic_share_pct"] / 100.0)
            * (sc["loss_rate_pct"] / 100.0)
            * sc["exposure_min"]
        )
        reduction_x = None if gtm == 0.0 else round(actual_gtm / gtm, 1)
        reduction_pct = round(((actual_gtm - gtm) / actual_gtm) * 100.0, 3)
        scenario_results.append(
            {
                **sc,
                "global_traffic_minutes_lost": round(gtm, 4),
                "blast_radius_reduction_pct": reduction_pct,
                "blast_radius_reduction_x": reduction_x,
            }
        )

    # Annualized exposure probability if each CR has tiny escape probability q_cr
    # 476 CRs in 60 days -> ~2,896 CRs/year
    crs_per_year = crs_in_60d * (365.0 / 60.0)
    q_cr = 0.0005  # Illustrative 0.05% per-CR chance of escaping unit/functional CI
    p_at_least_one_per_year_global = 1.0 - (1.0 - q_cr) ** crs_per_year
    # With 2 independent gates (CI CPU profiling + DFA/staged rollout, each 99% effective)
    q_cr_gated = q_cr * 0.01 * 0.01
    p_at_least_one_per_year_gated = 1.0 - (1.0 - q_cr_gated) ** crs_per_year

    return {
        "model": "global_push_vs_staged_rollout",
        "primary_source_anchors": {
            "pops_global_min": pops_global,
            "quicksilver_p99_s": quicksilver_p99_s,
            "quicksilver_changes_per_s": quicksilver_changes_per_s,
            "waf_crs_in_60d": crs_in_60d,
            "waf_rules_inspected": rules_inspected,
            "actual_mttr_min": actual_total_min,
            "waf_disabled_window_min": waf_disabled_window_min,
        },
        "results": {
            "avg_hours_between_waf_crs": round(avg_hours_between_crs, 2),
            "annualized_waf_crs": round(crs_per_year, 1),
            "actual_mttr_breakdown": actual_mttr,
            "actual_global_traffic_minutes_lost": round(actual_gtm, 2),
            "scenarios": scenario_results,
            "illustrative_annual_incident_prob_ungated_pct": round(
                p_at_least_one_per_year_global * 100.0, 1
            ),
            "illustrative_annual_incident_prob_gated_pct": round(
                p_at_least_one_per_year_gated * 100.0, 4
            ),
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-02",
        "incident": "Cloudflare 2019-07-02 WAF Regex CPU Exhaustion Outage",
        "models": [
            model_regex_backtracking_vs_dfa(),
            model_edge_cpu_saturation_and_502(),
            model_global_push_vs_staged_rollout(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run PM-02 quantitative verification models."
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-02: Cloudflare 2019-07-02 WAF Regex Outage Quantitative Models ===\n")

    m1 = payload["models"][0]["results"]
    print("[Model 1] Unanchored Backtracking `.*.*=.*` (Cubic) vs Thompson NFA & DFA")
    print(
        f"  {'Bytes':>6s} | {'BT States C(n+3,3)':>18s} | {'NFA Ops':>8s} | {'BT/NFA':>9s} | {'BT ms (10ns)':>12s} | {'DFA ms (2ns)':>12s}"
    )
    for row in m1["scaling_by_input_bytes"]:
        print(
            f"  {row['input_bytes']:6d} | {row['backtrack_states_cubic']:18,d} | {row['thompson_nfa_ops']:8,d} | "
            f"{row['bt_vs_nfa_ratio']:8.1f}x | {row['illustrative_bt_ms']:12.4f} | {row['illustrative_dfa_ms']:12.6f}"
        )
    print(
        f"  PCRE match_limit=10,000 cap: worst={m1['pcre_capped_worst_ms']} ms vs uncapped 1000B={m1['uncapped_1000b_ms']} ms ({m1['match_limit_speedup_at_1000b_x']}x lower)"
    )
    print(
        f"  Russ Cox exponential anchor (a?^n a^n): n=29 -> {m1['russ_cox_exp_2_pow_29']:,d} paths, n=30 -> {m1['russ_cox_exp_2_pow_30']:,d} paths\n"
    )

    m2 = payload["models"][1]["results"]
    print("[Model 2] Edge Host CPU Saturation (M/M/32, 12,800 RPS, s0=1ms, s_bad=250ms)")
    print(
        f"  Normal CPU rho={m2['normal_cpu_rho']}, saturation mean service={m2['saturation_mean_service_ms']} ms"
    )
    print(
        f"  Critical trigger fraction for 100% CPU: p_crit={m2['critical_trigger_pct_for_100pct_cpu']}%"
    )
    print(
        f"  Trigger fraction for 80% / 82% 502 loss: {m2['trigger_pct_for_80pct_502_loss']}% / {m2['trigger_pct_for_82pct_502_loss']}%"
    )
    print(
        f"  Illustrative global failed requests (27 min, 10M avg RPS, 80% loss): {m2['illustrative_failed_requests_billion']} billion"
    )
    for r in m2["sweep"]:
        wq = "INF" if r["queue_wait_ms"] is None else f"{r['queue_wait_ms']:.3f}ms"
        print(
            f"    p={r['trigger_pct']:4.2f}% | E[S]={r['mean_service_ms']:6.3f}ms | rho={r['cpu_utilization_rho']:6.3f} "
            f"| cap={r['max_sustainable_rps']:8.1f} RPS | Wq={wq:>9s} | 502_loss={r['http_502_loss_pct']:5.2f}%"
        )
    print()

    m3 = payload["models"][2]["results"]
    print("[Model 3] Quicksilver Global Push vs DOG/PIG/Canary Staged Rollout")
    print(
        f"  WAF cadence: 476 CRs / 60d = 1 CR every {m3['avg_hours_between_waf_crs']} h (~{m3['annualized_waf_crs']} CRs/yr)"
    )
    print(
        f"  Actual MTTR: 27 min ({m3['actual_mttr_breakdown']}) -> {m3['actual_global_traffic_minutes_lost']} global-traffic-minutes lost"
    )
    for sc in m3["scenarios"]:
        rx = "INF (0 customer impact)" if sc["blast_radius_reduction_x"] is None else f"{sc['blast_radius_reduction_x']}x"
        print(
            f"    {sc['stage_caught']:26s} | share={sc['customer_traffic_share_pct']:5.1f}% | exp={sc['exposure_min']:4.1f}m "
            f"| GTM={sc['global_traffic_minutes_lost']:7.4f} | reduction={sc['blast_radius_reduction_pct']:7.3f}% ({rx})"
        )
    print(
        f"  Annualized incident prob (q_cr=0.05%): ungated={m3['illustrative_annual_incident_prob_ungated_pct']}% vs 2-gate={m3['illustrative_annual_incident_prob_gated_pct']}%"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
