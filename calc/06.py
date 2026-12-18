#!/usr/bin/env python3
"""Quantitative verification models for PM-06 (AWS S3 us-east-1 2017-02-28 Outage).

Pure Python 3 standard library. Run directly for a human-readable summary, or pass
`--json` for structured machine-readable output.

Primary-source anchors (AWS official postmortem https://aws.amazon.com/message/41926/):
- Trigger: 2017-02-28 09:37 PST (17:37 UTC) mistyped playbook command removes excess capacity
  from both the index subsystem and the placement subsystem in US-EAST-1.
- SHD blind window: 09:37 PST to 11:37 PST (17:37 to 19:37 UTC) = 120 min (2 h 00 min)
  unable to update individual service statuses due to SHD admin console dependency on S3.
- Index partial recovery (GET/LIST/DELETE begin serving): 12:26 PST (20:26 UTC) = T+169 min.
- Index full recovery (GET/LIST/DELETE normal): 13:18 PST (21:18 UTC) = T+221 min (3 h 41 min).
- Placement full recovery (PUT normal, serial after index): 13:54 PST (21:54 UTC) = T+257 min (4 h 17 min).

All microscopic workload/fleet parameters not disclosed by AWS are explicitly marked as
illustrative.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_cold_restart_and_cells() -> dict[str, Any]:
    """Model 1: Large-scale metadata cold-restart scan vs cell-based partitioning."""
    # Primary-source timing anchors (minutes from 17:37 UTC / 09:37 PST)
    t_shd_restored_min = 120.0  # 09:37 -> 11:37 PST
    t_index_partial_min = 169.0  # 09:37 -> 12:26 PST
    t_index_full_min = 221.0  # 09:37 -> 13:18 PST
    t_placement_full_min = 257.0  # 09:37 -> 13:54 PST
    t_placement_tail_min = t_placement_full_min - t_index_full_min  # 36.0 min
    t_placement_from_partial_min = t_placement_full_min - t_index_partial_min  # 88.0 min
    shd_blind_pct_of_outage = (t_shd_restored_min / t_placement_full_min) * 100.0

    # Illustrative physical calibration for 2017 us-east-1 monolithic index cold restart
    # Decomposed into:
    #   T_index(M, N) = T_init + T_local_scan(M/N) + T_straggler_coord(N)
    # where:
    #   - T_init: process bootstrap & cluster membership formation (12.0 min)
    #   - T_local_scan: per-node metadata checksum & cross-reference scan at effective rate B_eff
    #   - T_straggler_coord: global cross-partition integrity reconciliation & straggler tail
    #     modeled as c_coord * ln(N) + c_sync * (N / 100)
    t_init_min = 12.0
    mono_metadata_tib = 480.0  # Illustrative regional index metadata volume (TiB)
    mono_nodes = 1000  # Illustrative regional index verification workers
    b_eff_mib_s = 45.0  # Illustrative effective metadata integrity check rate per node (MiB/s)

    mib_per_tib = 1024.0 * 1024.0
    per_node_tib_mono = mono_metadata_tib / mono_nodes  # 0.48 TiB = 491.52 GiB per node
    t_scan_mono_min = (per_node_tib_mono * mib_per_tib) / (b_eff_mib_s * 60.0)
    # Calibrate global coordination & straggler tail so T_index_mono == 221.0 min
    t_coord_mono_min = t_index_full_min - t_init_min - t_scan_mono_min

    # Early-era baseline (when full cold restart was last exercised years prior, illustrative 8x smaller
    # metadata density per node and 5x fewer nodes: 12 TiB across 200 nodes)
    early_metadata_tib = 12.0
    early_nodes = 200
    per_node_tib_early = early_metadata_tib / early_nodes  # 0.06 TiB per node
    t_scan_early_min = (per_node_tib_early * mib_per_tib) / (b_eff_mib_s * 60.0)
    t_coord_early_min = t_coord_mono_min * (
        (early_nodes * math.log2(early_nodes)) / (mono_nodes * math.log2(mono_nodes))
    )
    t_index_early_min = t_init_min + t_scan_early_min + t_coord_early_min

    # Cell-based architecture comparison:
    # Crucial physical honesty: splitting into K cells without capping per-node metadata density
    # only shrinks coordination/straggler overhead and blast radius (1/K); true cell-based design
    # BOTH caps per-cell metadata density (e.g., 1/4 of uncapped monolithic density via horizontal
    # cell addition) AND shrinks the per-cell coordination domain to N_cell nodes.
    density_cap_factor = 0.20  # Illustrative cell ceiling caps per-node metadata to 20% of uncapped 2017 level
    cell_configs = []
    for k_cells in [1, 4, 16, 64]:
        blast_radius_pct = 100.0 / k_cells
        if k_cells == 1:
            t_scan = t_scan_mono_min
            t_coord = t_coord_mono_min
            t_index = t_index_full_min
            t_place_tail = t_placement_tail_min
        else:
            # Each cell keeps bounded node pool & bounded per-node metadata density
            n_cell = max(25, round(mono_nodes / k_cells))
            t_scan = t_scan_mono_min * density_cap_factor
            t_coord = t_coord_mono_min * (
                (n_cell * math.log2(n_cell)) / (mono_nodes * math.log2(mono_nodes))
            )
            t_index = (t_init_min * 0.5) + t_scan + t_coord  # faster bounded cell bootstrap (6 min)
            t_place_tail = t_placement_tail_min * (0.25 + 0.75 * (n_cell / mono_nodes))

        t_total = t_index + t_place_tail
        equiv_region_outage_min = t_total * (blast_radius_pct / 100.0)
        reduction_vs_mono_x = t_placement_full_min / equiv_region_outage_min

        cell_configs.append(
            {
                "cells": k_cells,
                "blast_radius_pct": round(blast_radius_pct, 2),
                "index_recovery_min": round(t_index, 1),
                "placement_tail_min": round(t_place_tail, 1),
                "cell_full_recovery_min": round(t_total, 1),
                "equiv_region_outage_min": round(equiv_region_outage_min, 2),
                "region_impact_reduction_x": round(reduction_vs_mono_x, 1),
            }
        )

    return {
        "model": "cold_restart_and_cells",
        "primary_source_anchors": {
            "shd_blind_window_min": t_shd_restored_min,
            "shd_blind_pct_of_outage": round(shd_blind_pct_of_outage, 1),
            "index_partial_recovery_min": t_index_partial_min,
            "index_full_recovery_min": t_index_full_min,
            "placement_full_recovery_min": t_placement_full_min,
            "placement_tail_after_index_full_min": t_placement_tail_min,
            "placement_window_from_index_partial_min": t_placement_from_partial_min,
        },
        "illustrative_inputs": {
            "t_init_min": t_init_min,
            "mono_metadata_tib": mono_metadata_tib,
            "mono_nodes": mono_nodes,
            "per_node_gib_mono": round(per_node_tib_mono * 1024.0, 2),
            "b_eff_mib_s": b_eff_mib_s,
            "early_metadata_tib": early_metadata_tib,
            "early_nodes": early_nodes,
            "cell_density_cap_factor": density_cap_factor,
        },
        "results": {
            "mono_scan_min": round(t_scan_mono_min, 1),
            "mono_coord_straggler_min": round(t_coord_mono_min, 1),
            "early_era_cold_restart_min": round(t_index_early_min, 1),
            "growth_slowdown_factor_x": round(t_index_full_min / t_index_early_min, 1),
            "cell_comparison": cell_configs,
        },
    }


def model_fanout_cascade_and_backlog() -> dict[str, Any]:
    """Model 2: Cross-service dependency fan-out availability & post-outage backlog drain."""
    minutes_per_year = 365.25 * 24.0 * 60.0  # 525,960 min
    outage_min = 257.0  # Primary-source anchor: 09:37 -> 13:54 PST

    # Error budget math
    four_nines_budget_min = minutes_per_year * (1.0 - 0.9999)  # 52.596 min
    three_five_nines_budget_min = minutes_per_year * (1.0 - 0.9995)  # 262.98 min
    budget_consumed_four_nines_x = outage_min / four_nines_budget_min
    single_region_annual_avail_pct = (1.0 - outage_min / minutes_per_year) * 100.0

    # Cross-service availability cascade:
    # Consider an application calling D distinct services in us-east-1 (e.g., S3 direct, EC2 launch,
    # EBS snapshot restore, Lambda, SHD status) that ALL share a hard dependency on S3 us-east-1.
    p_s3_down = outage_min / minutes_per_year  # ~4.886e-4
    p_each_service_own_down = 1e-4  # Illustrative 99.99% intrinsic service unavailability

    # Naive independence assumption vs true common-mode coupling (beta-factor / shared hub)
    fanout_rows = []
    for d_services in [1, 2, 4, 6]:
        # Serial dependency chain of D services sharing S3 us-east-1 as common dependency:
        # P(chain up) = (1 - p_s3_down) * (1 - p_own)^D
        avail_serial_with_shared_s3 = (1.0 - p_s3_down) * ((1.0 - p_each_service_own_down) ** d_services)
        downtime_serial_min = (1.0 - avail_serial_with_shared_s3) * minutes_per_year

        # Parallel "redundant" services that secretly share S3 us-east-1 (pseudo-redundancy):
        # Naive engineer thinks P(all down) = (p_own + p_s3)^D
        p_naive_parallel_down = (p_each_service_own_down + p_s3_down) ** d_services
        # True P(all down) = p_s3_down + (1 - p_s3_down) * (p_own^D)
        p_true_parallel_down = p_s3_down + (1.0 - p_s3_down) * (p_each_service_own_down ** d_services)

        fanout_rows.append(
            {
                "d_services": d_services,
                "serial_avail_pct": round(avail_serial_with_shared_s3 * 100.0, 5),
                "serial_annual_downtime_min": round(downtime_serial_min, 1),
                "naive_parallel_downtime_min": round(p_naive_parallel_down * minutes_per_year, 6),
                "true_shared_s3_parallel_downtime_min": round(p_true_parallel_down * minutes_per_year, 1),
            }
        )

    # Multi-region active-active failover (e.g., SHD or tenant app across 2 independent regions)
    # With residual global common-mode beta = 0.05 (e.g., global control plane / config push)
    beta_global = 0.05
    p_dual_region_indep = p_s3_down ** 2
    p_dual_region_realistic = beta_global * p_s3_down + (1.0 - beta_global) * (p_s3_down ** 2)
    dual_region_realistic_min = p_dual_region_realistic * minutes_per_year

    # Post-recovery backlog drain model (fluid queue)
    # T_drain = (r * rho / (1 - rho)) * T_out
    # where r = retained backlog fraction during outage (after client timeouts/shedding)
    retained_frac = 0.35  # Illustrative 35% of work queued/retried (async pipelines, EC2/Lambda events)
    backlog_cap_min_work = 15.0  # Illustrative bounded queue cap (max 15 min of arrival work retained)
    drain_rows = []
    for rho in [0.40, 0.50, 0.60, 0.70, 0.80]:
        t_drain_unbounded = (retained_frac * rho / (1.0 - rho)) * outage_min
        t_drain_capped = (backlog_cap_min_work * rho) / (1.0 - rho)
        drain_rows.append(
            {
                "utilization_rho": rho,
                "unbounded_drain_min": round(t_drain_unbounded, 1),
                "total_customer_visible_min": round(outage_min + t_drain_unbounded, 1),
                "capped_queue_drain_min": round(t_drain_capped, 1),
            }
        )

    return {
        "model": "fanout_cascade_and_backlog",
        "primary_source_anchors": {
            "outage_duration_min": outage_min,
            "minutes_per_year": minutes_per_year,
        },
        "illustrative_inputs": {
            "p_each_service_own_down": p_each_service_own_down,
            "beta_global_common_mode": beta_global,
            "retained_backlog_fraction_r": retained_frac,
            "bounded_queue_cap_min_work": backlog_cap_min_work,
        },
        "results": {
            "four_nines_annual_budget_min": round(four_nines_budget_min, 2),
            "three_five_nines_annual_budget_min": round(three_five_nines_budget_min, 2),
            "four_nines_budget_consumed_x": round(budget_consumed_four_nines_x, 2),
            "single_region_max_annual_avail_pct": round(single_region_annual_avail_pct, 4),
            "dual_region_indep_downtime_min": round(p_dual_region_indep * minutes_per_year, 4),
            "dual_region_realistic_downtime_min": round(dual_region_realistic_min, 2),
            "dual_region_improvement_x": round(outage_min / dual_region_realistic_min, 1),
            "fanout_table": fanout_rows,
            "backlog_drain_table": drain_rows,
        },
    }


def model_cli_blast_radius() -> dict[str, Any]:
    """Model 3: Unbounded removal CLI vs rate-limited & floor-guarded CLI."""
    # Illustrative fleet parameters anchored to AWS's remediation:
    # "remove capacity more slowly" + "prevent capacity from being removed when it will
    # take any subsystem below its minimum required capacity level"
    fleet_total = 1000  # Illustrative servers in impacted subsystem pool
    min_viable_floor = 600  # 60% minimum capacity before mandatory full cold restart
    hard_guard_floor = 750  # 75% CLI hard stop (150-server safety buffer above crash floor)
    intended_remove = 10  # 1% small billing-debug removal
    typo_target_remove = 550  # 55% mistyped argument (drops remaining to 450 < 600)
    operator_abort_min = 5.0  # Illustrative time for human/alert to detect anomaly and abort

    safety_margin_servers = fleet_total - min_viable_floor  # 400 servers
    typo_amplification_x = typo_target_remove / intended_remove  # 55.0x

    # Scenario A: 2017 Unbounded CLI (no rate limit, no floor guard, ~550 servers/min bulk drain)
    rate_unbounded = 550.0  # servers/min (entire batch executed within ~1 min)
    time_to_breach_unbounded_s = (safety_margin_servers / rate_unbounded) * 60.0
    removed_unbounded = min(typo_target_remove, int(rate_unbounded * operator_abort_min))
    remaining_unbounded = fleet_total - removed_unbounded
    restart_triggered_unbounded = remaining_unbounded < min_viable_floor

    # Scenario B: Rate-limited CLI only (R_max = 10 servers/min = 1% fleet/min, no floor guard)
    rate_limited = 10.0  # servers/min
    time_to_breach_limited_min = safety_margin_servers / rate_limited  # 40.0 min
    removed_limited_with_abort = min(typo_target_remove, int(rate_limited * operator_abort_min))
    remaining_limited_with_abort = fleet_total - removed_limited_with_abort
    restart_triggered_limited = remaining_limited_with_abort < min_viable_floor

    # Scenario C: Rate-limited + Hard Floor Guard (750) + Single-Invocation Batch Cap (25 = 2.5%)
    max_batch_cap = 25
    removed_guarded_no_abort = min(typo_target_remove, max_batch_cap, fleet_total - hard_guard_floor)
    remaining_guarded = fleet_total - removed_guarded_no_abort
    # Even if an automated loop repeats commands without human intervention, floor guard stops at 750
    max_removable_before_floor = fleet_total - hard_guard_floor
    restart_triggered_guarded = (fleet_total - max_removable_before_floor) < min_viable_floor

    return {
        "model": "cli_blast_radius",
        "illustrative_inputs": {
            "fleet_total_servers": fleet_total,
            "min_viable_floor_servers": min_viable_floor,
            "hard_guard_floor_servers": hard_guard_floor,
            "intended_remove_servers": intended_remove,
            "typo_target_remove_servers": typo_target_remove,
            "operator_abort_min": operator_abort_min,
            "rate_unbounded_per_min": rate_unbounded,
            "rate_limited_per_min": rate_limited,
            "single_batch_cap_servers": max_batch_cap,
        },
        "results": {
            "safety_margin_servers": safety_margin_servers,
            "typo_scope_amplification_x": round(typo_amplification_x, 1),
            "unbounded_time_to_breach_s": round(time_to_breach_unbounded_s, 1),
            "unbounded_removed": removed_unbounded,
            "unbounded_remaining": remaining_unbounded,
            "unbounded_triggers_full_restart": restart_triggered_unbounded,
            "rate_limited_time_to_breach_min": round(time_to_breach_limited_min, 1),
            "rate_limited_removed_at_5min_abort": removed_limited_with_abort,
            "rate_limited_remaining_at_5min_abort": remaining_limited_with_abort,
            "rate_limited_triggers_full_restart": restart_triggered_limited,
            "guarded_removed_single_call": removed_guarded_no_abort,
            "guarded_remaining_single_call": remaining_guarded,
            "guarded_blast_radius_reduction_x": round(removed_unbounded / removed_guarded_no_abort, 1),
            "guarded_max_removable_by_floor": max_removable_before_floor,
            "guarded_floor_prevents_restart": not restart_triggered_guarded,
        },
    }


def run_all() -> dict[str, Any]:
    return {
        "chapter": "PM-06",
        "incident": "AWS S3 us-east-1 2017-02-28 Outage",
        "models": [
            model_cold_restart_and_cells(),
            model_fanout_cascade_and_backlog(),
            model_cli_blast_radius(),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PM-06 quantitative verification models.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    payload = run_all()
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-06: AWS S3 us-east-1 2017-02-28 Outage Quantitative Models ===\n")

    m1 = payload["models"][0]
    a1 = m1["primary_source_anchors"]
    r1 = m1["results"]
    print("[Model 1] Metadata Cold-Restart Verification vs Cell-Based Partitioning")
    print(
        f"  Primary anchors: SHD blind={a1['shd_blind_window_min']:.0f} min ({a1['shd_blind_pct_of_outage']}% of outage), "
        f"index partial={a1['index_partial_recovery_min']:.0f} min, index full={a1['index_full_recovery_min']:.0f} min, "
        f"placement full={a1['placement_full_recovery_min']:.0f} min (+{a1['placement_tail_after_index_full_min']:.0f} min tail)"
    )
    print(
        f"  Monolithic 2017 calibration (480 TiB / 1000 nodes @ 45 MiB/s): "
        f"init=12.0 + scan={r1['mono_scan_min']} + coord/straggler={r1['mono_coord_straggler_min']} = 221.0 min"
    )
    print(
        f"  Early-era baseline (12 TiB / 200 nodes): {r1['early_era_cold_restart_min']} min "
        f"({r1['growth_slowdown_factor_x']}x slower in 2017)"
    )
    for row in r1["cell_comparison"]:
        print(
            f"    Cells={row['cells']:2d} | blast={row['blast_radius_pct']:6.2f}% | "
            f"index={row['index_recovery_min']:5.1f}m + place={row['placement_tail_min']:4.1f}m = {row['cell_full_recovery_min']:5.1f}m | "
            f"equiv_region={row['equiv_region_outage_min']:6.2f}m ({row['region_impact_reduction_x']:5.1f}x reduction)"
        )
    print()

    m2 = payload["models"][1]
    r2 = m2["results"]
    print("[Model 2] Cross-Service Fan-Out Availability Cascade & Backlog Drain")
    print(
        f"  257 min outage consumes {r2['four_nines_budget_consumed_x']}x of 99.99% annual budget "
        f"({r2['four_nines_annual_budget_min']} min/yr); max annual single-region avail={r2['single_region_max_annual_avail_pct']}%"
    )
    print(
        f"  Dual-region active-active: ideal indep={r2['dual_region_indep_downtime_min']} min/yr, "
        f"realistic (beta=0.05)={r2['dual_region_realistic_downtime_min']} min/yr ({r2['dual_region_improvement_x']}x improvement)"
    )
    print("  Shared-S3 dependency fan-out (D services, own unavailability 1e-4):")
    for row in r2["fanout_table"]:
        print(
            f"    D={row['d_services']} | serial_avail={row['serial_avail_pct']:.5f}% ({row['serial_annual_downtime_min']:5.1f}m/yr) | "
            f"naive_parallel={row['naive_parallel_downtime_min']:.6f}m vs true_shared_S3={row['true_shared_s3_parallel_downtime_min']:5.1f}m/yr"
        )
    print("  Post-recovery backlog drain (r=0.35 retained during 257 min outage):")
    for row in r2["backlog_drain_table"]:
        print(
            f"    rho={row['utilization_rho']:.2f} | unbounded_drain={row['unbounded_drain_min']:5.1f}m "
            f"(total visible={row['total_customer_visible_min']:5.1f}m) | 15m-capped_drain={row['capped_queue_drain_min']:4.1f}m"
        )
    print()

    m3 = payload["models"][2]
    r3 = m3["results"]
    print("[Model 3] Capacity-Removal CLI Blast Radius (Unbounded vs Rate-Limited + Floor Guard)")
    print(
        f"  Fleet=1000, crash_floor=600 (margin={r3['safety_margin_servers']}), "
        f"intended=10, typo=550 ({r3['typo_scope_amplification_x']}x scope amplification)"
    )
    print(
        f"  Unbounded CLI (550/min): breaches crash floor in {r3['unbounded_time_to_breach_s']} s, "
        f"removed={r3['unbounded_removed']}, remaining={r3['unbounded_remaining']} -> restart={r3['unbounded_triggers_full_restart']}"
    )
    print(
        f"  Rate-limited CLI (10/min): time to crash floor={r3['rate_limited_time_to_breach_min']} min, "
        f"removed at 5-min abort={r3['rate_limited_removed_at_5min_abort']}, remaining={r3['rate_limited_remaining_at_5min_abort']} -> restart={r3['rate_limited_triggers_full_restart']}"
    )
    print(
        f"  Rate-limited + Floor(750) + BatchCap(25): single-call removed={r3['guarded_removed_single_call']}, "
        f"remaining={r3['guarded_remaining_single_call']} ({r3['guarded_blast_radius_reduction_x']}x smaller blast), "
        f"floor prevents restart even with zero human abort={r3['guarded_floor_prevents_restart']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
