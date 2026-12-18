#!/usr/bin/env python3
"""Quantitative verification models for PM-19: Knight Capital 2012-08-01 outage.

All primary incident figures are anchored to U.S. SEC Exchange Act Release No. 70694
(Administrative Proceeding File No. 3-15570, Oct 16, 2013). Parametric sensitivity
models (rollback timestamp t_r, manual omission rate p, and kill-switch thresholds)
are explicitly tagged as illustrative engineering scenarios.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


# Primary SEC Release No. 70694 facts (conservative lower bounds where SEC states "over"/"more than")
INCIDENT_DURATION_MIN = 45.0
INCIDENT_DURATION_SEC = INCIDENT_DURATION_MIN * 60.0  # 2700 s (13:30-14:15 UTC)
PARENT_ORDERS = 212
EXECUTIONS_MIN = 4_000_000  # >4 million executions
SHARES_MIN = 397_000_000  # >397 million shares
STOCKS_AFFECTED = 154
STOCKS_NET_LONG = 80
STOCKS_NET_SHORT = 74
NET_LONG_USD = 3_500_000_000.0  # ~$3.5B
NET_SHORT_USD = 3_150_000_000.0  # ~$3.15B
REALIZED_LOSS_MIN_USD = 460_000_000.0  # >$460M
SEC_PENALTY_USD = 12_000_000.0  # $12M civil penalty
SMARS_SERVERS = 8
MISSED_SERVERS = 1
PREOPEN_EMAILS = 97
PREOPEN_WINDOW_MIN = 89.0  # 12:01-13:30 UTC (08:01-09:30 EDT)


def model_1_bleed_and_rollback() -> dict[str, Any]:
    """Model 1: Loss bleed rate, order amplification ratio, and 1/8->8/8 rollback split."""
    loss_per_min = REALIZED_LOSS_MIN_USD / INCIDENT_DURATION_MIN
    loss_per_sec = REALIZED_LOSS_MIN_USD / INCIDENT_DURATION_SEC
    fills_per_parent = EXECUTIONS_MIN / PARENT_ORDERS
    shares_per_parent = SHARES_MIN / PARENT_ORDERS
    avg_shares_per_fill = SHARES_MIN / EXECUTIONS_MIN
    fills_per_sec = EXECUTIONS_MIN / INCIDENT_DURATION_SEC
    fills_per_min = EXECUTIONS_MIN / INCIDENT_DURATION_MIN
    gross_unintended_usd = NET_LONG_USD + NET_SHORT_USD
    net_directional_usd = NET_LONG_USD - NET_SHORT_USD
    gross_build_per_min = gross_unintended_usd / INCIDENT_DURATION_MIN
    gross_build_per_sec = gross_unintended_usd / INCIDENT_DURATION_SEC
    loss_to_gross_pct = (REALIZED_LOSS_MIN_USD / gross_unintended_usd) * 100.0
    emails_per_min = PREOPEN_EMAILS / PREOPEN_WINDOW_MIN
    sec_per_email = (PREOPEN_WINDOW_MIN * 60.0) / PREOPEN_EMAILS

    # Parametric sensitivity (illustrative: SEC did not publish exact rollback minute t_r)
    # Before t_r: 1/8 servers faulty (rate = 1 * r1).
    # After t_r:  8/8 servers faulty after rolling back 7 healthy servers (rate = 8 * r1).
    # Total faulty server-minutes W(t_r) = 1 * t_r + 8 * (45 - t_r) = 360 - 7 * t_r.
    rollback_scenarios = []
    for t_r in (10, 15, 20, 25, 30):
        w_server_min = 1.0 * t_r + SMARS_SERVERS * (INCIDENT_DURATION_MIN - t_r)
        r1_per_min = REALIZED_LOSS_MIN_USD / w_server_min
        r8_per_min = SMARS_SERVERS * r1_per_min
        pre_rollback_loss = r1_per_min * t_r
        post_rollback_loss = r8_per_min * (INCIDENT_DURATION_MIN - t_r)
        post_share_pct = (post_rollback_loss / REALIZED_LOSS_MIN_USD) * 100.0
        no_rollback_45m_loss = r1_per_min * INCIDENT_DURATION_MIN
        rollback_extra_loss = REALIZED_LOSS_MIN_USD - no_rollback_45m_loss
        window_amplification = REALIZED_LOSS_MIN_USD / no_rollback_45m_loss
        rollback_scenarios.append(
            {
                "rollback_at_min": t_r,
                "faulty_server_minutes": round(w_server_min, 1),
                "single_server_loss_per_min_usd": round(r1_per_min, 2),
                "all_eight_loss_per_min_usd": round(r8_per_min, 2),
                "all_eight_loss_per_sec_usd": round(r8_per_min / 60.0, 2),
                "pre_rollback_loss_usd": round(pre_rollback_loss, 2),
                "post_rollback_loss_usd": round(post_rollback_loss, 2),
                "post_rollback_share_pct": round(post_share_pct, 2),
                "counterfactual_no_rollback_45m_loss_usd": round(no_rollback_45m_loss, 2),
                "rollback_induced_extra_loss_usd": round(rollback_extra_loss, 2),
                "effective_window_amplification_x": round(window_amplification, 2),
            }
        )

    return {
        "name": "Model 1: 45-Minute Bleed Rate, Order Amplification, and 8x Rollback Split",
        "primary_sec_facts": {
            "duration_min": INCIDENT_DURATION_MIN,
            "duration_sec": INCIDENT_DURATION_SEC,
            "parent_orders": PARENT_ORDERS,
            "executions_lower_bound": EXECUTIONS_MIN,
            "shares_lower_bound": SHARES_MIN,
            "stocks_affected": STOCKS_AFFECTED,
            "net_long_usd": NET_LONG_USD,
            "net_short_usd": NET_SHORT_USD,
            "gross_unintended_position_usd": gross_unintended_usd,
            "net_directional_imbalance_usd": net_directional_usd,
            "realized_loss_lower_bound_usd": REALIZED_LOSS_MIN_USD,
            "sec_penalty_usd": SEC_PENALTY_USD,
            "preopen_emails": PREOPEN_EMAILS,
            "preopen_window_min": PREOPEN_WINDOW_MIN,
        },
        "derived_rates": {
            "loss_per_min_usd": round(loss_per_min, 2),
            "loss_per_sec_usd": round(loss_per_sec, 2),
            "fills_per_parent_order": round(fills_per_parent, 2),
            "shares_per_parent_order": round(shares_per_parent, 2),
            "avg_shares_per_fill": round(avg_shares_per_fill, 2),
            "fills_per_sec": round(fills_per_sec, 2),
            "fills_per_min": round(fills_per_min, 2),
            "gross_position_build_per_min_usd": round(gross_build_per_min, 2),
            "gross_position_build_per_sec_usd": round(gross_build_per_sec, 2),
            "realized_loss_pct_of_gross_position": round(loss_to_gross_pct, 2),
            "preopen_emails_per_min": round(emails_per_min, 2),
            "preopen_sec_per_email": round(sec_per_email, 2),
        },
        "rollback_sensitivity_illustrative": rollback_scenarios,
    }


def model_2_manual_vs_immutable_deploy() -> dict[str, Any]:
    """Model 2: Manual per-host omission probability vs immutable image hash verification."""
    # P(at least 1 host omitted) = 1 - (1 - p)^N
    n8_sensitivity = []
    for p in (0.005, 0.01, 0.02, 0.05):
        p_miss = 1.0 - (1.0 - p) ** SMARS_SERVERS
        expected_releases = 1.0 / p_miss
        # Two-person check with correlation factor c=0.2 (illustrative HRA dependency)
        p_dual_corr = p * 0.2
        p_miss_dual_corr = 1.0 - (1.0 - p_dual_corr) ** SMARS_SERVERS
        n8_sensitivity.append(
            {
                "per_host_omission_p": p,
                "single_operator_p_miss_n8_pct": round(p_miss * 100.0, 2),
                "expected_releases_to_incident": round(expected_releases, 1),
                "dual_check_corr02_p_miss_n8_pct": round(p_miss_dual_corr * 100.0, 2),
                "dual_check_expected_releases": round(1.0 / p_miss_dual_corr, 1),
            }
        )

    fleet_scaling_p01 = []
    p_base = 0.01
    for n_hosts in (8, 16, 32, 100, 500):
        p_miss = 1.0 - (1.0 - p_base) ** n_hosts
        p_exact_1 = n_hosts * p_base * ((1.0 - p_base) ** (n_hosts - 1))
        fleet_scaling_p01.append(
            {
                "fleet_size_N": n_hosts,
                "p_at_least_one_omitted_pct": round(p_miss * 100.0, 2),
                "p_exact_one_omitted_pct": round(p_exact_1 * 100.0, 2),
                "expected_releases_to_incident": round(1.0 / p_miss, 1),
            }
        )

    # Immutable image + SHA-256 admission gate:
    # A host with mismatched SHA-256 digest is deterministically rejected from routing.
    sha256_collision_prob = 2.0 ** (-256)

    return {
        "name": "Model 2: Manual Per-Host Omission Rate vs Immutable Image Hash Gate",
        "illustrative_assumptions": "Independent per-host human omission probability p (HRA illustrative range 0.5%-5%); dual-person check correlation factor c=0.2.",
        "smars_8_host_sensitivity": n8_sensitivity,
        "fleet_scaling_at_p_1pct": fleet_scaling_p01,
        "immutable_hash_gate": {
            "digest_algorithm": "SHA-256",
            "accidental_collision_prob": f"{sha256_collision_prob:.2e}",
            "fail_closed_admission": "Router refuses order dispatch if host_digest != target_release_digest",
            "mixed_version_flag_reuse_exposure": "Eliminated when admission blocks mixed-version routing or flags use monotonic tombstones",
        },
    }


def model_3_pretrade_circuit_breakers() -> dict[str, Any]:
    """Model 3: Pre-trade hard financial kill switches vs 45-minute manual halt."""
    avg_loss_per_sec = REALIZED_LOSS_MIN_USD / INCIDENT_DURATION_SEC
    avg_gross_per_sec = (NET_LONG_USD + NET_SHORT_USD) / INCIDENT_DURATION_SEC
    loss_to_gross_ratio = REALIZED_LOSS_MIN_USD / (NET_LONG_USD + NET_SHORT_USD)

    # Single-server bleed rate under illustrative t_r=15 min scenario
    w_15 = 15.0 + 8.0 * 30.0
    r1_15_per_sec = (REALIZED_LOSS_MIN_USD / w_15) / 60.0

    hard_loss_caps = []
    for cap_m in (5.0, 10.0, 25.0, 50.0):
        cap_usd = cap_m * 1_000_000.0
        compression = REALIZED_LOSS_MIN_USD / cap_usd
        saved_usd = REALIZED_LOSS_MIN_USD - cap_usd
        saved_pct = (saved_usd / REALIZED_LOSS_MIN_USD) * 100.0
        trip_sec_avg = cap_usd / avg_loss_per_sec
        trip_sec_1node = cap_usd / r1_15_per_sec
        hard_loss_caps.append(
            {
                "loss_cap_usd": cap_usd,
                "compression_factor_x": round(compression, 2),
                "loss_avoided_usd": round(saved_usd, 2),
                "loss_avoided_pct": round(saved_pct, 2),
                "trip_time_at_avg_bleed_sec": round(trip_sec_avg, 1),
                "trip_time_at_1node_tr15_sec": round(trip_sec_1node, 1),
            }
        )

    gross_notional_caps = []
    for gross_cap_m in (50.0, 100.0, 250.0):
        gross_cap_usd = gross_cap_m * 1_000_000.0
        est_loss_usd = gross_cap_usd * loss_to_gross_ratio
        compression = REALIZED_LOSS_MIN_USD / est_loss_usd
        trip_sec_avg = gross_cap_usd / avg_gross_per_sec
        gross_notional_caps.append(
            {
                "gross_notional_cap_usd": gross_cap_usd,
                "estimated_realized_loss_usd": round(est_loss_usd, 2),
                "compression_factor_x": round(compression, 2),
                "trip_time_at_avg_build_sec": round(trip_sec_avg, 1),
            }
        )

    # Parent-to-child quantity invariant guard (hard assertion: sum(child_qty) <= parent_qty)
    # At most 1 excess round lot (~100 shares, illustrative $50/share = $5,000 notional, ~7% slippage = ~$350 loss)
    excess_lot_notional = 100 * 50.0
    excess_lot_loss_est = excess_lot_notional * loss_to_gross_ratio

    return {
        "name": "Model 3: Pre-Trade Hard Circuit Breakers vs 45-Minute Manual Halt",
        "baseline_manual_halt_usd": REALIZED_LOSS_MIN_USD,
        "hard_loss_circuit_breakers": hard_loss_caps,
        "gross_notional_circuit_breakers": gross_notional_caps,
        "parent_child_qty_invariant_guard_illustrative": {
            "rule": "Reject child order if cumulative_dispatched_qty + child_qty > parent_order_qty",
            "max_overshoot_notional_usd": excess_lot_notional,
            "estimated_loss_usd": round(excess_lot_loss_est, 2),
            "compression_factor_x": round(REALIZED_LOSS_MIN_USD / excess_lot_loss_est, 0),
        },
        "preopen_p1_alert_gate": {
            "first_email_utc": "12:01 UTC",
            "market_open_utc": "13:30 UTC",
            "available_lead_time_min": PREOPEN_WINDOW_MIN,
            "remaining_fix_window_after_15m_mtta_min": PREOPEN_WINDOW_MIN - 15.0,
            "realized_loss_usd": 0.0,
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-19",
        "incident": "Knight Capital SMARS Deployment Failure (2012-08-01)",
        "source": "SEC Exchange Act Release No. 70694 (2013-10-16)",
        "models": {
            "model_1": model_1_bleed_and_rollback(),
            "model_2": model_2_manual_vs_immutable_deploy(),
            "model_3": model_3_pretrade_circuit_breakers(),
        },
    }


def print_human(data: dict[str, Any]) -> None:
    m1 = data["models"]["model_1"]
    r1 = m1["derived_rates"]
    print(f"=== {data['chapter']}: {data['incident']} ===")
    print(f"Source: {data['source']}\n")

    print(f"[{m1['name']}]")
    print(
        f"  Loss bleed rate (lower bound): ${r1['loss_per_min_usd']:,.2f}/min"
        f" (${r1['loss_per_sec_usd']:,.2f}/s)"
    )
    print(
        f"  Order amplification: 212 parent orders -> >4,000,000 fills"
        f" ({r1['fills_per_parent_order']:,.2f}x), >397M shares"
        f" ({r1['shares_per_parent_order']:,.2f} shares/parent,"
        f" {r1['avg_shares_per_fill']:.2f} shares/fill)"
    )
    print(
        f"  Avg execution velocity: {r1['fills_per_sec']:,.2f} fills/s"
        f" ({r1['fills_per_min']:,.2f} fills/min)"
    )
    print(
        f"  Unintended gross position: $6.65B ($3.50B long + $3.15B short),"
        f" build rate ${r1['gross_position_build_per_min_usd']/1e6:.2f}M/min"
        f" (${r1['gross_position_build_per_sec_usd']/1e6:.3f}M/s),"
        f" realized loss/gross = {r1['realized_loss_pct_of_gross_position']:.2f}%"
    )
    print(
        f"  Pre-open emails: 97 over 89 min = {r1['preopen_emails_per_min']:.2f}/min"
        f" (1 email every {r1['preopen_sec_per_email']:.2f} s)"
    )
    print("  1/8 -> 8/8 Rollback Sensitivity (illustrative t_r):")
    for sc in m1["rollback_sensitivity_illustrative"]:
        print(
            f"    t_r={sc['rollback_at_min']:2d}m | W={sc['faulty_server_minutes']:5.1f} srv-min"
            f" | 1-srv=${sc['single_server_loss_per_min_usd']/1e6:.2f}M/m"
            f" | 8-srv=${sc['all_eight_loss_per_min_usd']/1e6:.2f}M/m"
            f" | post-RB=${sc['post_rollback_loss_usd']/1e6:.1f}M ({sc['post_rollback_share_pct']:.2f}%)"
            f" | no-RB=${sc['counterfactual_no_rollback_45m_loss_usd']/1e6:.1f}M"
            f" ({sc['effective_window_amplification_x']:.2f}x)"
        )

    m2 = data["models"]["model_2"]
    print(f"\n[{m2['name']}]")
    print("  SMARS N=8 manual copy omission probability (illustrative p):")
    for row in m2["smars_8_host_sensitivity"]:
        print(
            f"    p={row['per_host_omission_p']*100:4.1f}% | P(miss>=1)={row['single_operator_p_miss_n8_pct']:5.2f}%"
            f" (1 in {row['expected_releases_to_incident']:4.1f} releases)"
            f" | dual-check(c=0.2)={row['dual_check_corr02_p_miss_n8_pct']:4.2f}%"
            f" (1 in {row['dual_check_expected_releases']:5.1f} releases)"
        )
    print("  Fleet scaling at p=1.0%:")
    for row in m2["fleet_scaling_at_p_1pct"]:
        print(
            f"    N={row['fleet_size_N']:3d} | P(miss>=1)={row['p_at_least_one_omitted_pct']:5.2f}%"
            f" | P(miss==1)={row['p_exact_one_omitted_pct']:5.2f}%"
            f" | E[releases]={row['expected_releases_to_incident']:4.1f}"
        )

    m3 = data["models"]["model_3"]
    print(f"\n[{m3['name']}]")
    print("  Hard realized-loss circuit breakers vs $460M manual halt:")
    for row in m3["hard_loss_circuit_breakers"]:
        print(
            f"    Cap=${row['loss_cap_usd']/1e6:4.0f}M | compression={row['compression_factor_x']:5.1f}x"
            f" | saved=${row['loss_avoided_usd']/1e6:5.1f}M ({row['loss_avoided_pct']:.2f}%)"
            f" | trip@avg={row['trip_time_at_avg_bleed_sec']:5.1f}s"
            f" | trip@1node(tr15)={row['trip_time_at_1node_tr15_sec']:5.1f}s"
        )
    print("  Gross notional exposure circuit breakers (assuming 6.92% loss/gross):")
    for row in m3["gross_notional_circuit_breakers"]:
        print(
            f"    GrossCap=${row['gross_notional_cap_usd']/1e6:5.0f}M"
            f" | est_loss=${row['estimated_realized_loss_usd']/1e6:5.2f}M"
            f" | compression={row['compression_factor_x']:5.1f}x"
            f" | trip@avg={row['trip_time_at_avg_build_sec']:5.1f}s"
        )
    inv = m3["parent_child_qty_invariant_guard_illustrative"]
    print(
        f"  Parent-child qty invariant guard: est_loss=${inv['estimated_loss_usd']:,.2f}"
        f" (compression ~{inv['compression_factor_x']:,.0f}x)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-19 Knight Capital quantitative models")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    args = parser.parse_args()
    data = run_all()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print_human(data)


if __name__ == "__main__":
    main()
