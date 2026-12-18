#!/usr/bin/env python3
"""Quantitative verification models for PM-14 (Roblox 2021 73-hour outage).

Standard library only. Run directly for a human-readable report or with --json
for machine-readable output.

Models:
  1. BoltDB 4.2 GiB space bloat & 7.8 MB freelist (~500x write amplification)
     vs NVMe sync write throughput and Raft election timeout collision.
  2. 64-core -> 128-core cross-NUMA lock contention under Gunther's Universal
     Scalability Law (USL) retrograde scaling.
  3. 18,000-server / 170,000-container cold-start backlog and single shared
     Consul cluster vs multi-cell blast radius comparison.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_boltdb_write_amplification() -> dict[str, Any]:
    """Model 1: BoltDB freelist bloat, ~500x write amp, and Raft timeout risk."""
    page_size_bytes = 4096
    pgid_bytes = 8  # uint64 in BoltDB / bbolt

    # Official Roblox postmortem figures (2022-01-20)
    disk_file_gib = 4.2
    live_data_mib = 489.0
    disk_file_mib = disk_file_gib * 1024.0  # 4300.8 MiB
    dead_space_mib = disk_file_mib - live_data_mib  # 3811.8 MiB

    total_pages = round((disk_file_mib * 1024 * 1024) / page_size_bytes)
    live_pages = round((live_data_mib * 1024 * 1024) / page_size_bytes)
    free_pages = total_pages - live_pages  # 975,821 pages (~1,000,000)

    space_amplification = disk_file_mib / live_data_mib
    dead_page_ratio_pct = (free_pages / total_pages) * 100.0

    freelist_bytes = free_pages * pgid_bytes  # 7,806,568 B
    freelist_mb_dec = freelist_bytes / 1_000_000.0  # 7.807 MB (official: 7.8 MB)
    freelist_mib = freelist_bytes / (1024.0 * 1024.0)  # 7.445 MiB

    # Normal Raft log append payload sizes (bytes)
    payload_scenarios = {}
    for kib in (4, 8, 16):
        payload_bytes = kib * 1024
        # Normal commit writes payload + ~2 meta/branch pages (8 KiB) overhead
        bloated_bytes = freelist_bytes + payload_bytes + 2 * page_size_bytes
        raw_amp = freelist_bytes / payload_bytes
        total_amp = bloated_bytes / payload_bytes
        payload_scenarios[f"{kib}KiB"] = {
            "payload_bytes": payload_bytes,
            "raw_freelist_amp_x": round(raw_amp, 1),
            "total_commit_amp_x": round(total_amp, 1),
        }

    # Illustrative NVMe sync commit throughput & bandwidth saturation (示意参数)
    # BoltDB tx.Commit writes dirty pages + full freelist + meta page with fdatasync barriers
    base_fsync_ms = 0.4  # illustrative NVMe single-barrier fdatasync latency
    nvme_profiles = []
    for bw_mb_s in (500.0, 1000.0, 2000.0):
        # Single 16 KiB normal commit vs bloated 7.81 MB commit
        normal_commit_ms = base_fsync_ms + (16.384 / 1000.0) / bw_mb_s * 1000.0
        # Two barriers (data+freelist, then meta page) in BoltDB durable commit
        bloated_commit_ms = (2 * base_fsync_ms) + (freelist_mb_dec / bw_mb_s) * 1000.0
        normal_max_cps = 1000.0 / normal_commit_ms
        bloated_max_cps = 1000.0 / bloated_commit_ms
        throughput_drop_x = normal_max_cps / bloated_max_cps
        nvme_profiles.append(
            {
                "nvme_sync_bw_mb_s": bw_mb_s,
                "normal_commit_ms": round(normal_commit_ms, 3),
                "bloated_commit_ms": round(bloated_commit_ms, 2),
                "normal_max_commits_per_s": round(normal_max_cps, 1),
                "bloated_max_commits_per_s": round(bloated_max_cps, 1),
                "throughput_drop_x": round(throughput_drop_x, 1),
            }
        )

    # Sustained write bandwidth demand at illustrative Raft commit rates (示意)
    bandwidth_demand = []
    for cps in (50, 100, 200, 300):
        normal_mb_s = (cps * 16_384) / 1_000_000.0
        bloated_mb_s = (cps * freelist_bytes) / 1_000_000.0
        bandwidth_demand.append(
            {
                "commits_per_s": cps,
                "normal_mb_s": round(normal_mb_s, 2),
                "bloated_mb_s": round(bloated_mb_s, 1),
            }
        )

    # Queueing latency collision with Raft election timeout (M/D/1 illustrative, 示意)
    # Using 500 MB/s effective sync write path (bloated_commit_ms = 16.41 ms -> mu = 60.93/s)
    # plus in-memory freelist O(N) scan / allocation stall (illustrative 10 ms) -> service_ms = 26.41 ms (mu = 37.86/s)
    service_ms_illustrative = 26.41
    mu = 1000.0 / service_ms_illustrative
    raft_default_election_timeout_ms = 1000.0
    queueing_points = []
    for rho in (0.50, 0.80, 0.90, 0.95, 0.98, 0.99):
        lam = rho * mu
        # M/D/1 mean response time: E[R] = S + (rho * S) / (2 * (1 - rho))
        # M/M/1 mean response time (high variance under GC/fsync jitter): E[R] = S / (1 - rho)
        md1_ms = service_ms_illustrative * (1.0 + rho / (2.0 * (1.0 - rho)))
        mm1_ms = service_ms_illustrative / (1.0 - rho)
        queueing_points.append(
            {
                "utilization_rho": rho,
                "arrival_commits_per_s": round(lam, 1),
                "md1_mean_ms": round(md1_ms, 1),
                "mm1_mean_ms": round(mm1_ms, 1),
                "exceeds_1000ms_raft_timeout_mm1": mm1_ms >= raft_default_election_timeout_ms,
            }
        )

    return {
        "inputs_verified": {
            "disk_file_gib": disk_file_gib,
            "live_data_mib": live_data_mib,
            "page_size_bytes": page_size_bytes,
            "pgid_bytes": pgid_bytes,
        },
        "space_and_freelist": {
            "disk_file_mib": round(disk_file_mib, 1),
            "dead_space_mib": round(dead_space_mib, 1),
            "total_pages": total_pages,
            "live_pages": live_pages,
            "free_pages": free_pages,
            "space_amplification_x": round(space_amplification, 2),
            "dead_page_ratio_pct": round(dead_page_ratio_pct, 2),
            "freelist_bytes": freelist_bytes,
            "freelist_mb_decimal": round(freelist_mb_dec, 3),
            "freelist_mib": round(freelist_mib, 3),
        },
        "write_amplification_by_payload": payload_scenarios,
        "nvme_profiles_illustrative": nvme_profiles,
        "bandwidth_demand_illustrative": bandwidth_demand,
        "raft_timeout_collision_illustrative": {
            "service_ms_with_freelist_scan": service_ms_illustrative,
            "service_rate_mu_per_s": round(mu, 2),
            "raft_default_election_timeout_ms": raft_default_election_timeout_ms,
            "points": queueing_points,
        },
    }


def usl_capacity(n: int, alpha: float, beta: float) -> float:
    """Gunther's Universal Scalability Law C(N)."""
    return n / (1.0 + alpha * (n - 1) + beta * n * (n - 1))


def model_usl_numa_contention() -> dict[str, Any]:
    """Model 2: 64-core -> 128-core cross-NUMA lock contention (USL retrograde scaling)."""
    # Illustrative parameters for shared Go channel lock contention (示意参数)
    alpha = 0.04  # 4% serial contention fraction
    beta_base = 0.0004  # baseline cache-line coherency cost (2-NUMA 64-core)
    beta_numa_128 = 0.0008  # elevated cross-socket coherency cost (4-NUMA 128-core)

    n_peak_base = math.sqrt((1.0 - alpha) / beta_base)
    c_peak_base = usl_capacity(round(n_peak_base), alpha, beta_base)

    curve = []
    for n in (1, 8, 16, 32, 49, 64, 96, 128):
        c_same_beta = usl_capacity(n, alpha, beta_base)
        eff_pct = (c_same_beta / n) * 100.0
        curve.append(
            {
                "cores_n": n,
                "usl_capacity_same_beta": round(c_same_beta, 2),
                "per_core_efficiency_pct": round(eff_pct, 1),
            }
        )

    c_64 = usl_capacity(64, alpha, beta_base)
    c_128_same_beta = usl_capacity(128, alpha, beta_base)
    c_128_numa = usl_capacity(128, alpha, beta_numa_128)

    drop_same_beta_pct = (c_128_same_beta - c_64) / c_64 * 100.0
    drop_numa_pct = (c_128_numa - c_64) / c_64 * 100.0

    # Relative lock-wait inflation (assuming equal offered concurrency saturating cores)
    latency_ratio_same_beta = c_64 / c_128_same_beta
    latency_ratio_numa = c_64 / c_128_numa

    return {
        "parameters_illustrative": {
            "alpha_contention": alpha,
            "beta_base_64c": beta_base,
            "beta_cross_numa_128c": beta_numa_128,
        },
        "peak_before_retrograde": {
            "n_peak_exact": round(n_peak_base, 2),
            "n_peak_int": round(n_peak_base),
            "c_peak": round(c_peak_base, 2),
        },
        "scaling_curve": curve,
        "upgrade_64_to_128_comparison": {
            "c_64": round(c_64, 2),
            "c_128_same_beta": round(c_128_same_beta, 2),
            "c_128_cross_numa": round(c_128_numa, 2),
            "throughput_change_same_beta_pct": round(drop_same_beta_pct, 1),
            "throughput_change_cross_numa_pct": round(drop_numa_pct, 1),
            "relative_wait_inflation_same_beta_x": round(latency_ratio_same_beta, 2),
            "relative_wait_inflation_cross_numa_x": round(latency_ratio_numa, 2),
        },
    }


def model_cold_start_and_cells() -> dict[str, Any]:
    """Model 3: 18,000 servers / 170,000 containers cold-start & cell isolation."""
    # Official Roblox scale figures
    servers = 18_000
    containers = 170_000
    dau = 50_000_000
    containers_per_server = containers / servers

    # Official timeline durations (UTC)
    # Core outage: 2021-10-28 23:35 UTC -> 2021-10-31 23:45 UTC = 72h 10m (4330 min)
    core_outage_minutes = 72 * 60 + 10
    # First anomaly: 2021-10-28 20:37 UTC -> 2021-10-31 23:45 UTC = 75h 08m (4508 min)
    total_incident_minutes = 75 * 60 + 8
    # Discovery & diagnosis (core outage -> Streaming disabled 10/30 22:51 UTC): 47h 16m
    diagnosis_minutes = 47 * 60 + 16
    # Recovery tail (10/30 22:51 UTC -> 10/31 23:45 UTC): 24h 54m
    recovery_tail_minutes = 24 * 60 + 54
    recovery_share_pct = (recovery_tail_minutes / core_outage_minutes) * 100.0

    # Illustrative cold-start control-plane write backlog (示意参数)
    writes_per_container_boot = 3  # service register + check register + Vault/KV bootstrap
    total_boot_writes = containers * writes_per_container_boot  # 510,000 writes
    retry_multiplier = 4.0  # illustrative client retry amplification under 2s timeout

    healthy_wps = 1000.0  # healthy single Consul Raft cluster commit rate
    degraded_wps = 60.0  # bloated BoltDB / Streaming contended commit rate

    healthy_drain_min = (total_boot_writes / healthy_wps) / 60.0
    degraded_no_retry_hr = (total_boot_writes / degraded_wps) / 3600.0
    degraded_with_retry_hr = (total_boot_writes * retry_multiplier / degraded_wps) / 3600.0

    # Staged wave bring-up model (illustrative 5 waves with cache soak, 示意)
    # Waves: 5%, 15%, 30%, 60%, 100% cumulative capacity; each wave soak ~1.5h + ramp
    waves_pct = [5, 15, 30, 60, 100]
    soak_hours_per_wave = 1.5
    staged_total_hours = len(waves_pct) * soak_hours_per_wave
    # Compare with actual 10/31 12:00 UTC -> 23:45 UTC = 11.75 h (11h 45m)
    actual_ramp_hours = 11.75

    # Single shared cluster vs multi-cell isolation comparison
    cell_scenarios = []
    for num_cells in (1, 4, 8, 16):
        c_servers = servers / num_cells
        c_containers = containers / num_cells
        c_dau = dau / num_cells
        c_boot_writes = total_boot_writes / num_cells
        blast_radius_pct = 100.0 / num_cells
        # Assuming BoltDB WAL growth scales linearly with per-cell container churn
        bloat_time_extension_x = float(num_cells)
        cell_scenarios.append(
            {
                "cells": num_cells,
                "blast_radius_pct": round(blast_radius_pct, 2),
                "servers_per_cell": round(c_servers),
                "containers_per_cell": round(c_containers),
                "dau_per_cell_millions": round(c_dau / 1_000_000.0, 2),
                "boot_writes_per_cell": round(c_boot_writes),
                "wal_bloat_time_extension_x": bloat_time_extension_x,
            }
        )

    return {
        "scale_verified": {
            "servers": servers,
            "containers": containers,
            "dau": dau,
            "containers_per_server": round(containers_per_server, 2),
        },
        "timeline_breakdown_verified": {
            "core_outage_hours": round(core_outage_minutes / 60.0, 2),
            "core_outage_hhmm": "72h10m",
            "total_incident_hours": round(total_incident_minutes / 60.0, 2),
            "total_incident_hhmm": "75h08m",
            "diagnosis_hours": round(diagnosis_minutes / 60.0, 2),
            "diagnosis_hhmm": "47h16m",
            "recovery_tail_hours": round(recovery_tail_minutes / 60.0, 2),
            "recovery_tail_hhmm": "24h54m",
            "recovery_share_of_core_outage_pct": round(recovery_share_pct, 1),
            "actual_staged_ramp_hours": actual_ramp_hours,
        },
        "cold_start_backlog_illustrative": {
            "writes_per_container_boot": writes_per_container_boot,
            "total_boot_writes": total_boot_writes,
            "healthy_wps": healthy_wps,
            "degraded_wps": degraded_wps,
            "retry_multiplier": retry_multiplier,
            "healthy_drain_minutes": round(healthy_drain_min, 1),
            "degraded_no_retry_hours": round(degraded_no_retry_hr, 2),
            "degraded_with_retry_hours": round(degraded_with_retry_hr, 2),
            "staged_5wave_soak_hours": staged_total_hours,
        },
        "cell_isolation_comparison": cell_scenarios,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-14 Roblox 2021 quantitative models")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    result = {
        "chapter": "PM-14",
        "incident": "Roblox 2021-10-28..10-31 73-hour Consul/BoltDB Outage",
        "model_1_boltdb_write_amplification": model_boltdb_write_amplification(),
        "model_2_usl_numa_contention": model_usl_numa_contention(),
        "model_3_cold_start_and_cells": model_cold_start_and_cells(),
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    m1 = result["model_1_boltdb_write_amplification"]
    sf = m1["space_and_freelist"]
    print("=== PM-14 Model 1: BoltDB Freelist Bloat & ~500x Write Amplification ===")
    print(
        f"Disk file: {sf['disk_file_mib']} MiB (4.2 GiB) | Live data: 489.0 MiB | "
        f"Dead space: {sf['dead_space_mib']} MiB ({sf['dead_page_ratio_pct']}%, "
        f"space amp {sf['space_amplification_x']}x)"
    )
    print(
        f"Free 4 KiB pages: {sf['free_pages']:,} / {sf['total_pages']:,} | "
        f"Freelist size: {sf['freelist_mb_decimal']} MB ({sf['freelist_mib']} MiB)"
    )
    for k, v in m1["write_amplification_by_payload"].items():
        print(
            f"  Payload {k}: raw freelist amp = {v['raw_freelist_amp_x']}x, "
            f"total commit amp = {v['total_commit_amp_x']}x"
        )
    print("NVMe sync write profiles (illustrative):")
    for p in m1["nvme_profiles_illustrative"]:
        print(
            f"  BW {p['nvme_sync_bw_mb_s']:6.0f} MB/s: normal {p['normal_commit_ms']} ms "
            f"({p['normal_max_commits_per_s']}/s) -> bloated {p['bloated_commit_ms']} ms "
            f"({p['bloated_max_commits_per_s']}/s), {p['throughput_drop_x']}x drop"
        )
    print("Sustained Raft WAL write bandwidth demand (illustrative):")
    for b in m1["bandwidth_demand_illustrative"]:
        print(
            f"  {b['commits_per_s']:3d} commits/s: normal {b['normal_mb_s']:5.2f} MB/s -> "
            f"bloated {b['bloated_mb_s']:6.1f} MB/s"
        )
    print("Raft 1000 ms election timeout collision (illustrative M/D/1 & M/M/1):")
    for pt in m1["raft_timeout_collision_illustrative"]["points"]:
        flag = "TIMEOUT" if pt["exceeds_1000ms_raft_timeout_mm1"] else "ok"
        print(
            f"  rho={pt['utilization_rho']:.2f} ({pt['arrival_commits_per_s']:4.1f}/s): "
            f"M/D/1={pt['md1_mean_ms']:6.1f} ms, M/M/1={pt['mm1_mean_ms']:6.1f} ms [{flag}]"
        )

    m2 = result["model_2_usl_numa_contention"]
    u = m2["upgrade_64_to_128_comparison"]
    pk = m2["peak_before_retrograde"]
    print("\n=== PM-14 Model 2: 64-core -> 128-core Cross-NUMA USL Retrograde Scaling (illustrative) ===")
    print(f"USL peak before retrograde: N_peak = {pk['n_peak_exact']} (~{pk['n_peak_int']} cores), C_peak = {pk['c_peak']}")
    print(
        f"C(64) = {u['c_64']} -> C(128, same beta) = {u['c_128_same_beta']} "
        f"({u['throughput_change_same_beta_pct']}%, wait {u['relative_wait_inflation_same_beta_x']}x)"
    )
    print(
        f"C(64) = {u['c_64']} -> C(128, cross-NUMA 2x beta) = {u['c_128_cross_numa']} "
        f"({u['throughput_change_cross_numa_pct']}%, wait {u['relative_wait_inflation_cross_numa_x']}x)"
    )

    m3 = result["model_3_cold_start_and_cells"]
    tb = m3["timeline_breakdown_verified"]
    cs = m3["cold_start_backlog_illustrative"]
    print("\n=== PM-14 Model 3: 18,000 Servers / 170,000 Containers Cold Start & Cell Isolation ===")
    print(
        f"Core outage: {tb['core_outage_hhmm']} ({tb['core_outage_hours']} h) = "
        f"diagnosis {tb['diagnosis_hhmm']} + recovery tail {tb['recovery_tail_hhmm']} "
        f"({tb['recovery_share_of_core_outage_pct']}% of outage)"
    )
    print(
        f"Cold-start writes: {cs['total_boot_writes']:,} | healthy drain: {cs['healthy_drain_minutes']} min | "
        f"degraded no-retry: {cs['degraded_no_retry_hours']} h | "
        f"degraded 4x-retry: {cs['degraded_with_retry_hours']} h"
    )
    for cell in m3["cell_isolation_comparison"]:
        print(
            f"  Cells={cell['cells']:2d}: blast={cell['blast_radius_pct']:6.2f}%, "
            f"servers/cell={cell['servers_per_cell']:5d}, containers/cell={cell['containers_per_cell']:6d}, "
            f"DAU/cell={cell['dau_per_cell_millions']:5.2f}M, WAL bloat ext={cell['wal_bloat_time_extension_x']:.0f}x"
        )


if __name__ == "__main__":
    main()
