#!/usr/bin/env python3
"""Quantitative verification models for PM-15:
Google Cloud & UniSuper 2024 GCVE Private Cloud Accidental Deletion.

All illustrative modeling parameters are explicitly labeled ("示意").
Publicly disclosed anchors (620,000+ members, 1-year silent TTL, 2 zones inside
1 Private Cloud, ~1-2 week phased recovery, zero permanent member data loss)
come from Google Cloud's May 2024 incident blog and the UniSuper joint statement.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def model_common_cause_isolation() -> dict[str, Any]:
    """Model 1: Shared control-plane fate across 2 zones vs independent isolation.

    Uses beta-factor common-cause failure (CCF) decomposition:
      P_outage(k zones, shared CP) = 1 - (1 - p_phys**k) * (1 - p_cp)
      P_outage(2 independent CPs, residual beta) =
          1 - (1 - p_phys**2) * (1 - (p_cp**2 + beta * p_cp))
    """
    p_phys = 1.0e-3   # Illustrative annual catastrophic physical failure per zone
    p_cp = 5.0e-4     # Illustrative annual destructive control-plane bug / misconfig
    p_bk = 2.0e-3     # Illustrative independent backup corruption / restore failure

    def p_single_cp(k_zones: int) -> float:
        return 1.0 - (1.0 - p_phys**k_zones) * (1.0 - p_cp)

    def p_dual_cp(beta: float) -> float:
        p_cp_both = p_cp**2 + beta * p_cp
        return 1.0 - (1.0 - p_phys**2) * (1.0 - p_cp_both)

    arch_a_2z = p_single_cp(2)
    arch_a_3z = p_single_cp(3)
    arch_b_same_cloud = p_dual_cp(beta=0.05)     # Same provider, 2 independent PCs
    arch_d_cross_cloud = p_dual_cp(beta=0.005)   # Cross-cloud independent CPs (shared customer IaC/ops)

    # Permanent data loss probability across backup isolation tiers
    beta_org_same_cloud = 0.01   # Residual org/billing/IAM blast correlation
    beta_cross_cloud_vault = 1.0e-4  # Residual air-gapped / cross-provider correlation

    p_data_no_ext_backup = arch_a_2z
    p_data_gcs_lock = arch_a_2z * p_bk + beta_org_same_cloud * p_cp
    p_data_gcs_plus_cross_cloud = arch_a_2z * (p_bk**2) + beta_cross_cloud_vault * p_cp

    beta_sweep = []
    for beta in (1.0, 0.25, 0.05, 0.01, 0.005, 0.001):
        p_out = p_dual_cp(beta)
        beta_sweep.append(
            {
                "beta": beta,
                "p_outage_yr": round(p_out, 9),
                "improvement_vs_shared_cp": round(arch_a_2z / p_out, 2),
            }
        )

    zone_sweep = []
    for k in (1, 2, 3, 4):
        p_out = p_single_cp(k)
        cp_share_pct = (p_cp / p_out) * 100.0
        zone_sweep.append(
            {
                "zones": k,
                "p_phys_all_zones": p_phys**k,
                "p_outage_yr": round(p_out, 9),
                "cp_dominance_pct": round(cp_share_pct, 3),
            }
        )

    return {
        "inputs_illustrative": {
            "p_phys_zone_yr": p_phys,
            "p_cp_destructive_yr": p_cp,
            "p_backup_corrupt_yr": p_bk,
            "beta_same_provider_dual_cp": 0.05,
            "beta_cross_cloud_dual_cp": 0.005,
            "beta_org_same_cloud_backup": beta_org_same_cloud,
            "beta_cross_cloud_airgap_backup": beta_cross_cloud_vault,
        },
        "availability_outage_comparison": {
            "single_cp_2zones_actual_topology": round(arch_a_2z, 9),
            "single_cp_3zones_ceiling": round(arch_a_3z, 9),
            "dual_cp_same_provider": round(arch_b_same_cloud, 9),
            "dual_cp_cross_cloud": round(arch_d_cross_cloud, 9),
            "cp_to_dual_zone_phys_ratio": round(p_cp / (p_phys**2), 1),
            "gain_dual_cp_same_provider_x": round(arch_a_2z / arch_b_same_cloud, 2),
            "gain_dual_cp_cross_cloud_x": round(arch_a_2z / arch_d_cross_cloud, 2),
        },
        "permanent_data_loss_comparison": {
            "no_external_backup": round(p_data_no_ext_backup, 10),
            "gcs_bucket_lock_same_provider": round(p_data_gcs_lock, 10),
            "gcs_plus_cross_cloud_immutable_vault": round(p_data_gcs_plus_cross_cloud, 10),
            "reduction_gcs_lock_x": round(p_data_no_ext_backup / p_data_gcs_lock, 1),
            "reduction_gcs_plus_cross_cloud_x": round(
                p_data_no_ext_backup / p_data_gcs_plus_cross_cloud, 1
            ),
        },
        "shared_fate_zone_sweep": zone_sweep,
        "beta_sensitivity_sweep": beta_sweep,
    }


def model_latent_ttl_and_soft_delete() -> dict[str, Any]:
    """Model 2: 365-day silent TTL latency exposure & soft-delete interception."""
    latent_days = 365
    p_ack_per_notice = 0.65  # Illustrative customer/SRE acknowledgement rate per warning
    notices = 3              # e.g., T-30d, T-7d, T-1d
    p_abort_warnings = 1.0 - (1.0 - p_ack_per_notice) ** notices

    # Pre-trigger audit detection over 365 days
    audit_scenarios = []
    for name, scans_per_yr, coverage_x_recall in (
        ("无漂移巡检（事发路径）", 0, 0.0),
        ("年度人工盘点（覆盖 60%）", 1, 0.60),
        ("季度元数据审计（覆盖 85%）", 4, 0.85),
        ("月度状态巡检（覆盖 70%）", 12, 0.70),
        ("周度不变量对账（覆盖 25%）", 52, 0.25),
    ):
        p_detect = 0.0 if scans_per_yr == 0 else 1.0 - (1.0 - coverage_x_recall) ** scans_per_yr
        audit_scenarios.append(
            {
                "scenario": name,
                "scans_per_yr": scans_per_yr,
                "per_scan_detection": coverage_x_recall,
                "p_detect_within_365d_pct": round(p_detect * 100.0, 5),
                "p_escape_to_trigger_pct": round((1.0 - p_detect) * 100.0, 5),
            }
        )

    # Soft-delete grace window interception probability once triggered
    # Active Tier-0 production immediately pages on outage (mu_halt = 0.5 day = 12 h)
    # Conservative / holiday / degraded escalation path (mu_halt = 2.0 days = 48 h)
    mu_prod_days = 0.5
    mu_cons_days = 2.0
    p_hitl_error = 0.02  # Dual-control human reviewer miss rate

    grace_windows = []
    for w_days in (0, 1, 3, 7, 14, 30):
        p_int_prod = 1.0 - math.exp(-w_days / mu_prod_days)
        p_int_cons = 1.0 - math.exp(-w_days / mu_cons_days)
        # Combined with 3 advance warnings (non-bypassed standard path)
        p_comb_cons = 1.0 - (1.0 - p_abort_warnings) * (1.0 - p_int_cons)
        # Combined with warnings + soft delete + HITL dual-control
        p_full_guard_cons = 1.0 - (1.0 - p_comb_cons) * p_hitl_error
        grace_windows.append(
            {
                "grace_days": w_days,
                "p_intercept_no_warn_prod_pct": round(p_int_prod * 100.0, 6),
                "p_intercept_no_warn_conservative_pct": round(p_int_cons * 100.0, 4),
                "p_intercept_warn_plus_grace_conservative_pct": round(p_comb_cons * 100.0, 5),
                "p_residual_hard_delete_full_guard": round(1.0 - p_full_guard_cons, 9),
            }
        )

    return {
        "inputs_illustrative": {
            "latent_days": latent_days,
            "advance_notices": notices,
            "p_ack_per_notice": p_ack_per_notice,
            "p_abort_by_3_warnings_pct": round(p_abort_warnings * 100.0, 3),
            "mu_halt_active_prod_days": mu_prod_days,
            "mu_halt_conservative_days": mu_cons_days,
            "p_hitl_dual_control_miss": p_hitl_error,
        },
        "pre_trigger_audit_scenarios": audit_scenarios,
        "soft_delete_grace_interception": grace_windows,
    }


def model_cold_rebuild_rto_and_cost() -> dict[str, Any]:
    """Model 3: Private Cloud cold rebuild RTO breakdown & DR cost-RTO frontier."""
    # Illustrative enterprise retirement-fund footprint calibrated to 1-2 week recovery
    data_tb = 120.0
    effective_gbps = 3.2  # Sustained restore throughput (0.4 GB/s = 1.44 TB/h)
    tb_per_hour = (effective_gbps / 8.0) * 3.6  # GB/s * 3600 / 1000 = TB/h

    t_triage = 12.0
    t_pc_provision = 24.0
    t_net_sec = 30.0
    t_data_transfer = data_tb / tb_per_hour
    t_db_vm_boot = 18.0
    t_reconcile = 48.0

    stages = [
        {"stage": "S1 故障定性、备份完好性核验与战时决策", "hours": t_triage},
        {"stage": "S2 双区 GCVE 私有云重开与 SDDC/vSAN 初始化", "hours": t_pc_provision},
        {"stage": "S3 VPC/专线/NSX-T 防火墙/IAM/KMS 安全重配", "hours": t_net_sec},
        {"stage": "S4 120 TB 备份跨通道回灌（3.2 Gbps 有效吞吐）", "hours": round(t_data_transfer, 2)},
        {"stage": "S5 数据库日志重放与 800 VM 分层依赖拉起", "hours": t_db_vm_boot},
        {"stage": "S6 62 万+会员账务对账、一致性审计与分阶段放量", "hours": t_reconcile},
    ]
    total_serial_h = sum(s["hours"] for s in stages)
    # Realistic pipelined core Tier-0 RTO (overlap ~20% of S3/S4/S5) vs full long-tail
    pipelined_core_h = t_triage + t_pc_provision + t_net_sec * 0.7 + t_data_transfer * 0.85 + t_db_vm_boot + t_reconcile
    long_tail_full_h = total_serial_h + 96.0  # Long-tail ERP/analytics/non-core systems

    throughput_sweep = []
    for gbps in (1.6, 3.2, 6.4, 12.8):
        t_rate = (gbps / 8.0) * 3.6
        t_xfer = data_tb / t_rate
        tot_h = t_triage + t_pc_provision + t_net_sec + t_xfer + t_db_vm_boot + t_reconcile
        throughput_sweep.append(
            {
                "effective_gbps": gbps,
                "tb_per_hour": round(t_rate, 3),
                "transfer_hours": round(t_xfer, 2),
                "total_serial_rto_hours": round(tot_h, 2),
                "total_serial_rto_days": round(tot_h / 24.0, 2),
            }
        )

    # DR architecture cost vs RTO & Total Cost of Risk (TCOR)
    # Illustrative baseline annual infra spend C0 = $2.4M/yr
    base_infra_musd = 2.4
    outage_cost_per_h_musd = 0.15  # Illustrative $150k/h regulatory + ops + reputation cost
    p_wipeout_yr = 5.0e-4          # Baseline annual CP deletion risk (without soft-delete fix)
    p_wipeout_elevated_yr = 5.0e-3 # Higher-frequency regional/CP disruption (1 in 200 yr)

    dr_options = []
    specs = [
        ("冷重建（独立 GCS + 跨云不可变备份）", 1.08, 215.3, 1.0, "数据零损，但恢复达 1–2 周"),
        ("试点灯（独立控制面骨架 + 不可变 IaC + 持续日志归档）", 1.35, 36.0, 0.25, "RTO 压至 1.5 天，成本仅增 25%"),
        ("热备（异云/自建 30% 容量 SDDC + 准实时复制）", 1.65, 8.0, 0.08, "小时级切换，运维双栈复杂度上升"),
        ("跨云双活（双独立控制面 100% 容量）", 2.30, 0.5, 0.01, "RTO 分钟级，但造价翻倍且引入脑裂风险"),
    ]
    for name, mult, rto_h, rpo_h, note in specs:
        infra_yr = base_infra_musd * mult
        exp_loss_base = p_wipeout_yr * rto_h * outage_cost_per_h_musd
        exp_loss_elev = p_wipeout_elevated_yr * rto_h * outage_cost_per_h_musd
        dr_options.append(
            {
                "architecture": name,
                "cost_multiplier": mult,
                "annual_infra_musd": round(infra_yr, 3),
                "rto_hours": rto_h,
                "rpo_hours": rpo_h,
                "expected_outage_loss_p5e4_musd": round(exp_loss_base, 4),
                "tcor_p5e4_musd": round(infra_yr + exp_loss_base, 4),
                "expected_outage_loss_p5e3_musd": round(exp_loss_elev, 4),
                "tcor_p5e3_musd": round(infra_yr + exp_loss_elev, 4),
                "tradeoff": note,
            }
        )

    return {
        "inputs_illustrative": {
            "backup_volume_tb": data_tb,
            "effective_restore_gbps": effective_gbps,
            "tb_per_hour": round(tb_per_hour, 3),
            "base_annual_infra_musd": base_infra_musd,
            "outage_cost_per_hour_musd": outage_cost_per_h_musd,
            "p_wipeout_yr_baseline": p_wipeout_yr,
            "p_wipeout_yr_elevated": p_wipeout_elevated_yr,
        },
        "cold_rebuild_stages": stages,
        "rto_summary": {
            "serial_total_hours": round(total_serial_h, 2),
            "serial_total_days": round(total_serial_h / 24.0, 2),
            "pipelined_core_hours": round(pipelined_core_h, 2),
            "pipelined_core_days": round(pipelined_core_h / 24.0, 2),
            "long_tail_full_hours": round(long_tail_full_h, 2),
            "long_tail_full_days": round(long_tail_full_h / 24.0, 2),
            "data_transfer_share_pct": round((t_data_transfer / total_serial_h) * 100.0, 2),
            "non_transfer_overhead_hours": round(total_serial_h - t_data_transfer, 2),
        },
        "throughput_sensitivity": throughput_sweep,
        "dr_cost_rto_frontier": dr_options,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-15 quantitative verification models")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    result = {
        "chapter": "PM-15",
        "incident": "Google Cloud & UniSuper 2024 GCVE Private Cloud Accidental Deletion",
        "model_1_common_cause_isolation": model_common_cause_isolation(),
        "model_2_latent_ttl_and_soft_delete": model_latent_ttl_and_soft_delete(),
        "model_3_cold_rebuild_rto_and_cost": model_cold_rebuild_rto_and_cost(),
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    m1 = result["model_1_common_cause_isolation"]
    m2 = result["model_2_latent_ttl_and_soft_delete"]
    m3 = result["model_3_cold_rebuild_rto_and_cost"]

    print("=== PM-15 定量复算结果（全部示意参数均标明口径）===\n")
    print("[模型 1] 单控制面跨双区共因删毁 vs 独立控制面/备份隔离")
    av = m1["availability_outage_comparison"]
    dl = m1["permanent_data_loss_comparison"]
    print(f"  单控制面跨 2 区年均全毁概率: {av['single_cp_2zones_actual_topology']:.6e} "
          f"(控制面共因是双区物理共毁的 {av['cp_to_dual_zone_phys_ratio']} 倍)")
    print(f"  单控制面扩至 3 区年均全毁概率: {av['single_cp_3zones_ceiling']:.6e} (撞上共因天花板)")
    print(f"  同云双独立控制面 (beta=0.05): {av['dual_cp_same_provider']:.6e} (改善 {av['gain_dual_cp_same_provider_x']}x)")
    print(f"  跨云双独立控制面 (beta=0.005): {av['dual_cp_cross_cloud']:.6e} (改善 {av['gain_dual_cp_cross_cloud_x']}x)")
    print(f"  永久丢数概率 — 无外部备份: {dl['no_external_backup']:.6e}")
    print(f"  永久丢数概率 — GCS Bucket Lock: {dl['gcs_bucket_lock_same_provider']:.6e} (降低 {dl['reduction_gcs_lock_x']}x)")
    print(f"  永久丢数概率 — GCS + 跨云不可变备份: {dl['gcs_plus_cross_cloud_immutable_vault']:.6e} "
          f"(降低 {dl['reduction_gcs_plus_cross_cloud_x']}x)\n")

    print("[模型 2] 365 天静默 TTL 暴露与软删除宽限期拦截概率")
    print(f"  3 次提前通知单独拦截率 (p_ack=0.65): {m2['inputs_illustrative']['p_abort_by_3_warnings_pct']}%")
    for row in m2["pre_trigger_audit_scenarios"]:
        print(f"  巡检[{row['scenario']}]: 365天内检出={row['p_detect_within_365d_pct']}% | 漏网={row['p_escape_to_trigger_pct']}%")
    for row in m2["soft_delete_grace_interception"]:
        print(f"  宽限期 {row['grace_days']:>2d} 天: 无通知生产拦截={row['p_intercept_no_warn_prod_pct']:.4f}% | "
              f"无通知保守拦截={row['p_intercept_no_warn_conservative_pct']:.4f}% | "
              f"通知+宽限保守拦截={row['p_intercept_warn_plus_grace_conservative_pct']:.5f}% | "
              f"全护栏(+HITL)漏删率={row['p_residual_hard_delete_full_guard']:.3e}")
    print()

    print("[模型 3] 120 TB 私有云全量冷重建 RTO 分解与成本-RTO 权衡")
    rto = m3["rto_summary"]
    for st in m3["cold_rebuild_stages"]:
        print(f"  {st['stage']}: {st['hours']} h")
    print(f"  串行总 RTO: {rto['serial_total_hours']} h ({rto['serial_total_days']} 天) | "
          f"核心流水线 RTO: {rto['pipelined_core_hours']} h ({rto['pipelined_core_days']} 天) | "
          f"长尾全业务恢复: {rto['long_tail_full_hours']} h ({rto['long_tail_full_days']} 天)")
    print(f"  数据回灌占比: {rto['data_transfer_share_pct']}% | 非传输固定开销: {rto['non_transfer_overhead_hours']} h")
    for opt in m3["dr_cost_rto_frontier"]:
        print(f"  方案[{opt['architecture']}]: 成本={opt['cost_multiplier']}x (${opt['annual_infra_musd']}M/yr) | "
              f"RTO={opt['rto_hours']}h | TCOR(p=5e-4)=${opt['tcor_p5e4_musd']}M | TCOR(p=5e-3)=${opt['tcor_p5e3_musd']}M")


if __name__ == "__main__":
    main()
