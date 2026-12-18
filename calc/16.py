#!/usr/bin/env python3
"""Quantitative verification models for PM-16 (Cloudflare 2023 PDX-04 Power Outage).

Pure Python 3 standard library. Supports `--json` for machine-readable output.

Models:
  1. Peukert UPS battery discharge & VRLA aging model:
     Explains why a nominally 10-minute UPS battery bank began failing at ~4 minutes
     under full load, aging, voltage sag, and weakest-jar cutoff, and quantifies the
     survival gap against a 15-30 minute manual generator ground-fault reset window.
  2. Tier III paper availability (99.982%) vs IEC 61508 beta-factor common-cause
     failure (CCF) collapse when 10 diesel generators share a utility-paralleled
     12,470 V transformer protection bus.
  3. Control-plane series hidden dependency on single-DC Kafka/ClickHouse vs
     statically stable global edge data plane availability bifurcation, plus
     illustrative edge log spool buffer capacity & backlog drain sizing over
     the 40h41m raw-log outage window.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


# Observed UTC anchors from Cloudflare 2023-11-04 official postmortem
OBSERVED = {
    "pge_feeder_maintenance_utc": "2023-11-02T08:50:00Z",
    "ground_fault_trip_utc": "2023-11-02T11:40:00Z",
    "routers_oob_lost_utc": "2023-11-02T11:44:00Z",
    "ups_exhausted_utc": "2023-11-02T12:01:00Z",
    "flexential_first_notice_utc": "2023-11-02T12:28:00Z",
    "control_plane_restored_utc": "2023-11-02T17:57:00Z",
    "all_services_restored_utc": "2023-11-04T04:25:00Z",
    "ups_nominal_min": 10.0,
    "ups_observed_onset_min": 4.0,
    "ups_total_exhaustion_min": 21.0,
    "notice_delay_after_router_loss_min": 44.0,
    "control_plane_outage_min": 373.0,  # 6h 13m (11:44 -> 17:57 UTC)
    "control_plane_outage_hours": 373.0 / 60.0,
    "total_outage_min": 2441.0,  # 40h 41m (2023-11-02 11:44 -> 2023-11-04 04:25 UTC)
    "total_outage_hours": 2441.0 / 60.0,
    "genset_count": 10,
    "transformer_voltage_v": 12470,
}


def model_1_peukert_ups() -> dict[str, Any]:
    """Model 1: Peukert high-rate discharge + VRLA aging vs manual reset window.

    Constant-power UPS discharge time scaling (illustrative VRLA parameters):
        t_hold = t_nom * soh * eta_jar * ((L_nom * v_drop) / L_actual) ** k

    where:
      t_nom    = 10.0 min (nominal design rating at L_nom = 0.70, fresh VRLA)
      k        = 1.25 (Peukert exponent for high-rate VRLA discharge)
      soh      = battery state of health (fraction of rated capacity)
      v_drop   = terminal voltage depression factor under elevated internal resistance
      eta_jar  = weakest-cell / string imbalance early low-voltage-cutoff factor
    """
    t_nom = 10.0
    l_nom = 0.70
    k = 1.25

    scenarios = [
        {
            "name": "S1_design_baseline",
            "label": "设计基线（新电池 70% 负载）",
            "load_factor": 0.70,
            "soh": 1.00,
            "v_drop": 1.00,
            "eta_jar": 1.00,
        },
        {
            "name": "S2_full_load_fresh",
            "label": "满载瞬切（新电池 100% 负载）",
            "load_factor": 1.00,
            "soh": 1.00,
            "v_drop": 0.98,
            "eta_jar": 1.00,
        },
        {
            "name": "S3_aged_full_load_sag",
            "label": "老化+满载+压降+短板电芯（贴近实测 4 min）",
            "load_factor": 1.00,
            "soh": 0.80,
            "v_drop": 0.93,
            "eta_jar": 0.85,
        },
        {
            "name": "S4_overloaded_degraded",
            "label": "极端降级（105% 负载 + SoH 75% + 压降）",
            "load_factor": 1.05,
            "soh": 0.75,
            "v_drop": 0.91,
            "eta_jar": 0.82,
        },
    ]

    results = []
    for s in scenarios:
        ratio = (l_nom * s["v_drop"]) / s["load_factor"]
        t_hold = t_nom * s["soh"] * s["eta_jar"] * (ratio ** k)
        gap_15 = t_hold - 15.0
        gap_21 = t_hold - 21.0
        gap_30 = t_hold - 30.0
        results.append(
            {
                **s,
                "t_hold_min": round(t_hold, 2),
                "retention_pct": round(100.0 * t_hold / t_nom, 1),
                "gap_vs_15min_min": round(gap_15, 2),
                "gap_vs_21min_observed_min": round(gap_21, 2),
                "gap_vs_30min_min": round(gap_30, 2),
            }
        )

    # Minimum nominal UPS rating needed to survive a 30-min manual reset under S3 degradation
    s3_factor = results[2]["t_hold_min"] / t_nom
    required_nom_for_15 = 15.0 / s3_factor
    required_nom_for_30 = 30.0 / s3_factor

    return {
        "parameters": {
            "t_nom_min": t_nom,
            "l_nom": l_nom,
            "peukert_k": k,
            "manual_reset_window_min": [15.0, 30.0],
            "observed_ups_onset_failure_min": OBSERVED["ups_observed_onset_min"],
            "observed_ups_total_exhaustion_min": OBSERVED["ups_total_exhaustion_min"],
        },
        "scenarios": results,
        "sizing_implication": {
            "s3_effective_retention_ratio": round(s3_factor, 4),
            "required_nominal_min_for_15min_manual_window": round(required_nom_for_15, 1),
            "required_nominal_min_for_30min_manual_window": round(required_nom_for_30, 1),
        },
    }


def _binom_tail(n: int, k_fail: int, p: float) -> float:
    """Probability that at least k_fail out of n independent units fail."""
    total = 0.0
    for i in range(k_fail, n + 1):
        total += math.comb(n, i) * (p ** i) * ((1.0 - p) ** (n - i))
    return total


def model_2_tier3_ccf() -> dict[str, Any]:
    """Model 2: Tier III 99.982% vs beta-factor CCF collapse across 10 gensets.

    Illustrative parameters:
      N = 10 generators; K = 8 required for facility load (N+2 redundancy).
      Single-genset independent demand failure probability q_g = 0.02.
      Shared utility/paralleling fault arrival rate lambda_u = 0.5 /yr.
      Tier III reference availability = 99.982% (1.5768 h/yr unplanned downtime).
    """
    hours_per_year = 8760.0
    tier3_avail = 0.99982
    tier3_downtime_h = hours_per_year * (1.0 - tier3_avail)

    n_gen = 10
    k_req = 8  # fails if >= 3 gensets fail
    q_g = 0.02
    lambda_u = 0.5  # utility disturbance rate per year (illustrative)

    p_ind_all_10 = q_g ** n_gen
    p_ind_bank_fail = _binom_tail(n_gen, n_gen - k_req + 1, q_g)

    cp_mttr_h = OBSERVED["control_plane_outage_hours"]  # 6.2167 h
    full_mttr_h = OBSERVED["total_outage_hours"]  # 40.6833 h

    # Sweep common-cause coupling factor beta on the shared paralleling/ground-fault bus:
    # Given a utility disturbance while paralleled, probability all 10 gensets trip together:
    #   P_trip_total(beta) = (1 - beta) * P_ind_bank_fail + beta * 1.0
    # Wait: in standard IEC 61508 beta-factor for single-unit failure probability q_g:
    #   Q_ccf_standard = beta * q_g (for shared internal faults)
    #   Q_bus_trip = beta_bus (probability an upstream transformer ground fault hits
    #   the shared utility-paralleled protection bus and trips all 10 gensets).
    betas = [0.0, 0.01, 0.05, 0.10, 0.25, 0.50, 1.00]
    sweep = []
    for beta_bus in betas:
        p_demand_fail = (1.0 - beta_bus) * p_ind_bank_fail + beta_bus
        dt_cp_h = lambda_u * p_demand_fail * cp_mttr_h
        dt_full_h = lambda_u * p_demand_fail * full_mttr_h
        avail_cp = 1.0 - dt_cp_h / hours_per_year
        avail_full = 1.0 - dt_full_h / hours_per_year
        sweep.append(
            {
                "beta_bus": beta_bus,
                "p_demand_fail": p_demand_fail,
                "amplification_vs_ind_bank": round(p_demand_fail / p_ind_bank_fail, 1),
                "amplification_vs_all10_ind": f"{p_demand_fail / p_ind_all_10:.2e}",
                "expected_cp_downtime_h_yr": round(dt_cp_h, 4),
                "effective_cp_avail_pct": round(avail_cp * 100.0, 5),
                "beats_tier3_cp": avail_cp >= tier3_avail,
                "expected_full_downtime_h_yr": round(dt_full_h, 4),
                "effective_full_avail_pct": round(avail_full * 100.0, 5),
                "beats_tier3_full": avail_full >= tier3_avail,
            }
        )

    # Also compute IEC 61508 classic beta-factor on single genset demand failure q_g
    iec_beta_005 = 0.05 * q_g
    return {
        "tier3_benchmark": {
            "availability_pct": round(tier3_avail * 100.0, 3),
            "max_downtime_h_yr": round(tier3_downtime_h, 3),
            "max_downtime_min_yr": round(tier3_downtime_h * 60.0, 1),
        },
        "independent_baseline": {
            "n_gensets": n_gen,
            "k_required": k_req,
            "single_genset_q": q_g,
            "p_all_10_fail_independent": f"{p_ind_all_10:.3e}",
            "p_bank_fail_ge3_independent": round(p_ind_bank_fail, 6),
            "iec_beta_0_05_ccf_prob": round(iec_beta_005, 5),
            "iec_ccf_vs_all10_ratio": f"{iec_beta_005 / p_ind_all_10:.2e}",
        },
        "paralleling_bus_ccf_sweep": {
            "lambda_utility_disturbance_per_yr": lambda_u,
            "cp_mttr_hours": round(cp_mttr_h, 2),
            "full_analytics_mttr_hours": round(full_mttr_h, 2),
            "rows": sweep,
        },
    }


def model_3_control_vs_data_plane() -> dict[str, Any]:
    """Model 3: Availability bifurcation (series hidden coupling vs static stability)
    and illustrative edge log buffer capacity over the 40h41m analytics outage.
    """
    hours_per_year = 8760.0
    u_dc = 0.0005  # Single DC annual unavailability = 0.05% (A_dc = 99.95%, ~4.38 h/yr)
    a_dc = 1.0 - u_dc

    # 3-DC active-active control plane:
    # (a) 2-of-3 quorum HA
    u_ha_2of3 = 3 * (u_dc ** 2) * a_dc + (u_dc ** 3)
    a_ha_2of3 = 1.0 - u_ha_2of3
    dt_ha_2of3_sec = u_ha_2of3 * hours_per_year * 3600.0

    # (b) 1-of-3 stateless active-active HA
    u_ha_1of3 = u_dc ** 3
    a_ha_1of3 = 1.0 - u_ha_1of3

    # (c) Actual control plane with hidden synchronous/hard series dependency on PDX-04 Kafka/ClickHouse
    a_cp_coupled = a_ha_2of3 * a_dc
    u_cp_coupled = 1.0 - a_cp_coupled
    dt_cp_coupled_h = u_cp_coupled * hours_per_year
    degradation_factor = u_cp_coupled / u_ha_2of3

    # (d) Statically stable global edge data plane:
    # Independent of control-plane downtime for existing traffic; only affected by local edge failure.
    # Suppose per-PoP serving availability is 99.99% with anycast failover across 2 nearest PoPs:
    u_pop = 1e-4
    u_edge_anycast = u_pop ** 2  # 1e-8 (with control plane down, serving continues via cached config)
    a_edge_serving = 1.0 - u_edge_anycast

    # Part B: Illustrative edge log spooling & catch-up drain sizing
    t_cp_h = OBSERVED["control_plane_outage_hours"]
    t_log_h = OBSERVED["total_outage_hours"]
    n_pops = 300
    pop_spool_gb = 500.0  # Illustrative 500 GB NVMe ring buffer per PoP
    spare_ingest_ratio = 0.50  # 1.5x peak ingest headroom => 0.5x net backlog drain rate

    rates_gb_s = [5.0, 10.0, 20.0, 50.0]
    buffer_rows = []
    for r_global in rates_gb_s:
        tb_per_hour_global = r_global * 3600.0 / 1000.0  # decimal TB
        tb_cp_global = tb_per_hour_global * t_cp_h
        tb_log_global = tb_per_hour_global * t_log_h
        pb_log_global = tb_log_global / 1000.0

        r_pop_gb_s = r_global / n_pops
        gb_log_per_pop = (tb_log_global * 1000.0) / n_pops
        time_to_fill_h = (pop_spool_gb / r_pop_gb_s) / 3600.0
        drop_ratio_pct = max(0.0, (1.0 - time_to_fill_h / t_log_h) * 100.0)
        drain_if_full_40h_h = t_log_h / spare_ingest_ratio
        drain_if_500gb_cap_h = min(time_to_fill_h, t_log_h) / spare_ingest_ratio

        buffer_rows.append(
            {
                "global_log_rate_gb_s": r_global,
                "global_tb_per_hour": round(tb_per_hour_global, 1),
                "global_backlog_6h13m_tb": round(tb_cp_global, 1),
                "global_backlog_40h41m_tb": round(tb_log_global, 1),
                "global_backlog_40h41m_pb": round(pb_log_global, 2),
                "per_pop_backlog_40h41m_gb": round(gb_log_per_pop, 1),
                "pop_500gb_fill_time_h": round(time_to_fill_h, 2),
                "log_drop_ratio_40h41m_pct": round(drop_ratio_pct, 1),
                "drain_time_if_unbounded_h": round(drain_if_full_40h_h, 1),
                "drain_time_for_500gb_spool_h": round(drain_if_500gb_cap_h, 2),
            }
        )

    return {
        "availability_bifurcation": {
            "single_dc_avail_pct": round(a_dc * 100.0, 4),
            "single_dc_downtime_h_yr": round(u_dc * hours_per_year, 2),
            "ha_2of3_avail_pct": round(a_ha_2of3 * 100.0, 6),
            "ha_2of3_downtime_sec_yr": round(dt_ha_2of3_sec, 1),
            "ha_1of3_avail_pct": round(a_ha_1of3 * 100.0, 9),
            "coupled_cp_avail_pct": round(a_cp_coupled * 100.0, 4),
            "coupled_cp_downtime_h_yr": round(dt_cp_coupled_h, 2),
            "downtime_amplification_vs_2of3": round(degradation_factor, 1),
            "edge_static_stability_avail_pct": round(a_edge_serving * 100.0, 8),
            "edge_config_staleness_window_h": round(t_cp_h, 2),
        },
        "edge_log_buffer_sizing": {
            "assumptions": {
                "n_pops": n_pops,
                "pop_spool_budget_gb": pop_spool_gb,
                "spare_ingest_headroom_ratio": spare_ingest_ratio,
                "control_plane_window_h": round(t_cp_h, 2),
                "raw_log_outage_window_h": round(t_log_h, 2),
            },
            "rows": buffer_rows,
        },
    }


def build_report() -> dict[str, Any]:
    return {
        "case": "PM-16 Cloudflare 2023-11-02 PDX-04 Power Outage",
        "observed_facts": OBSERVED,
        "model_1_peukert_ups": model_1_peukert_ups(),
        "model_2_tier3_ccf": model_2_tier3_ccf(),
        "model_3_control_vs_data_plane": model_3_control_vs_data_plane(),
    }


def print_human(rep: dict[str, Any]) -> None:
    print(f"=== {rep['case']} ===\n")

    m1 = rep["model_1_peukert_ups"]
    print("[Model 1] Peukert UPS Discharge & VRLA Aging (t_nom=10 min, k=1.25)")
    for s in m1["scenarios"]:
        print(
            f"  - {s['name']}: L={s['load_factor']:.2f}, SoH={s['soh']:.2f}, "
            f"v={s['v_drop']:.2f}, jar={s['eta_jar']:.2f} => t_hold={s['t_hold_min']:.2f} min "
            f"({s['retention_pct']:.1f}%), gap vs 15/21/30 min = "
            f"{s['gap_vs_15min_min']:+.2f} / {s['gap_vs_21min_observed_min']:+.2f} / {s['gap_vs_30min_min']:+.2f} min"
        )
    imp = m1["sizing_implication"]
    print(
        f"  -> Under S3 retention ({imp['s3_effective_retention_ratio']:.4f}), surviving 15/30 min "
        f"requires nominal UPS rating of {imp['required_nominal_min_for_15min_manual_window']} / "
        f"{imp['required_nominal_min_for_30min_manual_window']} min.\n"
    )

    m2 = rep["model_2_tier3_ccf"]
    t3 = m2["tier3_benchmark"]
    ib = m2["independent_baseline"]
    print(
        f"[Model 2] Tier III ({t3['availability_pct']}%, {t3['max_downtime_h_yr']} h/yr) "
        f"vs 10-Genset Shared-Bus CCF"
    )
    print(
        f"  Independent (q_g={ib['single_genset_q']}): P(all 10 fail)={ib['p_all_10_fail_independent']}, "
        f"P(>=3 fail)={ib['p_bank_fail_ge3_independent']:.6f}; "
        f"IEC beta=0.05 CCF={ib['iec_beta_0_05_ccf_prob']} ({ib['iec_ccf_vs_all10_ratio']}x all-10 ind)"
    )
    for r in m2["paralleling_bus_ccf_sweep"]["rows"]:
        print(
            f"  - beta_bus={r['beta_bus']:.2f}: P_fail={r['p_demand_fail']:.5f} "
            f"({r['amplification_vs_ind_bank']}x ind bank) | "
            f"CP={r['expected_cp_downtime_h_yr']:.3f} h/yr ({r['effective_cp_avail_pct']:.4f}%, T3={r['beats_tier3_cp']}) | "
            f"Full={r['expected_full_downtime_h_yr']:.3f} h/yr ({r['effective_full_avail_pct']:.4f}%, T3={r['beats_tier3_full']})"
        )
    print()

    m3 = rep["model_3_control_vs_data_plane"]
    ab = m3["availability_bifurcation"]
    print("[Model 3] Control-Plane Hidden Series Coupling vs Edge Static Stability")
    print(
        f"  Single DC={ab['single_dc_avail_pct']}% ({ab['single_dc_downtime_h_yr']} h/yr) | "
        f"3-DC 2-of-3 HA={ab['ha_2of3_avail_pct']}% ({ab['ha_2of3_downtime_sec_yr']} s/yr)"
    )
    print(
        f"  Coupled CP (HA x PDX-04)={ab['coupled_cp_avail_pct']}% ({ab['coupled_cp_downtime_h_yr']} h/yr, "
        f"{ab['downtime_amplification_vs_2of3']}x worse than 2-of-3 HA)"
    )
    print(
        f"  Edge Static Stability Serving={ab['edge_static_stability_avail_pct']}% "
        f"(staleness window={ab['edge_config_staleness_window_h']} h)"
    )
    print("  Edge Log Spool Sizing (300 PoPs, 500 GB/PoP budget, 1.5x ingest drain):")
    for r in m3["edge_log_buffer_sizing"]["rows"]:
        print(
            f"  - {r['global_log_rate_gb_s']:>4.0f} GB/s: 6h13m={r['global_backlog_6h13m_tb']:>6.1f} TB, "
            f"40h41m={r['global_backlog_40h41m_pb']:>4.2f} PB ({r['per_pop_backlog_40h41m_gb']:>7.1f} GB/PoP), "
            f"500 GB fills in {r['pop_500gb_fill_time_h']:>5.2f} h (drop={r['log_drop_ratio_40h41m_pct']:>4.1f}%), "
            f"drain(500GB)={r['drain_time_for_500gb_spool_h']:>5.2f} h / drain(full)={r['drain_time_if_unbounded_h']:>4.1f} h"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-16 Cloudflare PDX-04 outage quantitative models")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()
    rep = build_report()
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print_human(rep)


if __name__ == "__main__":
    main()
