#!/usr/bin/env python3
"""Quantitative verification models for PM-12: GitLab.com 2017 Database Outage.

Pure Python 3 standard library. Run directly for formatted report, or with --json.

Anchors from GitLab official postmortem (2017-02-10):
- Outage duration: ~18 hours (2017-01-31 ~23:30 UTC to 2017-02-01 17:00/18:00 UTC)
- Data deleted on db1 before Ctrl+C (1-2 s): ~300 GB (real-time incident Google Doc noted ~4.5 GB left)
- RPO window lost: ~6 hours (17:20 UTC manual staging LVM snapshot to ~23:30 UTC / summary ~00:00 UTC)
- Staging-to-prod copy bottleneck: network disks throttled to ~60 Mbps (~7.5 MB/s), taking ~18 hours
- Estimated lost entities: ~5,000 projects metadata, ~5,000 comments, ~700 new users
- Git repos & Wikis on independent NFS: 0 data loss (creating a 6h DB-vs-NFS drift window)
- 5 backup/recovery layers checked during incident.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_1_backup_collapse() -> dict[str, Any]:
    """Model 1: 5 unexercised backup defenses (CCF + silent decay) vs automated restore drills.

    Illustrative (示意) reliability parameters anchored to GitLab's 5-defense structure:
    - Naive independent model assumes p_ind = 0.10 per layer => P_all_fail = 1e-5.
    - Real unexercised model introduces:
        (a) Silent decay hazard lambda_m = 0.12 / month without restore verification:
            p_silent(T) = 1 - exp(-lambda_m * T)
        (b) Shared operational common-cause failure (Beta-factor) beta_untested = 0.18
            (shared missing alerts, unverified cron/DMARC, same admin privilege domain)
        (c) Crisis coupling: Layer 1 (streaming replica) is consumed by the incident itself
            (conditional failure probability = 1.0), and Layer 3 (Azure DB snapshot) was
            never enabled (static misconfiguration probability = 1.0).
    - Hardened model: periodic automated restore drill every T_d days + dead-man's-switch
      heartbeat alert (detection coverage d = 0.99, independent verification plane beta_hard = 0.005).
    """
    n_layers = 5
    p_naive = 0.10
    p_all_fail_naive = p_naive ** n_layers
    p_recover_naive = 1.0 - p_all_fail_naive

    # Generic 5-layer silent decay + CCF sweep over months since last verified restore drill
    lambda_per_month = 0.12  # illustrative silent drift hazard rate (e.g., upgrade/cron/email break)
    beta_untested = 0.18     # illustrative shared operational common-cause factor

    decay_sweep = []
    for months in (1, 3, 6, 12, 24):
        p_silent = 1.0 - math.exp(-lambda_per_month * months)
        # Active crisis consumes layer 1 (streaming standby), remaining 4 independent-ish layers decay
        p_ind_4_fail = p_silent ** 4
        # Combine independent decay of remaining 4 layers with shared CCF channel beta_untested
        p_all_fail_ccf = 1.0 - (1.0 - beta_untested) * (1.0 - p_ind_4_fail)
        decay_sweep.append({
            "months_untested": months,
            "single_layer_silent_fail_prob": round(p_silent, 4),
            "four_remaining_layers_fail_prob": round(p_ind_4_fail, 4),
            "total_fail_prob_with_ccf": round(p_all_fail_ccf, 4),
            "true_recovery_prob": round(1.0 - p_all_fail_ccf, 4),
        })

    # Hardened regime: automated restore drill + dead-man's-switch across 4 backup layers
    # (excluding streaming replica which may still be impacted by logical corruption / operator error)
    beta_hardened = 0.005
    detection_coverage = 0.99
    hardened_regimes = []
    for label, drill_days in (("weekly_drill_7d", 7), ("monthly_drill_30d", 30)):
        t_months = drill_days / 30.0
        # Within one drill window, probability of undetected break = (1 - exp(-lambda * t)) * (1 - d) + residual window risk
        p_break_in_window = 1.0 - math.exp(-lambda_per_month * t_months)
        # Average exposure is half the drill interval for detected breaks, plus undetected fraction
        p_layer_unavailable = (0.5 * p_break_in_window) + (1.0 - detection_coverage) * 0.25
        p_4_fail = p_layer_unavailable ** 4
        p_total_fail = 1.0 - (1.0 - beta_hardened) * (1.0 - p_4_fail)
        hardened_regimes.append({
            "regime": label,
            "drill_interval_days": drill_days,
            "single_layer_unavail_prob": round(p_layer_unavailable, 6),
            "total_fail_prob": round(p_total_fail, 6),
            "true_recovery_prob": round(1.0 - p_total_fail, 6),
        })

    # GitLab 2017 actual 5-defense conditional audit
    gitlab_audit = [
        {"layer": 1, "name": "Streaming replica (db2)", "designed_rpo_h": 0.0, "available_at_crisis": False,
         "failure_mode": "Wiped prior to pg_basebackup rebuild"},
        {"layer": 2, "name": "Daily pg_dump to S3", "designed_rpo_h": 24.0, "available_at_crisis": False,
         "failure_mode": "pg_dump 9.2 vs PG 9.6 mismatch; cron error bounced by missing DMARC"},
        {"layer": 3, "name": "Azure daily disk snapshot", "designed_rpo_h": 24.0, "available_at_crisis": False,
         "failure_mode": "Enabled only on NFS servers, never enabled on DB VMs"},
        {"layer": 4, "name": "Scheduled LVM snapshot (01:00 UTC)", "designed_rpo_h": 24.0, "available_at_crisis": True,
         "failure_mode": "Usable but ~22.5-23h stale by ~23:30 UTC"},
        {"layer": 5, "name": "Manual staging LVM snapshot (17:20 UTC)", "designed_rpo_h": None, "available_at_crisis": True,
         "failure_mode": "Unplanned ad-hoc artifact; staging script stripped webhooks"},
    ]

    return {
        "naive_independent": {
            "layers": n_layers,
            "single_layer_fail_prob": p_naive,
            "all_fail_prob": p_all_fail_naive,
            "claimed_recovery_prob": p_recover_naive,
        },
        "untested_decay_and_ccf_sweep": decay_sweep,
        "hardened_automated_drill": hardened_regimes,
        "gitlab_2017_audit": gitlab_audit,
        "designed_sub24h_defenses_alive": "0/3 (and 1/4 including 23h-stale scheduled LVM)",
    }


def model_2_rto_breakdown() -> dict[str, Any]:
    """Model 2: 300 GB cross-host copy + verify + rebuild RTO vs WAL PITR / delayed replica.

    Anchors:
    - Dataset size: 300 GB (decimal GB = 300,000 MB; GitLab lost ~300 GB leaving ~4.5 GB)
    - Actual total outage: ~18.0 hours
    """
    dataset_gb = 300.0
    dataset_mb = dataset_gb * 1000.0

    # Throughput sensitivity for copying 300 GB across hosts/disks
    # Official postmortem notes network disks throttled to ~60 Mbps (~7.5 MB/s)
    copy_sweep = []
    for mb_s in (7.5, 10.0, 15.0, 20.0, 40.0, 100.0, 500.0):
        seconds = dataset_mb / mb_s
        copy_sweep.append({
            "effective_throughput_mb_s": mb_s,
            "copy_seconds": round(seconds, 1),
            "copy_hours": round(seconds / 3600.0, 2),
        })

    # Official-aligned 18.0h recovery bottleneck decomposition:
    # At 60 Mbps (~7.5 MB/s) nominal ceiling, pure sequential transfer of 300 GB takes 11.11 h;
    # with small-file / metadata / fsync / network-disk throttling overhead, GitLab reported
    # staging->prod copy itself took ~18 hours (~17:00 UTC primary online, 18:00 UTC webhooks merged).
    eff_rate_mb_s = 7.5
    pure_copy_h = (dataset_mb / eff_rate_mb_s) / 3600.0  # 11.11 h theoretical ceiling at 60 Mbps
    disk_throttle_and_overhead_h = round(18.0 - pure_copy_h, 2)  # 6.89 h metadata/throttle/verify/webhook merge
    total_actual_model_h = 18.00

    # Comparison architectures (illustrative write rate = 3.0 MB/s WAL generation, 40 MB/s WAL replay)
    wal_gen_mb_s = 3.0
    wal_replay_mb_s = 40.0

    # Arch A: Delayed streaming replica (recovery_min_apply_delay = 4h) + continuous WAL archive
    delay_h = 4.0
    wal_to_replay_delay_gb = (wal_gen_mb_s * delay_h * 3600.0) / 1000.0  # 43.2 GB
    replay_delay_min = (wal_to_replay_delay_gb * 1000.0) / wal_replay_mb_s / 60.0  # 18.0 min
    promote_cutover_min = 15.0
    arch_a_rto_min = replay_delay_min + promote_cutover_min  # 33.0 min

    # Arch B: Cold basebackup from object storage (100 MB/s) + 6h WAL PITR replay
    cold_restore_rate_mb_s = 100.0
    basebackup_pull_min = (dataset_mb / cold_restore_rate_mb_s) / 60.0  # 50.0 min
    wal_6h_gb = (wal_gen_mb_s * 6.0 * 3600.0) / 1000.0  # 64.8 GB
    wal_6h_replay_min = (wal_6h_gb * 1000.0) / wal_replay_mb_s / 60.0  # 27.0 min
    cold_verify_cutover_min = 23.0
    arch_b_rto_min = basebackup_pull_min + wal_6h_replay_min + cold_verify_cutover_min  # 100.0 min

    return {
        "dataset_gb": dataset_gb,
        "remaining_after_rm_gb": 4.5,
        "deleted_fraction_pct": round((dataset_gb - 4.5) / dataset_gb * 100.0, 2),
        "copy_throughput_sweep": copy_sweep,
        "outage_18h_bottleneck_aligned": {
            "disk_throttle_mbps": 60.0,
            "nominal_rate_mb_s": eff_rate_mb_s,
            "theoretical_min_copy_h_at_60mbps": round(pure_copy_h, 2),
            "throttle_overhead_and_parallel_tasks_h": disk_throttle_and_overhead_h,
            "reported_staging_to_prod_copy_h": 18.0,
            "total_rto_h": total_actual_model_h,
        },
        "pitr_architectures_illustrative": {
            "wal_generation_mb_s": wal_gen_mb_s,
            "wal_replay_mb_s": wal_replay_mb_s,
            "delayed_replica_4h_plus_wal": {
                "rpo_seconds": 60,
                "wal_replay_gb": round(wal_to_replay_delay_gb, 1),
                "wal_replay_min": round(replay_delay_min, 1),
                "promote_and_cutover_min": promote_cutover_min,
                "total_rto_min": round(arch_a_rto_min, 1),
                "total_rto_h": round(arch_a_rto_min / 60.0, 2),
                "speedup_vs_18h": round(18.0 / (arch_a_rto_min / 60.0), 1),
            },
            "cold_object_store_basebackup_plus_6h_wal": {
                "rpo_seconds": 60,
                "basebackup_pull_min": round(basebackup_pull_min, 1),
                "wal_replay_gb": round(wal_6h_gb, 1),
                "wal_replay_min": round(wal_6h_replay_min, 1),
                "verify_and_cutover_min": cold_verify_cutover_min,
                "total_rto_min": round(arch_b_rto_min, 1),
                "total_rto_h": round(arch_b_rto_min / 60.0, 2),
                "speedup_vs_18h": round(18.0 / (arch_b_rto_min / 60.0), 1),
            },
        },
    }


def model_3_rpo_data_loss() -> dict[str, Any]:
    """Model 3: RPO data loss volume & DB-vs-NFS cross-store split window comparison.

    Anchors from GitLab official postmortem (nominal 6-hour lost window):
    - Projects metadata lost: ~5,000
    - Comments lost: ~5,000
    - New user accounts lost: ~700
    - NFS (Git repos / Wikis) RPO: 0 h (not rolled back -> cross-store inconsistency window = RPO_DB)
    """
    base_rpo_h = 6.0
    base_projects = 5000.0
    base_comments = 5000.0
    base_users = 700.0

    rate_projects_h = base_projects / base_rpo_h  # 833.33 / h
    rate_comments_h = base_comments / base_rpo_h  # 833.33 / h
    rate_users_h = base_users / base_rpo_h        # 116.67 / h

    regimes = [
        ("scheduled_lvm_24h_nominal", 24.0, "每日 01:00 UTC 定时 LVM 快照（24h 标称）"),
        ("scheduled_lvm_23h_actual", 23.0, "事发当晚 01:00 UTC 快照至 00:00 UTC（23h 实测窗口）"),
        ("manual_staging_lvm_6h", 6.0, "实际救命快照：17:20 UTC 手工 staging LVM（6h 基线）"),
        ("wal_or_snap_15m", 0.25, "15 分钟级 WAL 归档/增量快照"),
        ("wal_archive_timeout_60s", 1.0 / 60.0, "持续 WAL 归档（archive_timeout = 60s）"),
        ("sync_wal_receiver_5s", 5.0 / 3600.0, "独立同步 WAL 接收器（pg_receivewal / <=5s）"),
    ]

    rows = []
    for key, rpo_h, desc in regimes:
        proj = rate_projects_h * rpo_h
        comm = rate_comments_h * rpo_h
        usr = rate_users_h * rpo_h
        reduction_vs_6h = (1.0 - rpo_h / base_rpo_h) * 100.0
        rows.append({
            "regime": key,
            "description": desc,
            "rpo_hours": round(rpo_h, 5),
            "rpo_minutes": round(rpo_h * 60.0, 2),
            "est_projects_lost": round(proj, 1),
            "est_comments_lost": round(comm, 1),
            "est_users_lost": round(usr, 1),
            "ratio_vs_actual_6h": round(rpo_h / base_rpo_h, 4),
            "loss_reduction_vs_6h_pct": round(reduction_vs_6h, 2),
            "db_vs_nfs_split_window_h": round(rpo_h, 5),
        })

    return {
        "anchor_6h_actual": {
            "rpo_hours": base_rpo_h,
            "projects_lost": int(base_projects),
            "comments_lost": int(base_comments),
            "users_lost": int(base_users),
            "avg_projects_per_hour": round(rate_projects_h, 2),
            "avg_comments_per_hour": round(rate_comments_h, 2),
            "avg_users_per_hour": round(rate_users_h, 2),
        },
        "rpo_regimes_uniform_rate_approximation": rows,
    }


def run_all() -> dict[str, Any]:
    return {
        "model_1_backup_collapse": model_1_backup_collapse(),
        "model_2_rto_breakdown": model_2_rto_breakdown(),
        "model_3_rpo_data_loss": model_3_rpo_data_loss(),
    }


def print_human(data: dict[str, Any]) -> None:
    m1 = data["model_1_backup_collapse"]
    print("=== Model 1: 5-Layer Unexercised Backups vs Automated Restore Drills ===")
    naive = m1["naive_independent"]
    print(
        f"Naive independent (p={naive['single_layer_fail_prob']}, n={naive['layers']}): "
        f"P_all_fail = {naive['all_fail_prob']:.6e}, claimed recovery = {naive['claimed_recovery_prob']*100:.5f}%"
    )
    print("Unexercised silent decay (lambda=0.12/mo, beta_ccf=0.18, layer-1 consumed by crisis):")
    for row in m1["untested_decay_and_ccf_sweep"]:
        print(
            f"  T={row['months_untested']:2d} mo | p_silent={row['single_layer_silent_fail_prob']*100:5.2f}% "
            f"| p_4_ind={row['four_remaining_layers_fail_prob']*100:5.2f}% "
            f"| P_total_fail={row['total_fail_prob_with_ccf']*100:5.2f}% "
            f"| P_recover={row['true_recovery_prob']*100:5.2f}%"
        )
    print("Hardened automated restore drill + dead-man's-switch (beta=0.005, d=0.99):")
    for row in m1["hardened_automated_drill"]:
        print(
            f"  {row['regime']:18s} ({row['drill_interval_days']:2d}d) | "
            f"p_layer={row['single_layer_unavail_prob']*100:.4f}% | "
            f"P_total_fail={row['total_fail_prob']*100:.4f}% | "
            f"P_recover={row['true_recovery_prob']*100:.4f}%"
        )
    print(f"GitLab 2017 actual audit: {m1['designed_sub24h_defenses_alive']}")

    m2 = data["model_2_rto_breakdown"]
    print("\n=== Model 2: 300 GB Recovery RTO Breakdown vs PITR ===")
    print(f"Dataset deleted: {m2['dataset_gb']:.0f} GB, left: {m2['remaining_after_rm_gb']:.1f} GB "
          f"({m2['deleted_fraction_pct']:.2f}% deleted in 1-2 s)")
    print("Pure 300 GB transfer time sensitivity:")
    for row in m2["copy_throughput_sweep"]:
        print(f"  {row['effective_throughput_mb_s']:5.1f} MB/s -> {row['copy_hours']:5.2f} h ({row['copy_seconds']:.0f} s)")
    dec = m2["outage_18h_bottleneck_aligned"]
    print(
        f"18h official bottleneck (60 Mbps ≈ {dec['nominal_rate_mb_s']} MB/s): "
        f"theoretical_min_copy={dec['theoretical_min_copy_h_at_60mbps']}h + "
        f"throttle_overhead_and_parallel_verify_webhooks={dec['throttle_overhead_and_parallel_tasks_h']}h "
        f"= {dec['total_rto_h']}h (reported copy ~{dec['reported_staging_to_prod_copy_h']}h)"
    )
    pitr = m2["pitr_architectures_illustrative"]
    a = pitr["delayed_replica_4h_plus_wal"]
    b = pitr["cold_object_store_basebackup_plus_6h_wal"]
    print(
        f"Delayed replica (4h) + WAL: WAL={a['wal_replay_gb']} GB, replay={a['wal_replay_min']} min, "
        f"total RTO={a['total_rto_min']} min ({a['total_rto_h']} h), speedup={a['speedup_vs_18h']}x, RPO={a['rpo_seconds']}s"
    )
    print(
        f"Cold basebackup (100MB/s) + 6h WAL: pull={b['basebackup_pull_min']} min + replay={b['wal_replay_min']} min + "
        f"cutover={b['verify_and_cutover_min']} min = {b['total_rto_min']} min ({b['total_rto_h']} h), speedup={b['speedup_vs_18h']}x"
    )

    m3 = data["model_3_rpo_data_loss"]
    print("\n=== Model 3: RPO Data Loss Volume & DB-vs-NFS Drift Window ===")
    anc = m3["anchor_6h_actual"]
    print(
        f"6h anchor rates: {anc['avg_projects_per_hour']}/h projects, "
        f"{anc['avg_comments_per_hour']}/h comments, {anc['avg_users_per_hour']}/h users"
    )
    for row in m3["rpo_regimes_uniform_rate_approximation"]:
        print(
            f"  {row['regime']:28s} | RPO={row['rpo_minutes']:7.2f} min | "
            f"proj={row['est_projects_lost']:7.1f} | comm={row['est_comments_lost']:7.1f} | "
            f"users={row['est_users_lost']:6.1f} | vs_6h={row['ratio_vs_actual_6h']:.4f}x"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-12 GitLab 2017 DB Outage quantitative models")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    args = parser.parse_args()
    data = run_all()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print_human(data)


if __name__ == "__main__":
    main()
