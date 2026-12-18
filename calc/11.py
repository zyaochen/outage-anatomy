#!/usr/bin/env python3
"""PM-11 Quantitative Verification Script: GitHub 2018-10-21 43s Optical Flap -> 24h11m MySQL Split-Brain.

Pure Python 3 standard library. Supports `--json` for machine-readable output.
All architectural/workload parameters not published in GitHub's 2018-10-30 postmortem
are explicitly labeled as illustrative (示意参数).
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_1_partition_collision() -> dict[str, Any]:
    """Model 1: 43-second partition window vs Orchestrator detection & failover timeout collision."""
    t_partition_s = 43.0  # Official GitHub postmortem: 43 seconds network partition

    # Illustrative Orchestrator HA + MySQL failover parameters (示意参数)
    t_raft_election_s = 3.0       # Raft leader step-down / re-election across West + Cloud quorum
    t_poll_interval_s = 5.0       # InstancePollSeconds (openark/orchestrator default = 5s)
    n_confirm_polls = 3           # Consecutive failed polls before declaring dead master
    t_detect_s = n_confirm_polls * t_poll_interval_s  # 15.0 s
    t_promote_s = 6.0             # Candidate election + STOP SLAVE / RESET SLAVE ALL
    t_route_switch_s = 4.0        # Service discovery / DNS / proxy routing update
    t_baseline_trigger_s = (
        t_raft_election_s + t_detect_s + t_promote_s + t_route_switch_s
    )  # 28.0 s

    # Margin inside the 43s window
    t_promoted_before_heal_s = t_partition_s - t_baseline_trigger_s  # 15.0 s

    # Sensitivity sweep over cross-region hold-down (grace delay) T_hold
    hold_scenarios = [
        ("baseline_no_hold", 0.0),
        ("short_hold_30s", 30.0),
        ("medium_hold_60s", 60.0),
        ("conservative_hold_120s", 120.0),
        ("strict_hold_300s", 300.0),
    ]
    sweep = []
    # Illustrative optical flap duration model: Exponential tail with mean 25s (示意参数)
    mean_flap_s = 25.0
    for name, t_hold in hold_scenarios:
        t_total = t_baseline_trigger_s + t_hold
        collides_43s = t_total < t_partition_s
        # Probability a random transient flap exceeds t_total (false-failover probability)
        p_false_failover = math.exp(-t_total / mean_flap_s)
        sweep.append(
            {
                "scenario": name,
                "t_hold_s": t_hold,
                "t_total_failover_s": t_total,
                "collides_with_43s_partition": collides_43s,
                "margin_vs_43s_s": round(t_total - t_partition_s, 1),
                "illustrative_p_false_failover_pct": round(p_false_failover * 100.0, 4),
            }
        )

    # Quorum arithmetic: 5-node Orchestrator Raft cluster across 3 failure domains
    # e.g. 2 nodes in US-East Primary DC, 2 nodes in US-West DC, 1 node in US-East Public Cloud
    quorum_topology = {
        "total_nodes": 5,
        "quorum_size": 3,
        "us_east_primary_dc_nodes": 2,
        "us_west_dc_nodes": 2,
        "us_east_cloud_nodes": 1,
        "isolated_us_east_nodes": 2,
        "remaining_west_plus_cloud_nodes": 3,
        "west_cloud_holds_quorum": (2 + 1) >= 3,
        "east_dc_loses_quorum": 2 < 3,
    }

    return {
        "t_partition_official_s": t_partition_s,
        "illustrative_params": {
            "t_raft_election_s": t_raft_election_s,
            "t_poll_interval_s": t_poll_interval_s,
            "n_confirm_polls": n_confirm_polls,
            "t_detect_s": t_detect_s,
            "t_promote_s": t_promote_s,
            "t_route_switch_s": t_route_switch_s,
            "mean_transient_flap_s": mean_flap_s,
        },
        "t_baseline_trigger_s": t_baseline_trigger_s,
        "t_promoted_before_heal_s": t_promoted_before_heal_s,
        "quorum_topology": quorum_topology,
        "hold_down_sweep": sweep,
    }


def model_2_restore_bottleneck() -> dict[str, Any]:
    """Model 2: 5 TB MySQL backup restore time across Cloud Object Store vs US-West Direct vs Local."""
    # Official benchmarks from GitHub 2018-10-30 postmortem:
    # - Cluster sizes: hundreds of GB to nearly 5 TB
    # - Backup frequency: every 4 hours to public cloud object store
    # - Recovery started: 00:41 UTC; partial completion & direct-stream switch: 06:51 UTC (6.17 h)
    # - All primaries cut back to US-East: 11:12 UTC (10.52 h from 00:41 UTC)
    # - Read replicas caught up after 13:15 UTC peak lag reversal & US-East public cloud offload:
    #   16:24 UTC (5.20 h = 5 h 12 min)
    # - Backlog drain (>5M Webhooks with ~200k TTL drops + 80k Pages builds):
    #   16:45 to 23:03 UTC (6.30 h = 6 h 18 min); total incident 24.18 h (24 h 11 min)
    size_raw_gb = 5000.0            # 5.0 TB logical data directory (decimal GB)
    compression_ratio = 0.35        # Illustrative InnoDB zstd/gzip backup ratio -> 1,750 GB compressed
    size_comp_gb = size_raw_gb * compression_ratio

    # Path A: Cloud Object Store staged restore (download -> checksum -> decompress/load -> prepare -> binlog)
    cloud_dl_mb_s = 150.0           # ~1.2 Gbps effective cloud egress per host (示意)
    checksum_mb_s = 500.0           # SHA256/CRC verify speed on compressed archive (示意)
    decomp_write_mb_s = 300.0       # Decompress + random/seq write to storage (示意)
    t_a_dl_h = (size_comp_gb * 1000.0) / cloud_dl_mb_s / 3600.0
    t_a_verify_h = (size_comp_gb * 1000.0) / checksum_mb_s / 3600.0
    t_a_decomp_h = (size_raw_gb * 1000.0) / decomp_write_mb_s / 3600.0
    t_a_prepare_h = 0.75            # xtrabackup --apply-log / InnoDB crash recovery (示意)
    t_a_binlog_lag_h = 6.0          # ~4h backup age + ~2h elapsed incident writes (示意)
    binlog_replay_speedup = 4.0     # 4x parallel MTS replay ratio (示意)
    t_a_catchup_h = t_a_binlog_lag_h / binlog_replay_speedup
    t_a_total_h = t_a_dl_h + t_a_verify_h + t_a_decomp_h + t_a_prepare_h + t_a_catchup_h

    # Also compute Path A for a mid-size 2.5 TB cluster (matching ~6h observed at 06:51 UTC)
    t_a_mid_2500gb_h = (
        (t_a_dl_h + t_a_verify_h + t_a_decomp_h) * 0.5 + 0.50 + 1.00
    )

    # Path B: US-West Online Replica Direct Stream (bypassing public cloud egress & staging)
    # Streamed xtrabackup | zstd over dedicated 10G/40G inter-DC link (600 MB/s compressed = 1714 MB/s raw)
    # Bottlenecked by target SSD sequential write at 800 MB/s (示意)
    wan_stream_comp_mb_s = 600.0
    wan_stream_raw_equiv_mb_s = wan_stream_comp_mb_s / compression_ratio  # 1714.3 MB/s
    target_ssd_write_mb_s = 800.0
    effective_stream_raw_mb_s = min(wan_stream_raw_equiv_mb_s, target_ssd_write_mb_s)
    t_b_stream_h = (size_raw_gb * 1000.0) / effective_stream_raw_mb_s / 3600.0
    t_b_prepare_h = 0.40
    t_b_binlog_lag_h = 2.0          # Fresh snapshot taken live -> only transfer window of binlogs
    t_b_catchup_h = t_b_binlog_lag_h / binlog_replay_speedup
    t_b_total_h = t_b_stream_h + t_b_prepare_h + t_b_catchup_h

    # Path C: Local US-East NVMe/LVM Snapshot or Delayed Replica Rollback/Resync
    # Local 10G/25G LAN copy at 1,000 MB/s raw or CoW snapshot clone + 20 min catchup (示意)
    local_lan_raw_mb_s = 1000.0
    t_c_lan_clone_h = (size_raw_gb * 1000.0) / local_lan_raw_mb_s / 3600.0 + 0.35 + 0.25
    t_c_delayed_replica_h = 0.50    # Local delayed/quarantined replica with CoW snapshot + MTS catchup

    # Path D: Post-cutback long tail (11:12 -> 23:03 UTC, 11 h 51 min = 11.85 h)
    # Anchored strictly to GitHub 2018-10-30 official postmortem milestones:
    # D1 (11:12 -> 16:24 UTC, 5 h 12 min = 5.20 h): dozens of existing read replicas catching up
    #    under rising US/EU weekday write peak; lag reversed at 13:15 UTC (2.05 h) until US-East
    #    public cloud read replicas offloaded reads, finishing catch-up in 3.15 h at 16:24 UTC.
    # D2 (16:45 -> 23:03 UTC, 6 h 18 min = 6.30 h): draining >5M Webhook events (~200k dropped
    #    for exceeding internal TTL before hotfix pause/raise) & 80k GitHub Pages builds.
    t_d1_pre_offload_h = (2 * 60 + 3) / 60.0    # 11:12 -> 13:15 UTC = 2.05 h
    t_d1_post_offload_h = (3 * 60 + 9) / 60.0   # 13:15 -> 16:24 UTC = 3.15 h
    t_d1_catchup_h = t_d1_pre_offload_h + t_d1_post_offload_h  # 5.20 h (5 h 12 min)
    t_d_settle_h = 21.0 / 60.0                  # 16:24 -> 16:45 UTC = 0.35 h (21 min)
    t_d2_drain_h = (6 * 60 + 18) / 60.0         # 16:45 -> 23:03 UTC = 6.30 h (6 h 18 min)
    t_d_total_h = t_d1_catchup_h + t_d_settle_h + t_d2_drain_h  # 11.85 h

    webhook_backlog = 5_000_000
    webhook_ttl_dropped = 200_000
    webhook_delivered = webhook_backlog - webhook_ttl_dropped
    pages_backlog = 80_000
    webhook_ttl_drop_pct = (webhook_ttl_dropped / webhook_backlog) * 100.0
    webhook_avg_drain_per_s = webhook_delivered / (t_d2_drain_h * 3600.0)
    pages_avg_drain_per_h = pages_backlog / t_d2_drain_h

    return {
        "official_observed_windows_h": {
            "0041_to_0651_first_clusters_h": round((6 * 60 + 10) / 60.0, 2),
            "0041_to_1112_all_primaries_back_h": round((10 * 60 + 31) / 60.0, 2),
            "1112_to_1624_replica_catchup_h": round(t_d1_catchup_h, 2),
            "1624_to_1645_topology_settle_h": round(t_d_settle_h, 2),
            "1645_to_2303_backlog_drain_h": round(t_d2_drain_h, 2),
            "1112_to_2303_replicas_and_backlog_h": round(t_d_total_h, 2),
            "2252_to_2303_total_incident_h": round((24 * 60 + 11) / 60.0, 2),
        },
        "size_raw_gb": size_raw_gb,
        "compression_ratio": compression_ratio,
        "size_comp_gb": size_comp_gb,
        "path_a_cloud_backup_5tb": {
            "download_h": round(t_a_dl_h, 2),
            "verify_h": round(t_a_verify_h, 2),
            "decompress_load_h": round(t_a_decomp_h, 2),
            "prepare_h": round(t_a_prepare_h, 2),
            "binlog_catchup_h": round(t_a_catchup_h, 2),
            "total_h": round(t_a_total_h, 2),
            "mid_2500gb_cluster_total_h": round(t_a_mid_2500gb_h, 2),
        },
        "path_b_west_direct_stream_5tb": {
            "effective_raw_mb_s": round(effective_stream_raw_mb_s, 1),
            "stream_h": round(t_b_stream_h, 2),
            "prepare_h": round(t_b_prepare_h, 2),
            "binlog_catchup_h": round(t_b_catchup_h, 2),
            "total_h": round(t_b_total_h, 2),
            "speedup_vs_cloud": round(t_a_total_h / t_b_total_h, 2),
        },
        "path_c_local_east_5tb": {
            "lan_clone_total_h": round(t_c_lan_clone_h, 2),
            "delayed_cow_replica_h": round(t_c_delayed_replica_h, 2),
            "speedup_lan_vs_cloud": round(t_a_total_h / t_c_lan_clone_h, 2),
            "speedup_cow_vs_cloud": round(t_a_total_h / t_c_delayed_replica_h, 2),
        },
        "path_d_post_cutback_tail": {
            "replica_catchup_1112_1624_h": round(t_d1_catchup_h, 2),
            "pre_offload_to_1315_h": round(t_d1_pre_offload_h, 2),
            "post_cloud_offload_1315_1624_h": round(t_d1_post_offload_h, 2),
            "topology_settle_1624_1645_h": round(t_d_settle_h, 2),
            "backlog_drain_1645_2303_h": round(t_d2_drain_h, 2),
            "total_longtail_h": round(t_d_total_h, 2),
            "webhook_backlog": webhook_backlog,
            "webhook_ttl_dropped": webhook_ttl_dropped,
            "webhook_ttl_drop_pct": round(webhook_ttl_drop_pct, 2),
            "webhook_avg_drain_per_s": round(webhook_avg_drain_per_s, 1),
            "pages_backlog": pages_backlog,
            "pages_avg_drain_per_h": round(pages_avg_drain_per_h, 1),
        },
    }


def model_3_divergence_vs_latency() -> dict[str, Any]:
    """Model 3: Async split-brain divergence volume vs cross-region semi-sync / Raft 70ms RTT trade-off."""
    # Illustrative core shard write rate (示意参数)
    shard_write_tps = 500.0
    t_async_lag_s = 0.20          # 200 ms normal cross-coast async lag
    t_orphan_write_s = 5.0        # 5 s residual local US-East writes before drain/isolation
    t_west_eval_window_s = 2400.0 # ~40 min live writes accepted by US-West before rollback rejected

    n_inflight_tx = int(shard_write_tps * t_async_lag_s)          # 100 tx
    n_east_orphan_tx = int(shard_write_tps * (t_async_lag_s + t_orphan_write_s))  # 2,600 tx
    n_west_new_tx = int(shard_write_tps * t_west_eval_window_s)   # 1,200,000 tx
    asymmetry_ratio = n_west_new_tx / n_east_orphan_tx            # ~461.5x

    # Latency & throughput comparison (示意参数)
    t_local_fsync_ms = 1.5
    rtt_same_region_az_ms = 1.5
    rtt_east_central_ms = 35.0
    rtt_east_west_ms = 70.0
    concurrency_c = 64  # Concurrent application writer sessions / group-commit pool

    architectures = [
        {
            "name": "A: Cross-Coast Async + Auto-Failover (2018 Baseline)",
            "commit_latency_ms": round(t_local_fsync_ms + 0.5, 2),
            "single_conn_max_tps": round(1000.0 / (t_local_fsync_ms + 0.5), 1),
            "c64_throughput_tps": round(concurrency_c * 1000.0 / (t_local_fsync_ms + 0.5), 0),
            "cross_coast_rpo_tx_on_43s_flap": n_east_orphan_tx,
            "split_brain_risk": "HIGH",
        },
        {
            "name": "B: Same-Region Semi-Sync + Cross-Coast Async (Manual Cross-Region Gate)",
            "commit_latency_ms": round(t_local_fsync_ms + rtt_same_region_az_ms, 2),
            "single_conn_max_tps": round(1000.0 / (t_local_fsync_ms + rtt_same_region_az_ms), 1),
            "c64_throughput_tps": round(concurrency_c * 1000.0 / (t_local_fsync_ms + rtt_same_region_az_ms), 0),
            "cross_coast_rpo_tx_on_43s_flap": 0,
            "split_brain_risk": "NONE_ON_WAN_FLAP",
        },
        {
            "name": "C: Cross-Coast Semi-Sync (AFTER_SYNC, 70ms RTT, Infinite Timeout)",
            "commit_latency_ms": round(t_local_fsync_ms + rtt_east_west_ms, 2),
            "single_conn_max_tps": round(1000.0 / (t_local_fsync_ms + rtt_east_west_ms), 1),
            "c64_throughput_tps": round(concurrency_c * 1000.0 / (t_local_fsync_ms + rtt_east_west_ms), 0),
            "cross_coast_rpo_tx_on_43s_flap": 0,
            "split_brain_risk": "ZERO_IF_NO_ASYNC_FALLBACK",
        },
        {
            "name": "D: 3-Region Raft Quorum (East + Central Witness 35ms + West 70ms)",
            "commit_latency_ms": round(t_local_fsync_ms + rtt_east_central_ms, 2),
            "single_conn_max_tps": round(1000.0 / (t_local_fsync_ms + rtt_east_central_ms), 1),
            "c64_throughput_tps": round(concurrency_c * 1000.0 / (t_local_fsync_ms + rtt_east_central_ms), 0),
            "cross_coast_rpo_tx_on_43s_flap": 0,
            "split_brain_risk": "MATHEMATICALLY_ZERO",
        },
    ]

    # Latency amplification factors relative to Baseline (2.0 ms)
    base_lat = architectures[0]["commit_latency_ms"]
    for arch in architectures:
        arch["latency_multiplier_vs_baseline"] = round(arch["commit_latency_ms"] / base_lat, 2)

    # Cross-coast degraded app RTT penalty during the 12h+ West-primary period
    # Assume a typical GitHub web/API write request executes k = 6 sequential DB round-trips
    k_sequential_queries = 6
    req_db_time_east_ms = k_sequential_queries * 1.0          # 6 ms local
    req_db_time_cross_coast_ms = k_sequential_queries * rtt_east_west_ms  # 420 ms cross-coast
    db_rtt_amplification = req_db_time_cross_coast_ms / req_db_time_east_ms

    return {
        "illustrative_workload": {
            "shard_write_tps": shard_write_tps,
            "t_async_lag_s": t_async_lag_s,
            "t_orphan_write_s": t_orphan_write_s,
            "t_west_eval_window_s": t_west_eval_window_s,
        },
        "divergence_asymmetry": {
            "n_inflight_tx": n_inflight_tx,
            "n_east_orphan_tx": n_east_orphan_tx,
            "n_west_new_tx_40min": n_west_new_tx,
            "west_to_east_blast_ratio": round(asymmetry_ratio, 1),
        },
        "cross_coast_app_degradation": {
            "k_sequential_db_queries": k_sequential_queries,
            "rtt_east_west_ms": rtt_east_west_ms,
            "local_db_phase_ms": req_db_time_east_ms,
            "cross_coast_db_phase_ms": req_db_time_cross_coast_ms,
            "amplification_factor": round(db_rtt_amplification, 1),
        },
        "architectures": architectures,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="PM-11 GitHub 2018-10-21 Split-Brain Quantitative Models"
    )
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    args = parser.parse_args()

    results = {
        "incident": "PM-11 GitHub 2018-10-21 43s Optical Flap -> 24h11m MySQL Split-Brain",
        "model_1_partition_collision": model_1_partition_collision(),
        "model_2_restore_bottleneck": model_2_restore_bottleneck(),
        "model_3_divergence_vs_latency": model_3_divergence_vs_latency(),
    }

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return

    m1 = results["model_1_partition_collision"]
    print("=== Model 1: 43s Partition vs Orchestrator Failover Timeout Collision ===")
    print(
        f"Official partition: {m1['t_partition_official_s']}s | "
        f"Baseline failover trigger: {m1['t_baseline_trigger_s']}s | "
        f"Promoted before heal: {m1['t_promoted_before_heal_s']}s"
    )
    for row in m1["hold_down_sweep"]:
        print(
            f"  {row['scenario']:24s} hold={row['t_hold_s']:5.1f}s "
            f"total={row['t_total_failover_s']:5.1f}s "
            f"collide43s={str(row['collides_with_43s_partition']):5s} "
            f"p_false={row['illustrative_p_false_failover_pct']:7.4f}%"
        )

    m2 = results["model_2_restore_bottleneck"]
    print("\n=== Model 2: 5 TB MySQL Restore Time Comparison ===")
    pa = m2["path_a_cloud_backup_5tb"]
    pb = m2["path_b_west_direct_stream_5tb"]
    pc = m2["path_c_local_east_5tb"]
    pd = m2["path_d_post_cutback_tail"]
    print(
        f"Path A (Cloud 5TB): dl={pa['download_h']}h + verify={pa['verify_h']}h + "
        f"decomp={pa['decompress_load_h']}h + prep={pa['prepare_h']}h + "
        f"binlog={pa['binlog_catchup_h']}h => TOTAL {pa['total_h']}h "
        f"(2.5TB cluster: {pa['mid_2500gb_cluster_total_h']}h)"
    )
    print(
        f"Path B (West Direct 5TB): stream={pb['stream_h']}h + prep={pb['prepare_h']}h + "
        f"binlog={pb['binlog_catchup_h']}h => TOTAL {pb['total_h']}h "
        f"({pb['speedup_vs_cloud']}x faster than Cloud)"
    )
    print(
        f"Path C (Local East 5TB): LAN clone={pc['lan_clone_total_h']}h "
        f"({pc['speedup_lan_vs_cloud']}x) | Delayed CoW={pc['delayed_cow_replica_h']}h "
        f"({pc['speedup_cow_vs_cloud']}x)"
    )
    print(
        f"Path D (Post-11:12 Tail): catch-up={pd['replica_catchup_1112_1624_h']}h "
        f"(2.05h to 13:15 reversal + 3.15h after cloud offload) + "
        f"settle={pd['topology_settle_1624_1645_h']}h + "
        f"drain={pd['backlog_drain_1645_2303_h']}h "
        f"(>5M webhooks @ {pd['webhook_avg_drain_per_s']}/s, {pd['webhook_ttl_drop_pct']}% TTL dropped; "
        f"80k Pages @ {pd['pages_avg_drain_per_h']}/h) => TOTAL {pd['total_longtail_h']}h"
    )

    m3 = results["model_3_divergence_vs_latency"]
    print("\n=== Model 3: Async Divergence Asymmetry vs Semi-Sync / Raft Latency ===")
    da = m3["divergence_asymmetry"]
    cc = m3["cross_coast_app_degradation"]
    print(
        f"Orphan East tx={da['n_east_orphan_tx']} (incl {da['n_inflight_tx']} in-flight) | "
        f"West 40m tx={da['n_west_new_tx_40min']} | Asymmetry={da['west_to_east_blast_ratio']}x"
    )
    print(
        f"App DB phase ({cc['k_sequential_db_queries']} seq queries): "
        f"East local={cc['local_db_phase_ms']}ms -> Cross-coast={cc['cross_coast_db_phase_ms']}ms "
        f"({cc['amplification_factor']}x)"
    )
    for arch in m3["architectures"]:
        print(
            f"  {arch['name']}: lat={arch['commit_latency_ms']}ms "
            f"({arch['latency_multiplier_vs_baseline']}x), "
            f"1-conn={arch['single_conn_max_tps']} tps, "
            f"C64={int(arch['c64_throughput_tps'])} tps, "
            f"risk={arch['split_brain_risk']}"
        )


if __name__ == "__main__":
    main()
