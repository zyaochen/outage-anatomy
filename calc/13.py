#!/usr/bin/env python3
"""Quantitative reconstruction models for PM-13 (Slack 2021-01-04 TGW Metastable Outage).

Pure Python 3 standard library. Run directly for human-readable tables, or with --json.

Models:
  1. I/O-blocking CPU drop & reverse autoscaling feedback gain (Apache worker saturation).
  2. 1,200-instance 14-minute burst vs provision-service RLIMIT_NOFILE & ASG zombie lockup.
  3. LB Panic Threshold degraded throughput vs strict health-check ejection cascade.

Official facts from Slack Engineering's postmortem (2021-01-04, PST = UTC-8):
  - 14:57 UTC: alert & incident escalation; message send success dropped to 99% (normal >99.999%).
  - 15:00 UTC: top-of-hour reminder/cron spike; Apache worker threads exhausted; total outage.
  - 15:01-15:15 UTC: autoscaler attempted to add 1,200 Web instances in 14 min (85.71 inst/min).
  - 16:15 UTC: provision-service recovered; healthy Web instances began entering slowly.
  - 17:15 UTC: baseline Web capacity reached; LB panic mode + client retries -> degraded usable.
  - 18:40 UTC: AWS manually scaled TGW across all AZs; full recovery (~3 h 43 min = 223 min).

All non-published architectural parameters are explicitly tagged as illustrative (示意).
"""

import argparse
import json
import math
import sys


def model_1_reverse_autoscaling():
    """Model 1: TGW packet loss -> Apache worker I/O saturation -> CPU drop -> reverse scale-down."""
    # Illustrative single Web instance parameters (8 vCPU, Apache worker pool)
    workers = 256           # Apache worker threads per host (illustrative)
    vcpus = 8               # vCPUs per Web host (illustrative)
    t_cpu_ms = 2.0          # Pure CPU work per request (ms, illustrative)
    t_io_ms = 48.0          # Normal cross-TGW backend I/O wait per request (ms, illustrative)
    t_base_ms = t_cpu_ms + t_io_ms  # 50 ms normal RTT
    lambda_0 = 2400.0       # Normal offered load per host (req/s, illustrative)
    rpc_hops = 4            # Sequential cross-TGW RPC calls per Web request (illustrative)
    pkts_per_rpc = 3        # Critical packets per RPC (SYN/req/resp, illustrative)
    rto0_ms = 200.0         # Linux TCP_RTO_MIN = 200 ms
    t_cap_ms = 5000.0       # Per-request upstream timeout cap (ms, illustrative)
    cpu_scale_down_thr = 0.30
    worker_scale_up_thr = 0.75

    sweep = []
    for loss_pct in (0.0, 1.0, 2.0, 5.0, 10.0, 15.0, 20.0):
        p = loss_pct / 100.0
        # Probability an RPC experiences at least one packet loss
        q = 1.0 - (1.0 - p) ** pkts_per_rpc
        # Expected TCP retransmit backoff delay per RPC (up to 3 backoffs: 200, 400, 800 ms)
        extra_rpc_ms = q * rto0_ms + (q ** 2) * (2 * rto0_ms) + (q ** 3) * (4 * rto0_ms)
        t_req_ms = min(t_base_ms + rpc_hops * extra_rpc_ms, t_cap_ms)
        t_req_s = t_req_ms / 1000.0

        # Little's Law: active workers capped by W; effective throughput capped by W / T
        active_workers = min(float(workers), lambda_0 * t_req_s)
        worker_util = active_workers / workers
        lambda_eff = min(lambda_0, workers / t_req_s)
        cpu_util = (lambda_eff * (t_cpu_ms / 1000.0)) / vcpus
        drop_ratio = 1.0 - (lambda_eff / lambda_0)

        if cpu_util < cpu_scale_down_thr and worker_util >= worker_scale_up_thr:
            signal_conflict = "SPLIT_BRAIN(CPU<30%_SCALE_DOWN vs WORKER>=75%_SCALE_UP)"
        elif worker_util >= worker_scale_up_thr:
            signal_conflict = "SCALE_UP(WORKER)"
        else:
            signal_conflict = "STEADY"

        sweep.append(
            {
                "tgw_loss_pct": loss_pct,
                "rpc_loss_prob": round(q, 4),
                "req_latency_ms": round(t_req_ms, 1),
                "active_workers": round(active_workers, 1),
                "worker_util_pct": round(worker_util * 100.0, 2),
                "effective_rps": round(lambda_eff, 1),
                "cpu_util_pct": round(cpu_util * 100.0, 2),
                "rejected_pct": round(drop_ratio * 100.0, 2),
                "autoscaler_signal": signal_conflict,
            }
        )

    # Reverse-feedback loop simulation: 1,000-node fleet, CPU rule fires before manual disable
    # Assume each 1-min step where CPU < 30% removes 8% of fleet, and retry traffic pushes TGW
    # loss up from 8% proportionally to (1 + 0.6 * overload_ratio) capped at 25%.
    fleet_n0 = 1000
    total_offered = fleet_n0 * lambda_0
    scale_down_step = 0.08
    loop_steps = []
    n_cur = float(fleet_n0)
    p_cur = 0.08
    for minute in range(0, 7):
        q = 1.0 - (1.0 - p_cur) ** pkts_per_rpc
        extra_rpc_ms = q * rto0_ms + (q ** 2) * (2 * rto0_ms) + (q ** 3) * (4 * rto0_ms)
        t_req_s = min(t_base_ms + rpc_hops * extra_rpc_ms, t_cap_ms) / 1000.0
        per_host_offered = total_offered / n_cur
        lambda_eff = min(per_host_offered, workers / t_req_s)
        cpu_util = (lambda_eff * (t_cpu_ms / 1000.0)) / vcpus
        worker_util = min(1.0, per_host_offered * t_req_s / workers)
        fleet_eff_ratio = (n_cur * lambda_eff) / total_offered
        loop_steps.append(
            {
                "minute": minute,
                "fleet_nodes": round(n_cur),
                "tgw_loss_pct": round(p_cur * 100.0, 2),
                "per_host_cpu_pct": round(cpu_util * 100.0, 2),
                "per_host_worker_pct": round(worker_util * 100.0, 2),
                "fleet_goodput_pct": round(fleet_eff_ratio * 100.0, 2),
            }
        )
        if cpu_util < cpu_scale_down_thr:
            n_next = n_cur * (1.0 - scale_down_step)
            # Shrinking fleet intensifies retry pressure on TGW (illustrative positive gain)
            retry_amp = 1.0 + 0.35 * (1.0 - fleet_eff_ratio)
            p_cur = min(0.25, 0.08 * retry_amp * (fleet_n0 / n_next) ** 0.5)
            n_cur = n_next

    return {
        "params_illustrative": {
            "workers_per_host": workers,
            "vcpus_per_host": vcpus,
            "t_cpu_ms": t_cpu_ms,
            "t_io_ms": t_io_ms,
            "lambda_0_rps": lambda_0,
            "rpc_hops": rpc_hops,
            "rto0_ms": rto0_ms,
            "cpu_scale_down_threshold": cpu_scale_down_thr,
            "worker_scale_up_threshold": worker_scale_up_thr,
        },
        "loss_sweep": sweep,
        "reverse_feedback_loop": loop_steps,
    }


def model_2_provision_nofile_and_zombies():
    """Model 2: 1,200 instances in 14 min -> RLIMIT_NOFILE exhaustion & ASG MaxSize zombie lockup."""
    # Official Slack figures: 1,200 instances requested over 14 minutes (15:01-15:15 UTC)
    burst_instances = 1200
    burst_minutes = 14.0
    launch_rate_per_min = burst_instances / burst_minutes  # 85.714 inst/min

    # Illustrative provision-service & ASG parameters
    fds_per_job = 12        # Sockets/pipes per concurrent provisioning job (illustrative)
    base_fds = 128          # Listening sockets, logs, metrics, DB pools (illustrative)
    tau_normal_min = 1.5    # Normal provisioning duration (90 s, illustrative)
    tau_degraded_min = 8.0  # Stalled provisioning duration under TGW drop (illustrative)
    steady_rate_per_min = 20.0

    # AWS API calls per instance launch + tag + attach + register (illustrative)
    api_calls_per_inst = 18
    aws_api_quota_per_min = 900  # Burst rate 85.71 * 18 = 1543 calls/min > 900

    fd_limits = []
    for nofile in (1024, 4096, 8192):
        avail = nofile - base_fds
        steady_fds = base_fds + steady_rate_per_min * tau_normal_min * fds_per_job
        burst_clean_fds = base_fds + launch_rate_per_min * tau_normal_min * fds_per_job
        burst_loss_fds = base_fds + launch_rate_per_min * tau_degraded_min * fds_per_job
        fd_arrival_per_min = launch_rate_per_min * fds_per_job
        # Time until EMFILE when stalled jobs hold FDs for tau_degraded_min
        if burst_loss_fds > nofile:
            t_emfile_min = avail / fd_arrival_per_min
        else:
            t_emfile_min = None
        fd_limits.append(
            {
                "rlimit_nofile": nofile,
                "steady_fds": round(steady_fds, 1),
                "burst_no_loss_fds": round(burst_clean_fds, 1),
                "burst_with_loss_fds": round(burst_loss_fds, 1),
                "fd_arrival_per_min": round(fd_arrival_per_min, 1),
                "time_to_emfile_min": round(t_emfile_min, 2) if t_emfile_min is not None else None,
                "exhausted": burst_loss_fds > nofile,
            }
        )

    # ASG zombie saturation timeline (illustrative ASG baseline 1000, MaxSize 2000)
    asg_baseline = 1000
    asg_max_size = 2000
    t_emfile_4096 = (4096 - base_fds) / (launch_rate_per_min * fds_per_job)  # ~3.86 min
    # Before EMFILE, only a tiny fraction (say 15%) finish provisioning under TGW loss;
    # after EMFILE, 0% finish provisioning -> all new EC2 instances become zombies.
    pre_emfile_success_rate = 0.15
    asg_timeline = []
    healthy_added = 0.0
    zombies = 0.0
    launched_total = 0.0
    for minute in range(0, 15):
        if minute > 0:
            room = max(0.0, asg_max_size - (asg_baseline + launched_total))
            step_launch = min(launch_rate_per_min, room)
            launched_total += step_launch
            if minute <= math.ceil(t_emfile_4096):
                good = step_launch * pre_emfile_success_rate
            else:
                good = 0.0
            healthy_added += good
            zombies += step_launch - good
        total_ec2 = asg_baseline + launched_total
        asg_timeline.append(
            {
                "minute_after_1501": minute,
                "ec2_in_asg": round(total_ec2),
                "asg_utilization_pct": round(total_ec2 / asg_max_size * 100.0, 1),
                "healthy_added": round(healthy_added),
                "zombie_instances": round(zombies),
                "headroom_remaining": round(max(0.0, asg_max_size - total_ec2)),
            }
        )

    burst_api_per_min = launch_rate_per_min * api_calls_per_inst
    return {
        "official_burst": {
            "requested_instances": burst_instances,
            "window_minutes": burst_minutes,
            "launch_rate_per_min": round(launch_rate_per_min, 2),
        },
        "params_illustrative": {
            "fds_per_job": fds_per_job,
            "base_fds": base_fds,
            "tau_normal_min": tau_normal_min,
            "tau_degraded_min": tau_degraded_min,
            "api_calls_per_inst": api_calls_per_inst,
            "aws_api_quota_per_min": aws_api_quota_per_min,
            "burst_api_calls_per_min": round(burst_api_per_min, 1),
            "api_quota_oversubscription": round(burst_api_per_min / aws_api_quota_per_min, 2),
            "asg_baseline": asg_baseline,
            "asg_max_size": asg_max_size,
        },
        "nofile_analysis": fd_limits,
        "asg_zombie_timeline": asg_timeline,
    }


def model_3_panic_threshold():
    """Model 3: LB Panic Mode degraded throughput vs strict health-check ejection collapse."""
    fleet_n = 1000              # Total Web endpoints behind LB (illustrative)
    user_qps = 600_000.0        # Total offered user QPS (600 req/s per host, illustrative)
    node_cap_deg = 800.0        # Degraded per-host safe capacity under TGW loss (illustrative)
    panic_threshold = 0.50      # Envoy default panic_threshold = 50%

    # Part A: Strict health-check ejection vs Panic Mode as perceived-healthy fraction h drops
    ejection_rows = []
    for h_pct in (100, 80, 75, 60, 50, 40, 20, 10):
        h = h_pct / 100.0
        # Strict ejection: all traffic concentrated on h * N hosts
        strict_per_host = user_qps / (h * fleet_n)
        strict_overloaded = strict_per_host > node_cap_deg
        # When overloaded beyond capacity, strict ejection triggers health-check cascade -> 0
        strict_eff_qps = 0.0 if strict_overloaded else user_qps * 0.75

        # Panic mode: if h < panic_threshold, spread across all N hosts
        panic_active = h < panic_threshold
        panic_per_host = (user_qps / fleet_n) if panic_active else strict_per_host
        panic_overloaded = panic_per_host > node_cap_deg
        ejection_rows.append(
            {
                "healthy_marked_pct": h_pct,
                "strict_per_host_rps": round(strict_per_host, 1),
                "strict_state": "CASCADE_COLLAPSE" if strict_overloaded else "SERVING",
                "strict_goodput_k_rps": round(strict_eff_qps / 1000.0, 1),
                "panic_active": panic_active,
                "panic_per_host_rps": round(panic_per_host, 1),
                "panic_state": (
                    "PANIC_BOUNDED"
                    if panic_active and not panic_overloaded
                    else ("OVERLOADED" if panic_overloaded else "NORMAL_SERVING")
                ),
            }
        )

    # Part B: Inside Panic Mode (h < 50%), impact of true zombie ratio z and client retry attempts R
    s_req = 0.75  # Live degraded host single-attempt success rate under TGW loss (illustrative)
    panic_retry_matrix = []
    for z_pct in (0, 10, 20, 35, 50):
        z = z_pct / 100.0
        p1 = (1.0 - z) * s_req  # Single-attempt success rate when LB sprays uniformly
        row = {"true_zombie_pct": z_pct, "single_attempt_success_pct": round(p1 * 100.0, 2)}
        for attempts in (1, 2, 3):
            # Expected attempts per user request = sum_{i=0}^{R-1} (1 - p1)^i
            fail_p = 1.0 - p1
            load_mult = sum(fail_p ** i for i in range(attempts))
            per_host_rps = (user_qps / fleet_n) * load_mult
            user_success = 1.0 - (fail_p ** attempts)
            saturated = per_host_rps > node_cap_deg
            row[f"R{attempts}_success_pct"] = round(user_success * 100.0, 2)
            row[f"R{attempts}_load_mult"] = round(load_mult, 3)
            row[f"R{attempts}_per_host_rps"] = round(per_host_rps, 1)
            row[f"R{attempts}_safe"] = not saturated
        panic_retry_matrix.append(row)

    return {
        "params_illustrative": {
            "fleet_n": fleet_n,
            "user_qps": user_qps,
            "baseline_per_host_rps": user_qps / fleet_n,
            "degraded_node_cap_rps": node_cap_deg,
            "panic_threshold_pct": panic_threshold * 100.0,
            "critical_healthy_fraction_pct": round((user_qps / (fleet_n * node_cap_deg)) * 100.0, 1),
            "live_host_single_attempt_success": s_req,
        },
        "strict_vs_panic_sweep": ejection_rows,
        "panic_zombie_retry_matrix": panic_retry_matrix,
    }


def main():
    parser = argparse.ArgumentParser(description="PM-13 quantitative models")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    out = {
        "incident": "PM-13 Slack 2021-01-04 TGW Metastable Outage",
        "official_duration_minutes": 223,  # 14:57 UTC -> 18:40 UTC (3 h 43 min)
        "model_1_reverse_autoscaling": model_1_reverse_autoscaling(),
        "model_2_provision_nofile_and_zombies": model_2_provision_nofile_and_zombies(),
        "model_3_panic_threshold": model_3_panic_threshold(),
    }

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    print("=== PM-13 Quantitative Reconstruction (Slack 2021-01-04) ===")
    print("Official outage window: 14:57 UTC -> 18:40 UTC (3 h 43 min = 223 min)\n")

    print("[Model 1] TGW Packet Loss -> Apache Worker Saturation -> CPU Drop (Illustrative host: 8 vCPU, 256 workers)")
    print(f"{'Loss%':>6} {'RPC_q':>7} {'Lat_ms':>8} {'WkUtil%':>8} {'EffRPS':>8} {'CPU%':>7} {'Rej%':>7}  Signal")
    for r in out["model_1_reverse_autoscaling"]["loss_sweep"]:
        print(
            f"{r['tgw_loss_pct']:6.1f} {r['rpc_loss_prob']:7.4f} {r['req_latency_ms']:8.1f} "
            f"{r['worker_util_pct']:8.2f} {r['effective_rps']:8.1f} {r['cpu_util_pct']:7.2f} "
            f"{r['rejected_pct']:7.2f}  {r['autoscaler_signal']}"
        )

    print("\n[Model 1b] Reverse CPU Scale-Down Positive Feedback Loop (1,000-node fleet, -8%/min)")
    print(f"{'Min':>4} {'Nodes':>6} {'Loss%':>7} {'CPU%':>7} {'Wk%':>7} {'Goodput%':>9}")
    for r in out["model_1_reverse_autoscaling"]["reverse_feedback_loop"]:
        print(
            f"{r['minute']:4d} {r['fleet_nodes']:6d} {r['tgw_loss_pct']:7.2f} "
            f"{r['per_host_cpu_pct']:7.2f} {r['per_host_worker_pct']:7.2f} {r['fleet_goodput_pct']:9.2f}"
        )

    print("\n[Model 2] 1,200 Instances in 14 Min (85.71/min) -> RLIMIT_NOFILE & AWS API Quota")
    m2 = out["model_2_provision_nofile_and_zombies"]
    p2 = m2["params_illustrative"]
    print(
        f"AWS API demand: {p2['burst_api_calls_per_min']} calls/min vs quota {p2['aws_api_quota_per_min']}/min "
        f"({p2['api_quota_oversubscription']}x oversubscribed)"
    )
    print(f"{'NOFILE':>7} {'SteadyFD':>9} {'CleanBurst':>11} {'LossBurst':>10} {'TimeToEMFILE_m':>15}")
    for r in m2["nofile_analysis"]:
        t_str = f"{r['time_to_emfile_min']:.2f}" if r["time_to_emfile_min"] is not None else "SAFE"
        print(
            f"{r['rlimit_nofile']:7d} {r['steady_fds']:9.1f} {r['burst_no_loss_fds']:11.1f} "
            f"{r['burst_with_loss_fds']:10.1f} {t_str:>15}"
        )

    print("\n[Model 2b] ASG MaxSize Zombie Lockup (Baseline 1,000, MaxSize 2,000)")
    print(f"{'Min':>4} {'EC2':>6} {'ASG%':>6} {'GoodAdd':>8} {'Zombies':>8} {'Headroom':>9}")
    for r in m2["asg_zombie_timeline"]:
        if r["minute_after_1501"] in (0, 2, 4, 6, 8, 10, 12, 14):
            print(
                f"{r['minute_after_1501']:4d} {r['ec2_in_asg']:6d} {r['asg_utilization_pct']:6.1f} "
                f"{r['healthy_added']:8d} {r['zombie_instances']:8d} {r['headroom_remaining']:9d}"
            )

    print("\n[Model 3] Strict Health-Check Ejection vs LB Panic Threshold (50%)")
    print(f"{'Healthy%':>9} {'StrictRPS':>10} {'StrictState':>18} {'PanicOn':>8} {'PanicRPS':>9} {'PanicState':>15}")
    for r in out["model_3_panic_threshold"]["strict_vs_panic_sweep"]:
        print(
            f"{r['healthy_marked_pct']:9d} {r['strict_per_host_rps']:10.1f} {r['strict_state']:>18} "
            f"{str(r['panic_active']):>8} {r['panic_per_host_rps']:9.1f} {r['panic_state']:>15}"
        )

    print("\n[Model 3b] Panic Mode: True Zombie Ratio vs Client Retry Attempts (s_req=0.75, cap=800 rps)")
    print(f"{'Zombie%':>8} {'P1%':>7} {'R2_Succ%':>9} {'R2_RPS':>8} {'R2_Safe':>8} {'R3_Succ%':>9} {'R3_RPS':>8} {'R3_Safe':>8}")
    for r in out["model_3_panic_threshold"]["panic_zombie_retry_matrix"]:
        print(
            f"{r['true_zombie_pct']:8d} {r['single_attempt_success_pct']:7.2f} "
            f"{r['R2_success_pct']:9.2f} {r['R2_per_host_rps']:8.1f} {str(r['R2_safe']):>8} "
            f"{r['R3_success_pct']:9.2f} {r['R3_per_host_rps']:8.1f} {str(r['R3_safe']):>8}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
