#!/usr/bin/env python3
"""Cross-layer outage reliability & cascading arithmetic models for Outage Anatomy.

Pure Python 3 standard library. Use as a library or CLI:

  python3 tools/arith.py --all
  python3 tools/arith.py --all --json
  python3 tools/arith.py dns_retry_amp [--json]
  python3 tools/arith.py redos_backtrack --input-bytes 1000
  python3 tools/arith.py cdn_escape_budget --outage-min 49 --error-ratio 0.85
  python3 tools/arith.py pareto_blast --n-mcp 19 --site-frac 0.04 --traffic-share 0.50
  python3 tools/arith.py all_to_all_threads --n-servers 8100 --k-per-peer 4 --cells 16
  python3 tools/arith.py enactor_toctou --n-enactors 3 --cleanup-vuln-s 12
  python3 tools/arith.py backup_decay --months 12 --lambda-month 0.12 --beta-ccf 0.18
  python3 tools/arith.py boltdb_write_amp --disk-gib 4.2 --live-mib 489 --payload-kib 16
  python3 tools/arith.py ups_peukert --t-nom 10 --l-actual 1.0 --soh 0.80
  python3 tools/arith.py quorum_colocation --p-building 1e-4 --p-replica 0.0
  python3 tools/arith.py ring_rollout_blast --hosts 8500000 --ring0-share 0.001
  python3 tools/arith.py sticky_eval_sprt --p-misroute 0.16 --traffic-share 0.008
  python3 tools/arith.py run 01 [--json]
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from statistics import NormalDist
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
Z = NormalDist()
MINUTES_PER_YEAR = 365.0 * 24.0 * 60.0


def _check_positive(name: str, val: float) -> None:
    if val <= 0.0:
        raise ValueError(f"{name} must be > 0, got {val}")


def _check_prob(name: str, val: float, *, strict_open: bool = False) -> None:
    lo_ok = val > 0.0 if strict_open else val >= 0.0
    hi_ok = val < 1.0 if strict_open else val <= 1.0
    if not (lo_ok and hi_ok):
        bounds = "(0, 1)" if strict_open else "[0, 1]"
        raise ValueError(f"{name} must be in {bounds}, got {val}")


def _solve_zipf_exponent(n_total: int, top_k: int, target_share: float) -> float:
    """Solve sum_{r=1..top_k} r^-s / sum_{r=1..n_total} r^-s = target_share."""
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


def _usl_capacity(n: int, alpha: float, beta: float) -> float:
    """Gunther's Universal Scalability Law C(N)."""
    return n / (1.0 + alpha * (n - 1) + beta * n * (n - 1))


def _binom_tail(k_min: int, n: int, p: float) -> float:
    """Exact P(Binomial(n, p) >= k_min)."""
    return sum(
        math.comb(n, k) * (p**k) * ((1.0 - p) ** (n - k)) for k in range(k_min, n + 1)
    )


def _wald_sprt_asn(q0: float, q1: float, alpha: float, beta: float) -> dict[str, float]:
    """Wald's SPRT Average Sample Number under H1 (q = q1) and H0 (q = q0)."""
    a_bound = math.log((1.0 - beta) / alpha)
    b_bound = math.log(beta / (1.0 - alpha))
    kl_1_0 = q1 * math.log(q1 / q0) + (1.0 - q1) * math.log((1.0 - q1) / (1.0 - q0))
    kl_0_1 = q0 * math.log(q0 / q1) + (1.0 - q0) * math.log((1.0 - q0) / (1.0 - q1))
    asn_h1 = ((1.0 - beta) * a_bound + beta * b_bound) / kl_1_0
    asn_h0 = -((1.0 - alpha) * b_bound + alpha * a_bound) / kl_0_1
    return {
        "upper_threshold_A": round(a_bound, 4),
        "lower_threshold_B": round(b_bound, 4),
        "kl_q1_q0": round(kl_1_0, 8),
        "asn_h1": math.ceil(asn_h1),
        "asn_h0": math.ceil(asn_h0),
    }


def _two_sample_z_n(q0: float, q1: float, alpha: float, power: float) -> int:
    """Required sample size per arm for a one-sided two-sample proportion z-test."""
    za = Z.inv_cdf(1.0 - alpha)
    zb = Z.inv_cdf(power)
    p_bar = 0.5 * (q0 + q1)
    num = (
        za * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
        + zb * math.sqrt(q0 * (1.0 - q0) + q1 * (1.0 - q1))
    ) ** 2
    return math.ceil(num / ((q0 - q1) ** 2))


def _one_sample_z_n(q0: float, q1: float, alpha: float, power: float) -> int:
    """Required sample size for a one-sided one-sample proportion z-test."""
    za = Z.inv_cdf(1.0 - alpha)
    zb = Z.inv_cdf(power)
    num = (za * math.sqrt(q0 * (1.0 - q0)) + zb * math.sqrt(q1 * (1.0 - q1))) ** 2
    return math.ceil(num / ((q0 - q1) ** 2))


# 1. PM-01: DNS 30x retry amplification & Little's Law in-flight concurrency
def dns_retry_amp(
    ttl_pos_s: float = 300.0,
    app_retry_s: float = 15.0,
    human_reload_s: float = 30.0,
    pop_baseline_qps: float = 2000.0,
    normal_cache_hit: float = 0.99,
    normal_upstream_rtt_s: float = 0.02,
    timeout_s: float = 10.0,
    servfail_cache_ttl_s: float = 30.0,
    distinct_hot_qnames: int = 200,
) -> dict[str, Any]:
    """PM-01: DNS SERVFAIL retry amplification and Little's Law resolver concurrency."""
    for name, val in (
        ("ttl_pos_s", ttl_pos_s),
        ("app_retry_s", app_retry_s),
        ("human_reload_s", human_reload_s),
        ("pop_baseline_qps", pop_baseline_qps),
        ("normal_upstream_rtt_s", normal_upstream_rtt_s),
        ("timeout_s", timeout_s),
        ("distinct_hot_qnames", float(distinct_hot_qnames)),
    ):
        _check_positive(name, val)
    _check_prob("normal_cache_hit", normal_cache_hit, strict_open=True)
    if servfail_cache_ttl_s < 0.0:
        raise ValueError(
            f"servfail_cache_ttl_s must be >= 0, got {servfail_cache_ttl_s}"
        )

    amp_app = ttl_pos_s / app_retry_s
    amp_human = ttl_pos_s / human_reload_s
    amp_total = amp_app + amp_human

    normal_miss_qps = pop_baseline_qps * (1.0 - normal_cache_hit)
    normal_inflight = normal_miss_qps * normal_upstream_rtt_s

    outage_inbound_qps = pop_baseline_qps * amp_total
    naive_inflight = outage_inbound_qps * timeout_s

    coalesced_upstream_qps = distinct_hot_qnames / (servfail_cache_ttl_s + timeout_s)
    coalesced_inflight = coalesced_upstream_qps * timeout_s
    timeout_affected_pct = (coalesced_upstream_qps / outage_inbound_qps) * 100.0

    return {
        "chapter": "PM-01",
        "model": "dns_retry_amp",
        "app_amplification_x": round(amp_app, 2),
        "human_amplification_x": round(amp_human, 2),
        "total_amplification_x": round(amp_total, 2),
        "normal_miss_qps": round(normal_miss_qps, 2),
        "normal_inflight": round(normal_inflight, 4),
        "outage_inbound_qps": round(outage_inbound_qps, 2),
        "naive_inflight": round(naive_inflight, 1),
        "naive_inflight_multiplier_x": round(naive_inflight / normal_inflight, 1),
        "coalesced_upstream_qps": round(coalesced_upstream_qps, 2),
        "coalesced_inflight": round(coalesced_inflight, 2),
        "coalesced_reduction_x": round(naive_inflight / coalesced_inflight, 1),
        "client_timeout_share_pct": round(timeout_affected_pct, 4),
    }


# 2. PM-02: ReDoS cubic NFA backtracking vs linear Thompson NFA / DFA
def redos_backtrack(
    input_bytes: int = 1000,
    ns_per_bt_state: float = 10.0,
    ns_per_dfa_byte: float = 2.0,
    pcre_match_limit: int = 10_000,
) -> dict[str, Any]:
    """PM-02: Unanchored `.*.*=.*` cubic backtracking C(n+3, 3) vs linear DFA/NFA."""
    if input_bytes <= 0:
        raise ValueError(f"input_bytes must be > 0, got {input_bytes}")
    _check_positive("ns_per_bt_state", ns_per_bt_state)
    _check_positive("ns_per_dfa_byte", ns_per_dfa_byte)
    if pcre_match_limit <= 0:
        raise ValueError(f"pcre_match_limit must be > 0, got {pcre_match_limit}")

    n = input_bytes
    bt_states = (n + 1) * (n + 2) * (n + 3) // 6
    nfa_ops = 2 * n
    dfa_steps = n

    bt_ms = (bt_states * ns_per_bt_state) / 1e6
    dfa_ms = (dfa_steps * ns_per_dfa_byte) / 1e6
    capped_worst_ms = (pcre_match_limit * ns_per_bt_state) / 1e6

    return {
        "chapter": "PM-02",
        "model": "redos_backtrack",
        "input_bytes": n,
        "backtrack_states_cubic": bt_states,
        "thompson_nfa_ops": nfa_ops,
        "dfa_byte_steps": dfa_steps,
        "bt_vs_nfa_ratio_x": round(bt_states / nfa_ops, 2),
        "bt_vs_dfa_ratio_x": round(bt_states / dfa_steps, 2),
        "bt_ms": round(bt_ms, 4),
        "dfa_ms": round(dfa_ms, 6),
        "time_amplification_x": round(bt_ms / dfa_ms, 1),
        "capped_worst_ms": round(capped_worst_ms, 4),
        "match_limit_speedup_x": round(bt_ms / capped_worst_ms, 1),
    }


# 3. PM-03: Single CDN 85% blast radius vs multi-CDN escape error budget
def cdn_escape_budget(
    outage_min: float = 49.0,
    error_ratio: float = 0.85,
    slo: float = 0.9999,
    traffic_share: float = 0.50,
    pre_drain_min: float = 2.0,
    drain_min: float = 2.0,
) -> dict[str, Any]:
    """PM-03: Single-CDN equivalent outage minutes vs multi-CDN failover SLO budget."""
    _check_positive("outage_min", outage_min)
    _check_prob("error_ratio", error_ratio, strict_open=False)
    if error_ratio == 0.0:
        raise ValueError("error_ratio must be > 0")
    _check_prob("slo", slo, strict_open=True)
    _check_prob("traffic_share", traffic_share, strict_open=False)
    if pre_drain_min < 0.0 or drain_min < 0.0:
        raise ValueError("pre_drain_min and drain_min must be >= 0")

    annual_budget_min = MINUTES_PER_YEAR * (1.0 - slo)
    single_eq_min = outage_min * error_ratio
    single_budget_pct = (single_eq_min / annual_budget_min) * 100.0

    pre = min(pre_drain_min, outage_min)
    rem = max(0.0, outage_min - pre)
    drain = min(drain_min, rem)
    effective_exposed_min = pre + 0.5 * drain
    multi_eq_min = effective_exposed_min * traffic_share * error_ratio
    multi_budget_pct = (multi_eq_min / annual_budget_min) * 100.0
    reduction_pct = (1.0 - multi_eq_min / single_eq_min) * 100.0
    compression_x = (single_eq_min / multi_eq_min) if multi_eq_min > 0.0 else math.inf

    return {
        "chapter": "PM-03",
        "model": "cdn_escape_budget",
        "annual_budget_min": round(annual_budget_min, 2),
        "single_cdn_eq_outage_min": round(single_eq_min, 2),
        "single_cdn_budget_consumed_pct": round(single_budget_pct, 2),
        "effective_exposed_min": round(effective_exposed_min, 2),
        "multi_cdn_eq_outage_min": round(multi_eq_min, 4),
        "multi_cdn_budget_consumed_pct": round(multi_budget_pct, 2),
        "budget_reduction_pct": round(reduction_pct, 2),
        "compression_x": (
            round(compression_x, 2) if math.isfinite(compression_x) else None
        ),
    }


# 4. PM-04: Pareto site-traffic concentration & stratified canary compression
def pareto_blast(
    n_mcp: int = 19,
    site_fraction: float = 0.04,
    traffic_share: float = 0.50,
    canary_mcps: int = 1,
    full_outage_min: float = 31.0,
    rollback_tail_min: float = 44.0,
    auto_rollback_min: float = 5.0,
) -> dict[str, Any]:
    """PM-04: Pareto site-traffic density ratio and stratified canary compression."""
    if n_mcp <= 0 or canary_mcps <= 0 or canary_mcps > n_mcp:
        raise ValueError("require 0 < canary_mcps <= n_mcp")
    _check_prob("site_fraction", site_fraction, strict_open=True)
    _check_prob("traffic_share", traffic_share, strict_open=True)
    _check_positive("full_outage_min", full_outage_min)
    if rollback_tail_min < 0.0:
        raise ValueError("rollback_tail_min must be >= 0")
    _check_positive("auto_rollback_min", auto_rollback_min)

    n_total = round(n_mcp / site_fraction)
    n_legacy = n_total - n_mcp
    if n_legacy <= 0:
        raise ValueError("n_total must exceed n_mcp")

    avg_mcp_share = traffic_share / n_mcp
    avg_legacy_share = (1.0 - traffic_share) / n_legacy
    density_ratio_x = avg_mcp_share / avg_legacy_share

    zipf_s = _solve_zipf_exponent(n_total, n_mcp, traffic_share)
    raw_w = [r ** (-zipf_s) for r in range(1, n_total + 1)]
    total_w = sum(raw_w)
    mcp_shares = [w / total_w for w in raw_w[:n_mcp]]

    canary_zipf_share = sum(mcp_shares[n_mcp - canary_mcps :])
    canary_uniform_share = (canary_mcps / n_mcp) * traffic_share

    actual_lost_traffic_min = (
        traffic_share * full_outage_min + traffic_share * rollback_tail_min * 0.5
    )
    canary_lost_traffic_min = canary_zipf_share * auto_rollback_min

    return {
        "chapter": "PM-04",
        "model": "pareto_blast",
        "n_total_sites": n_total,
        "n_mcp_sites": n_mcp,
        "n_legacy_sites": n_legacy,
        "density_multiplier_x": round(density_ratio_x, 2),
        "zipf_exponent_s": round(zipf_s, 4),
        "canary_uniform_traffic_pct": round(canary_uniform_share * 100.0, 2),
        "canary_smallest_mcp_traffic_pct": round(canary_zipf_share * 100.0, 2),
        "blast_compression_uniform_x": round(traffic_share / canary_uniform_share, 2),
        "blast_compression_smallest_x": round(traffic_share / canary_zipf_share, 2),
        "actual_lost_traffic_min": round(actual_lost_traffic_min, 2),
        "canary_lost_traffic_min": round(canary_lost_traffic_min, 4),
        "lost_traffic_min_reduction_x": round(
            actual_lost_traffic_min / canary_lost_traffic_min, 1
        ),
    }


# 5. PM-07: Full-mesh O(N^2) threads & critical fleet size cliff
def all_to_all_threads(
    n_servers: int = 8100,
    k_per_peer: int = 4,
    t_base: int = 800,
    os_thread_limit: int = 32768,
    cells: int = 16,
) -> dict[str, Any]:
    """PM-07: Full-mesh O(N) host / O(N^2) fleet threads, N_crit, and cells."""
    if n_servers <= 0 or k_per_peer <= 0 or cells <= 0:
        raise ValueError("n_servers, k_per_peer, and cells must be > 0")
    if t_base < 0 or os_thread_limit <= t_base:
        raise ValueError("require 0 <= t_base < os_thread_limit")

    n_crit = (os_thread_limit - t_base) // k_per_peer + 1
    threads_per_host = t_base + k_per_peer * (n_servers - 1)
    overflow_threads = threads_per_host - os_thread_limit
    fleet_peer_threads = n_servers * k_per_peer * (n_servers - 1)
    fleet_total_threads = n_servers * threads_per_host

    servers_per_cell = math.ceil(n_servers / cells)
    cell_threads_per_host = t_base + k_per_peer * (servers_per_cell - 1)
    cell_fleet_peer_threads = (
        cells * servers_per_cell * k_per_peer * (servers_per_cell - 1)
    )
    host_reduction_pct = (
        (threads_per_host - cell_threads_per_host) / threads_per_host
    ) * 100.0
    fleet_peer_reduction_pct = (
        ((fleet_peer_threads - cell_fleet_peer_threads) / fleet_peer_threads) * 100.0
        if fleet_peer_threads > 0
        else 0.0
    )

    return {
        "chapter": "PM-07",
        "model": "all_to_all_threads",
        "n_servers": n_servers,
        "n_crit_servers": n_crit,
        "threads_per_host": threads_per_host,
        "os_thread_limit": os_thread_limit,
        "overflow_threads": overflow_threads,
        "exceeds_limit": threads_per_host > os_thread_limit,
        "fleet_peer_threads": fleet_peer_threads,
        "fleet_total_threads": fleet_total_threads,
        "cells": cells,
        "servers_per_cell": servers_per_cell,
        "cell_threads_per_host": cell_threads_per_host,
        "host_thread_reduction_pct": round(host_reduction_pct, 2),
        "fleet_peer_reduction_pct": round(fleet_peer_reduction_pct, 2),
        "cell_blast_radius_pct": round(100.0 / cells, 2),
    }


# 6. PM-09: 3-AZ async DNS Enactor TOCTOU race probability
def enactor_toctou(
    n_enactors: int = 3,
    planner_period_s: float = 60.0,
    cleanup_age_gens: int = 10,
    cleanup_vuln_s: float = 12.0,
    stall_rate_per_enactor_yr: float = 0.25,
    horizon_years: float = 5.0,
) -> dict[str, Any]:
    """PM-09: Multi-AZ async controller lock-free TOCTOU collision & hazard."""
    if n_enactors <= 0 or cleanup_age_gens <= 0:
        raise ValueError("n_enactors and cleanup_age_gens must be > 0")
    for name, val in (
        ("planner_period_s", planner_period_s),
        ("cleanup_vuln_s", cleanup_vuln_s),
        ("stall_rate_per_enactor_yr", stall_rate_per_enactor_yr),
        ("horizon_years", horizon_years),
    ):
        _check_positive(name, val)

    min_stall_s = planner_period_s * cleanup_age_gens
    p_hit_given_stall = min(1.0, cleanup_vuln_s / planner_period_s)
    fleet_hazard_yr = n_enactors * stall_rate_per_enactor_yr * p_hit_given_stall
    mtbf_yr = 1.0 / fleet_hazard_yr
    cum_prob_1yr = 1.0 - math.exp(-fleet_hazard_yr * 1.0)
    cum_prob_horizon = 1.0 - math.exp(-fleet_hazard_yr * horizon_years)

    return {
        "chapter": "PM-09",
        "model": "enactor_toctou",
        "n_enactors": n_enactors,
        "min_stall_s": round(min_stall_s, 1),
        "p_collision_given_stall_pct": round(p_hit_given_stall * 100.0, 2),
        "fleet_hazard_per_yr": round(fleet_hazard_yr, 4),
        "mtbf_yr": round(mtbf_yr, 2),
        "cum_prob_1yr_pct": round(cum_prob_1yr * 100.0, 2),
        "horizon_years": horizon_years,
        "cum_prob_horizon_pct": round(cum_prob_horizon * 100.0, 2),
        "with_cas_fencing_pct": 0.0,
    }


# 7. PM-12: Unexercised multi-layer backup silent decay & common-cause collapse
def backup_decay(
    months_untested: float = 12.0,
    lambda_per_month: float = 0.12,
    beta_ccf: float = 0.18,
    remaining_layers: int = 4,
    total_layers: int = 5,
    p_naive: float = 0.10,
) -> dict[str, Any]:
    """PM-12: Silent backup decay + shared operational CCF vs naive independence."""
    _check_positive("months_untested", months_untested)
    _check_positive("lambda_per_month", lambda_per_month)
    _check_prob("beta_ccf", beta_ccf, strict_open=False)
    _check_prob("p_naive", p_naive, strict_open=True)
    if remaining_layers <= 0 or total_layers < remaining_layers:
        raise ValueError("require 0 < remaining_layers <= total_layers")

    naive_all_fail = p_naive**total_layers
    p_silent = 1.0 - math.exp(-lambda_per_month * months_untested)
    p_ind_remaining = p_silent**remaining_layers
    p_total_fail = 1.0 - (1.0 - beta_ccf) * (1.0 - p_ind_remaining)
    effective_recovery = 1.0 - p_total_fail

    return {
        "chapter": "PM-12",
        "model": "backup_decay",
        "months_untested": months_untested,
        "naive_all_fail_prob": naive_all_fail,
        "naive_recovery_pct": round((1.0 - naive_all_fail) * 100.0, 5),
        "single_layer_silent_fail_prob": round(p_silent, 4),
        "remaining_layers_ind_fail_prob": round(p_ind_remaining, 4),
        "total_fail_prob_with_ccf": round(p_total_fail, 4),
        "effective_recovery_prob": round(effective_recovery, 4),
        "effective_recovery_pct": round(effective_recovery * 100.0, 2),
        "risk_amplification_vs_naive_x": round(p_total_fail / naive_all_fail, 1),
    }


# 8. PM-14: BoltDB freelist write amplification & USL cross-NUMA retrograde scaling
def boltdb_write_amp(
    disk_file_gib: float = 4.2,
    live_data_mib: float = 489.0,
    payload_kib: float = 16.0,
    page_size_bytes: int = 4096,
    pgid_bytes: int = 8,
    cores_before: int = 64,
    cores_after: int = 128,
    usl_alpha: float = 0.04,
    usl_beta_before: float = 0.0004,
    usl_beta_after: float = 0.0008,
) -> dict[str, Any]:
    """PM-14: BoltDB freelist commit write amp and USL cross-NUMA retrograde scaling."""
    for name, val in (
        ("disk_file_gib", disk_file_gib),
        ("live_data_mib", live_data_mib),
        ("payload_kib", payload_kib),
        ("usl_beta_before", usl_beta_before),
        ("usl_beta_after", usl_beta_after),
    ):
        _check_positive(name, val)
    if min(page_size_bytes, pgid_bytes, cores_before, cores_after) <= 0:
        raise ValueError("page_size_bytes, pgid_bytes, and core counts must be > 0")
    _check_prob("usl_alpha", usl_alpha, strict_open=True)

    disk_file_mib = disk_file_gib * 1024.0
    if live_data_mib >= disk_file_mib:
        raise ValueError("live_data_mib must be smaller than disk_file_gib * 1024")

    total_pages = round((disk_file_mib * 1024.0 * 1024.0) / page_size_bytes)
    live_pages = round((live_data_mib * 1024.0 * 1024.0) / page_size_bytes)
    free_pages = total_pages - live_pages
    freelist_bytes = free_pages * pgid_bytes
    payload_bytes = payload_kib * 1024.0

    raw_amp = freelist_bytes / payload_bytes
    total_amp = (freelist_bytes + payload_bytes + 2 * page_size_bytes) / payload_bytes

    n_peak = math.sqrt((1.0 - usl_alpha) / usl_beta_before)
    c_before = _usl_capacity(cores_before, usl_alpha, usl_beta_before)
    c_after_same_beta = _usl_capacity(cores_after, usl_alpha, usl_beta_before)
    c_after_cross_numa = _usl_capacity(cores_after, usl_alpha, usl_beta_after)

    return {
        "chapter": "PM-14",
        "model": "boltdb_write_amp",
        "space_amplification_x": round(disk_file_mib / live_data_mib, 2),
        "free_pages": free_pages,
        "freelist_mb_decimal": round(freelist_bytes / 1_000_000.0, 3),
        "raw_freelist_amp_x": round(raw_amp, 1),
        "total_commit_amp_x": round(total_amp, 1),
        "usl_n_peak": round(n_peak, 2),
        "usl_c_before": round(c_before, 2),
        "usl_c_after_same_beta": round(c_after_same_beta, 2),
        "usl_c_after_cross_numa": round(c_after_cross_numa, 2),
        "throughput_change_same_beta_pct": round(
            ((c_after_same_beta - c_before) / c_before) * 100.0, 1
        ),
        "throughput_change_cross_numa_pct": round(
            ((c_after_cross_numa - c_before) / c_before) * 100.0, 1
        ),
        "wait_inflation_cross_numa_x": round(c_before / c_after_cross_numa, 2),
    }


# 9. PM-16: UPS Peukert full-load + aging collapse vs manual generator reset window
def ups_peukert(
    t_nom_min: float = 10.0,
    l_nom: float = 0.70,
    l_actual: float = 1.00,
    peukert_k: float = 1.25,
    soh: float = 0.80,
    v_drop: float = 0.93,
    eta_jar: float = 0.85,
    manual_reset_min: float = 21.0,
) -> dict[str, Any]:
    """PM-16: Constant-power UPS Peukert hold time under aging/load vs reset gap."""
    for name, val in (
        ("t_nom_min", t_nom_min),
        ("l_nom", l_nom),
        ("l_actual", l_actual),
        ("soh", soh),
        ("v_drop", v_drop),
        ("eta_jar", eta_jar),
        ("manual_reset_min", manual_reset_min),
    ):
        _check_positive(name, val)
    if peukert_k < 1.0:
        raise ValueError(f"peukert_k must be >= 1.0, got {peukert_k}")

    ratio = (l_nom * v_drop) / l_actual
    t_hold_min = t_nom_min * soh * eta_jar * (ratio**peukert_k)
    retention_ratio = t_hold_min / t_nom_min
    required_nom_min = manual_reset_min / retention_ratio

    return {
        "chapter": "PM-16",
        "model": "ups_peukert",
        "t_nom_min": t_nom_min,
        "t_hold_min": round(t_hold_min, 2),
        "retention_pct": round(retention_ratio * 100.0, 1),
        "manual_reset_min": manual_reset_min,
        "gap_vs_manual_min": round(t_hold_min - manual_reset_min, 2),
        "gap_vs_15min": round(t_hold_min - 15.0, 2),
        "gap_vs_30min": round(t_hold_min - 30.0, 2),
        "required_nominal_min_for_manual_window": round(required_nom_min, 1),
    }


# 10. PM-17: 3-replica quorum placement (1,1,1) vs single-building co-location (2,1,0)
def quorum_colocation(
    p_building: float = 1e-4,
    p_replica: float = 0.0,
) -> dict[str, Any]:
    """PM-17: Quorum loss probability for (1,1,1) vs (2,1,0) building co-location."""
    _check_prob("p_building", p_building, strict_open=True)
    _check_prob("p_replica", p_replica, strict_open=False)
    if p_replica == 1.0:
        raise ValueError("p_replica must be < 1.0")

    q = 1.0 - (1.0 - p_building) * (1.0 - p_replica)
    loss_111 = 3.0 * (q**2) * (1.0 - q) + (q**3)

    cond_b1_up = (p_replica**2) + 2.0 * p_replica * (1.0 - p_replica) * q
    loss_210 = p_building + (1.0 - p_building) * cond_b1_up

    nines_111 = -math.log10(loss_111)
    nines_210 = -math.log10(loss_210)

    return {
        "chapter": "PM-17",
        "model": "quorum_colocation",
        "p_building": p_building,
        "p_replica": p_replica,
        "loss_111": loss_111,
        "loss_210": loss_210,
        "amplification_x": round(loss_210 / loss_111, 2),
        "nines_111": round(nines_111, 2),
        "nines_210": round(nines_210, 2),
        "nines_lost": round(nines_111 - nines_210, 2),
        "downtime_min_per_yr_111": round(loss_111 * MINUTES_PER_YEAR, 6),
        "downtime_min_per_yr_210": round(loss_210 * MINUTES_PER_YEAR, 2),
    }


# 11. PM-18: Global direct push vs 5-ring progressive rollout & manual recovery effort
def ring_rollout_blast(
    total_hosts: int = 8_500_000,
    ring0_share: float = 0.001,
    bake_in_min: float = 30.0,
    n_rings: int = 5,
    mins_per_host: float = 15.0,
    push_window_min: float = 78.0,
) -> dict[str, Any]:
    """PM-18: Global blast push vs 5-ring canary and manual BitLocker recovery."""
    if total_hosts <= 0 or n_rings < 2:
        raise ValueError("require total_hosts > 0 and n_rings >= 2")
    _check_prob("ring0_share", ring0_share, strict_open=True)
    _check_positive("bake_in_min", bake_in_min)
    _check_positive("mins_per_host", mins_per_host)
    _check_positive("push_window_min", push_window_min)

    ring0_hosts = max(1, round(total_hosts * ring0_share))
    global_person_hours = total_hosts * (mins_per_host / 60.0)
    ring0_person_hours = ring0_hosts * (mins_per_host / 60.0)

    return {
        "chapter": "PM-18",
        "model": "ring_rollout_blast",
        "total_hosts": total_hosts,
        "global_push_hosts_per_min": round(total_hosts / push_window_min, 2),
        "global_person_hours": round(global_person_hours, 2),
        "global_person_days_8h": round(global_person_hours / 8.0, 2),
        "global_person_years_2000h": round(global_person_hours / 2000.0, 2),
        "ring0_hosts": ring0_hosts,
        "ring0_person_hours": round(ring0_person_hours, 2),
        "blast_compression_x": round(total_hosts / ring0_hosts, 2),
        "blast_reduction_pct": round((1.0 - ring0_hosts / total_hosts) * 100.0, 2),
        "full_rollout_min": round((n_rings - 1) * bake_in_min, 1),
    }


# 12. PM-22: Sticky-session contamination & silent degradation SPRT sample size
def sticky_eval_sprt(
    p_misroute: float = 0.16,
    sessions: int = 2,
    k_turns: int = 10,
    q0_baseline: float = 0.85,
    delta_pool: float = 0.25,
    traffic_share: float = 0.008,
    alpha: float = 0.01,
    beta: float = 0.10,
    eval_rate_per_hour: float = 500.0,
) -> dict[str, Any]:
    """PM-22: Sticky-session contamination and z-test vs Wald SPRT sample size."""
    _check_prob("p_misroute", p_misroute, strict_open=True)
    _check_prob("q0_baseline", q0_baseline, strict_open=True)
    _check_prob("traffic_share", traffic_share, strict_open=False)
    if traffic_share <= 0.0:
        raise ValueError("traffic_share must be > 0")
    _check_prob("alpha", alpha, strict_open=True)
    _check_prob("beta", beta, strict_open=True)
    if sessions <= 0 or k_turns <= 0:
        raise ValueError("sessions and k_turns must be > 0")
    if delta_pool <= 0.0 or q0_baseline - delta_pool <= 0.0:
        raise ValueError("require 0 < delta_pool < q0_baseline")
    _check_positive("eval_rate_per_hour", eval_rate_per_hour)

    user_reach_prob = 1.0 - (1.0 - p_misroute) ** sessions
    half_k = (k_turns + 1) // 2
    stateless_ge_half = _binom_tail(half_k, k_turns, p_misroute)
    sticky_ge_half = p_misroute
    catastrophic_amp_x = sticky_ge_half / stateless_ge_half

    power = 1.0 - beta
    q1_diluted = q0_baseline - traffic_share * delta_pool
    q1_isolated = q0_baseline - delta_pool

    two_sample_diluted = _two_sample_z_n(q0_baseline, q1_diluted, alpha, power)
    one_sample_diluted = _one_sample_z_n(q0_baseline, q1_diluted, alpha, power)
    sprt_diluted = _wald_sprt_asn(q0_baseline, q1_diluted, alpha, beta)

    two_sample_isolated = _two_sample_z_n(q0_baseline, q1_isolated, alpha, power)
    one_sample_isolated = _one_sample_z_n(q0_baseline, q1_isolated, alpha, power)
    sprt_isolated = _wald_sprt_asn(q0_baseline, q1_isolated, alpha, beta)

    return {
        "chapter": "PM-22",
        "model": "sticky_eval_sprt",
        "user_reach_prob": round(user_reach_prob, 4),
        "stateless_ge_half_bad": float(f"{stateless_ge_half:.6e}"),
        "sticky_ge_half_bad": round(sticky_ge_half, 4),
        "sticky_catastrophic_amp_x": round(catastrophic_amp_x, 2),
        "variance_amplification_x": float(k_turns),
        "q1_diluted": round(q1_diluted, 4),
        "q1_isolated": round(q1_isolated, 4),
        "two_sample_n_diluted": two_sample_diluted,
        "one_sample_n_diluted": one_sample_diluted,
        "sprt_asn_diluted": sprt_diluted["asn_h1"],
        "two_sample_n_isolated": two_sample_isolated,
        "one_sample_n_isolated": one_sample_isolated,
        "sprt_asn_isolated": sprt_isolated["asn_h1"],
        "stratification_sample_reduction_x": round(
            two_sample_diluted / two_sample_isolated, 1
        ),
        "sprt_detect_min_isolated": round(
            (sprt_isolated["asn_h1"] / eval_rate_per_hour) * 60.0, 2
        ),
        "two_sample_detect_hours_diluted": round(
            two_sample_diluted / eval_rate_per_hour, 2
        ),
    }


def _format_summary(name: str, r: dict[str, Any]) -> str:
    """Format a concise human-readable line for one model result."""
    templates: dict[str, Callable[[dict[str, Any]], str]] = {
        "dns_retry_amp": lambda x: (
            f"[PM-01 dns_retry_amp] amp={x['total_amplification_x']}x "
            f"(app {x['app_amplification_x']}x + human {x['human_amplification_x']}x) | "
            f"naive in-flight={x['naive_inflight']:,.1f} "
            f"({x['naive_inflight_multiplier_x']:,.1f}x) -> "
            f"coalesced={x['coalesced_inflight']} ({x['coalesced_reduction_x']:,.1f}x drop)"
        ),
        "redos_backtrack": lambda x: (
            f"[PM-02 redos_backtrack] n={x['input_bytes']}B | "
            f"BT={x['backtrack_states_cubic']:,} ({x['bt_ms']} ms) vs "
            f"NFA={x['thompson_nfa_ops']:,} / DFA={x['dfa_byte_steps']:,} "
            f"({x['dfa_ms']} ms) | time amp={x['time_amplification_x']:,.1f}x, "
            f"match_limit speedup={x['match_limit_speedup_x']:,.1f}x"
        ),
        "cdn_escape_budget": lambda x: (
            f"[PM-03 cdn_escape_budget] single-CDN={x['single_cdn_eq_outage_min']}m "
            f"({x['single_cdn_budget_consumed_pct']}% of {x['annual_budget_min']}m SLO) "
            f"vs multi-CDN={x['multi_cdn_eq_outage_min']}m "
            f"({x['multi_cdn_budget_consumed_pct']}%) | "
            f"reduction={x['budget_reduction_pct']}% ({x['compression_x']}x)"
        ),
        "pareto_blast": lambda x: (
            f"[PM-04 pareto_blast] {x['n_mcp_sites']}/{x['n_total_sites']} sites -> "
            f"density={x['density_multiplier_x']}x (Zipf s={x['zipf_exponent_s']}) | "
            f"canary={x['canary_smallest_mcp_traffic_pct']}% "
            f"({x['blast_compression_smallest_x']}x blast cut, "
            f"{x['lost_traffic_min_reduction_x']}x lost-traffic-min cut)"
        ),
        "all_to_all_threads": lambda x: (
            f"[PM-07 all_to_all_threads] N={x['n_servers']} "
            f"(N_crit={x['n_crit_servers']}) -> {x['threads_per_host']:,}/host "
            f"(overflow={x['overflow_threads']:+d}), "
            f"fleet_peer={x['fleet_peer_threads'] / 1e6:.2f}M | "
            f"{x['cells']} cells -> {x['cell_threads_per_host']:,}/host "
            f"(-{x['host_thread_reduction_pct']}%, blast={x['cell_blast_radius_pct']}%)"
        ),
        "enactor_toctou": lambda x: (
            f"[PM-09 enactor_toctou] {x['n_enactors']} AZs, min_stall={x['min_stall_s']}s | "
            f"P(hit|stall)={x['p_collision_given_stall_pct']}%, "
            f"hazard={x['fleet_hazard_per_yr']}/yr (MTBF={x['mtbf_yr']}yr, "
            f"{x['horizon_years']}yr={x['cum_prob_horizon_pct']}%) -> "
            f"CAS={x['with_cas_fencing_pct']}%"
        ),
        "backup_decay": lambda x: (
            f"[PM-12 backup_decay] T={x['months_untested']}mo | "
            f"naive fail={x['naive_all_fail_prob']:.1e} vs "
            f"real CCF fail={x['total_fail_prob_with_ccf']} "
            f"({x['risk_amplification_vs_naive_x']:,.1f}x) | "
            f"effective recovery={x['effective_recovery_pct']}%"
        ),
        "boltdb_write_amp": lambda x: (
            f"[PM-14 boltdb_write_amp] space={x['space_amplification_x']}x, "
            f"freelist={x['freelist_mb_decimal']}MB (raw={x['raw_freelist_amp_x']}x, "
            f"commit={x['total_commit_amp_x']}x) | USL N_peak={x['usl_n_peak']}, "
            f"C={x['usl_c_before']}->{x['usl_c_after_cross_numa']} "
            f"({x['throughput_change_cross_numa_pct']}%, "
            f"wait={x['wait_inflation_cross_numa_x']}x)"
        ),
        "ups_peukert": lambda x: (
            f"[PM-16 ups_peukert] nom={x['t_nom_min']}m -> hold={x['t_hold_min']}m "
            f"({x['retention_pct']}%) | gap vs {x['manual_reset_min']}m="
            f"{x['gap_vs_manual_min']:+.2f}m "
            f"(need {x['required_nominal_min_for_manual_window']}m nominal)"
        ),
        "quorum_colocation": lambda x: (
            f"[PM-17 quorum_colocation] (1,1,1)={x['loss_111']:.3e} "
            f"({x['nines_111']} nines) vs (2,1,0)={x['loss_210']:.3e} "
            f"({x['nines_210']} nines) | amp={x['amplification_x']:,.2f}x, "
            f"lost={x['nines_lost']} nines"
        ),
        "ring_rollout_blast": lambda x: (
            f"[PM-18 ring_rollout_blast] global={x['total_hosts']:,} "
            f"({x['global_person_hours']:,.0f}h / "
            f"{x['global_person_years_2000h']:,.1f} person-yr) vs "
            f"Ring 0={x['ring0_hosts']:,} ({x['ring0_person_hours']:,.0f}h, "
            f"{x['blast_compression_x']:,.0f}x cut, rollout={x['full_rollout_min']}m)"
        ),
        "sticky_eval_sprt": lambda x: (
            f"[PM-22 sticky_eval_sprt] reach={x['user_reach_prob'] * 100:.2f}%, "
            f"sticky>=half amp={x['sticky_catastrophic_amp_x']}x | "
            f"diluted 2-sample={x['two_sample_n_diluted']:,} "
            f"({x['two_sample_detect_hours_diluted']}h) -> "
            f"isolated 2-sample={x['two_sample_n_isolated']:,} / "
            f"SPRT={x['sprt_asn_isolated']} ({x['sprt_detect_min_isolated']}m, "
            f"{x['stratification_sample_reduction_x']:,.1f}x cut)"
        ),
    }
    return templates[name](r)


MODELS: dict[str, Callable[..., dict[str, Any]]] = {
    "dns_retry_amp": dns_retry_amp,
    "redos_backtrack": redos_backtrack,
    "cdn_escape_budget": cdn_escape_budget,
    "pareto_blast": pareto_blast,
    "all_to_all_threads": all_to_all_threads,
    "enactor_toctou": enactor_toctou,
    "backup_decay": backup_decay,
    "boltdb_write_amp": boltdb_write_amp,
    "ups_peukert": ups_peukert,
    "quorum_colocation": quorum_colocation,
    "ring_rollout_blast": ring_rollout_blast,
    "sticky_eval_sprt": sticky_eval_sprt,
}

# (help_text, [(cli_flag, fn_kwarg, converter, default), ...])
CLI_SPECS: dict[str, tuple[str, list[tuple[str, str, type, Any]]]] = {
    "dns_retry_amp": (
        "PM-01: DNS 30x retry amplification & Little's Law concurrency",
        [
            ("--ttl-pos", "ttl_pos_s", float, 300.0),
            ("--app-retry", "app_retry_s", float, 15.0),
            ("--human-reload", "human_reload_s", float, 30.0),
            ("--pop-qps", "pop_baseline_qps", float, 2000.0),
            ("--cache-hit", "normal_cache_hit", float, 0.99),
            ("--rtt-s", "normal_upstream_rtt_s", float, 0.02),
            ("--timeout-s", "timeout_s", float, 10.0),
            ("--servfail-ttl", "servfail_cache_ttl_s", float, 30.0),
            ("--hot-qnames", "distinct_hot_qnames", int, 200),
        ],
    ),
    "redos_backtrack": (
        "PM-02: Cubic NFA backtracking vs linear Thompson NFA / DFA",
        [
            ("--input-bytes", "input_bytes", int, 1000),
            ("--ns-bt", "ns_per_bt_state", float, 10.0),
            ("--ns-dfa", "ns_per_dfa_byte", float, 2.0),
            ("--match-limit", "pcre_match_limit", int, 10_000),
        ],
    ),
    "cdn_escape_budget": (
        "PM-03: Single-CDN 85%% blast vs multi-CDN SLO escape budget",
        [
            ("--outage-min", "outage_min", float, 49.0),
            ("--error-ratio", "error_ratio", float, 0.85),
            ("--slo", "slo", float, 0.9999),
            ("--traffic-share", "traffic_share", float, 0.50),
            ("--pre-drain-min", "pre_drain_min", float, 2.0),
            ("--drain-min", "drain_min", float, 2.0),
        ],
    ),
    "pareto_blast": (
        "PM-04: Pareto traffic density ratio & stratified canary compression",
        [
            ("--n-mcp", "n_mcp", int, 19),
            ("--site-frac", "site_fraction", float, 0.04),
            ("--traffic-share", "traffic_share", float, 0.50),
            ("--canary-mcps", "canary_mcps", int, 1),
            ("--full-outage-min", "full_outage_min", float, 31.0),
            ("--rollback-tail-min", "rollback_tail_min", float, 44.0),
            ("--auto-rollback-min", "auto_rollback_min", float, 5.0),
        ],
    ),
    "all_to_all_threads": (
        "PM-07: Full-mesh O(N^2) threads & N_crit fleet cliff",
        [
            ("--n-servers", "n_servers", int, 8100),
            ("--k-per-peer", "k_per_peer", int, 4),
            ("--t-base", "t_base", int, 800),
            ("--os-limit", "os_thread_limit", int, 32768),
            ("--cells", "cells", int, 16),
        ],
    ),
    "enactor_toctou": (
        "PM-09: 3-AZ async controller lock-free TOCTOU collision prob",
        [
            ("--n-enactors", "n_enactors", int, 3),
            ("--planner-period-s", "planner_period_s", float, 60.0),
            ("--cleanup-age-gens", "cleanup_age_gens", int, 10),
            ("--cleanup-vuln-s", "cleanup_vuln_s", float, 12.0),
            ("--stall-rate-yr", "stall_rate_per_enactor_yr", float, 0.25),
            ("--horizon-years", "horizon_years", float, 5.0),
        ],
    ),
    "backup_decay": (
        "PM-12: Unexercised multi-layer backup CCF decay & recovery",
        [
            ("--months", "months_untested", float, 12.0),
            ("--lambda-month", "lambda_per_month", float, 0.12),
            ("--beta-ccf", "beta_ccf", float, 0.18),
            ("--remaining-layers", "remaining_layers", int, 4),
            ("--total-layers", "total_layers", int, 5),
            ("--p-naive", "p_naive", float, 0.10),
        ],
    ),
    "boltdb_write_amp": (
        "PM-14: BoltDB freelist write amp & USL cross-NUMA scaling",
        [
            ("--disk-gib", "disk_file_gib", float, 4.2),
            ("--live-mib", "live_data_mib", float, 489.0),
            ("--payload-kib", "payload_kib", float, 16.0),
            ("--cores-before", "cores_before", int, 64),
            ("--cores-after", "cores_after", int, 128),
            ("--usl-alpha", "usl_alpha", float, 0.04),
            ("--usl-beta-before", "usl_beta_before", float, 0.0004),
            ("--usl-beta-after", "usl_beta_after", float, 0.0008),
        ],
    ),
    "ups_peukert": (
        "PM-16: UPS Peukert full-load + aging collapse vs manual reset",
        [
            ("--t-nom", "t_nom_min", float, 10.0),
            ("--l-nom", "l_nom", float, 0.70),
            ("--l-actual", "l_actual", float, 1.00),
            ("--peukert-k", "peukert_k", float, 1.25),
            ("--soh", "soh", float, 0.80),
            ("--v-drop", "v_drop", float, 0.93),
            ("--eta-jar", "eta_jar", float, 0.85),
            ("--manual-reset-min", "manual_reset_min", float, 21.0),
        ],
    ),
    "quorum_colocation": (
        "PM-17: 3-replica (1,1,1) vs (2,1,0) co-location quorum loss",
        [
            ("--p-building", "p_building", float, 1e-4),
            ("--p-replica", "p_replica", float, 0.0),
        ],
    ),
    "ring_rollout_blast": (
        "PM-18: Global push vs 5-ring canary & manual recovery effort",
        [
            ("--hosts", "total_hosts", int, 8_500_000),
            ("--ring0-share", "ring0_share", float, 0.001),
            ("--bake-in-min", "bake_in_min", float, 30.0),
            ("--n-rings", "n_rings", int, 5),
            ("--mins-per-host", "mins_per_host", float, 15.0),
            ("--push-window-min", "push_window_min", float, 78.0),
        ],
    ),
    "sticky_eval_sprt": (
        "PM-22: Sticky-session contamination & silent eval SPRT N",
        [
            ("--p-misroute", "p_misroute", float, 0.16),
            ("--sessions", "sessions", int, 2),
            ("--k-turns", "k_turns", int, 10),
            ("--q0", "q0_baseline", float, 0.85),
            ("--delta-pool", "delta_pool", float, 0.25),
            ("--traffic-share", "traffic_share", float, 0.008),
            ("--alpha", "alpha", float, 0.01),
            ("--beta", "beta", float, 0.10),
            ("--eval-rate", "eval_rate_per_hour", float, 500.0),
        ],
    ),
}


def run_all() -> dict[str, dict[str, Any]]:
    """Run all 12 core outage-anatomy models with their book-anchored defaults."""
    return {name: fn() for name, fn in MODELS.items()}


def _run_calc_script(target: str, as_json: bool) -> str:
    calc_dir = ROOT / "calc"
    scripts = (
        sorted(calc_dir.glob("[0-9][0-9].py"))
        if target == "all"
        else [calc_dir / f"{int(target):02d}.py"]
    )
    chunks = []
    for p in scripts:
        if not p.is_file():
            raise ValueError(f"calc script not found: {p}")
        cmd = [sys.executable, str(p)] + (["--json"] if as_json else [])
        res = subprocess.run(cmd, check=True, capture_output=True, text=True)
        chunks.append(
            f"--- {p.name} ---\n{res.stdout.rstrip()}"
            if target == "all"
            else res.stdout.rstrip()
        )
    return "\n".join(chunks)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arith.py",
        description="Cross-layer outage reliability & cascading arithmetic models.",
    )
    parser.add_argument(
        "--all", action="store_true", help="Run all 12 core models with defaults"
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit structured JSON output"
    )
    sub = parser.add_subparsers(dest="command")

    for name, (help_text, opt_defs) in CLI_SPECS.items():
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument(
            "--json", dest="sub_json", action="store_true", help="Emit JSON output"
        )
        for flag, kwarg, conv, default in opt_defs:
            sp.add_argument(flag, dest=kwarg, type=conv, default=default)

    prun = sub.add_parser("run", help="Execute a chapter script calc/NN.py (or all)")
    prun.add_argument(
        "--json", dest="sub_json", action="store_true", help="Emit JSON output"
    )
    prun.add_argument("target", nargs="?", default="all")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    as_json = bool(args.json or getattr(args, "sub_json", False))

    if args.all:
        payload = run_all()
        if as_json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(
                "=== Outage Anatomy: 12 Cross-Layer Reliability & Cascading Models ==="
            )
            for name, res in payload.items():
                print(_format_summary(name, res))
        return 0

    if not args.command:
        parser.print_help()
        return 2

    try:
        if args.command == "run":
            print(_run_calc_script(args.target, as_json))
            return 0
        _, opt_defs = CLI_SPECS[args.command]
        kwargs = {kwarg: getattr(args, kwarg) for _, kwarg, _, _ in opt_defs}
        res = MODELS[args.command](**kwargs)
    except (ValueError, ZeroDivisionError, KeyError) as exc:
        print(f"bad arguments for {args.command}: {exc}")
        return 2

    if as_json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(_format_summary(args.command, res))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
