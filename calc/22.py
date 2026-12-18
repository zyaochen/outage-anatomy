#!/usr/bin/env python3
"""Quantitative verification models for PM-22 (Anthropic 2025 Silent Degradation).

Pure Python 3 standard library. Supports human-readable output and `--json`.

Models:
  1. Sticky-session misrouting amplification: how 0.8% -> 16% per-request
     misrouting scales to ~30% affected Claude Code users and creates severe
     within-session persistence & bimodal user-experience polarization.
  2. Silent HTTP 200 semantic degradation detection: fixed-horizon two-sample
     z-test vs Wald's SPRT sample sizes and detection latency across aggregate
     dilution (0.8%, 16%) and pool-isolated canary probing (100%), plus rare
     abnormal-token detection (TPU corruption).
  3. 3x3 heterogeneous hardware (Trainium/GPU/TPU) x 3 concurrent independent
     defects attribution confusion matrix (Bayes posterior under black-box
     complaints vs stratified telemetry) and independent-pool canary isolation
     overhead analysis.

All non-published parameters (e.g., baseline eval pass rate, fleet hardware
share, session count distributions) are explicitly flagged as illustrative
(示意) in both output and code comments.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def normal_ppf(p: float) -> float:
    """Acklam's rational approximation for standard normal inverse CDF."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"p must be in (0, 1), got {p}")
    a = [
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    ]
    b = [
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    ]
    c = [
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    ]
    d = [
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    ]
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
        ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
    )


def binom_tail(k_min: int, n: int, p: float) -> float:
    """Exact P(Binomial(n, p) >= k_min)."""
    return sum(math.comb(n, k) * (p**k) * ((1.0 - p) ** (n - k)) for k in range(k_min, n + 1))


def markov_bad_turn_dist(k_turns: int, p_bad: float, stickiness: float) -> dict[str, float]:
    """Exact DP for a 2-state sticky-routing Markov chain over K turns.

    State 0 = Good pool, State 1 = Misrouted 1M pool.
    Initial: P(state_1 = 1) = p_bad.
    Transition: with prob `stickiness`, stay on current server; with prob
    `1 - stickiness`, re-sample server independently (prob p_bad of Bad).
    """
    p_bb = stickiness + (1.0 - stickiness) * p_bad
    p_gb = (1.0 - stickiness) * p_bad
    p_bg = 1.0 - p_bb
    p_gg = 1.0 - p_gb

    # dp[bad_count][state] = probability
    dp = [[0.0, 0.0] for _ in range(k_turns + 1)]
    dp[0][0] = 1.0 - p_bad
    dp[1][1] = p_bad

    for _ in range(2, k_turns + 1):
        nxt = [[0.0, 0.0] for _ in range(k_turns + 1)]
        for c in range(k_turns):
            g_prob, b_prob = dp[c][0], dp[c][1]
            if g_prob > 0.0:
                nxt[c][0] += g_prob * p_gg
                nxt[c + 1][1] += g_prob * p_gb
            if b_prob > 0.0:
                nxt[c][0] += b_prob * p_bg
                nxt[c + 1][1] += b_prob * p_bb
        dp = nxt

    probs = [dp[c][0] + dp[c][1] for c in range(k_turns + 1)]
    p_ge_1 = 1.0 - probs[0]
    half_k = (k_turns + 1) // 2
    p_ge_half = sum(probs[c] for c in range(half_k, k_turns + 1))
    p_all_bad = probs[k_turns]
    mean_bad = sum(c * probs[c] for c in range(k_turns + 1))
    cond_mean_bad = mean_bad / p_ge_1 if p_ge_1 > 0.0 else 0.0
    var_frac = sum(((c / k_turns) - p_bad) ** 2 * probs[c] for c in range(k_turns + 1))
    return {
        "p_ge_1_bad_turn": round(p_ge_1, 6),
        "p_ge_half_bad_turns": float(f"{p_ge_half:.6e}"),
        "p_all_bad_turns": round(p_all_bad, 6),
        "expected_bad_turns": round(mean_bad, 4),
        "cond_expected_bad_turns_given_hit": round(cond_mean_bad, 4),
        "var_bad_fraction": round(var_frac, 6),
    }


def model_1_sticky_amplification() -> dict[str, Any]:
    """Model 1: Sticky routing user reach & within-session persistence."""
    # Multi-session user reach: P(>=1 misrouted session) = 1 - (1 - p)^S
    reach_table = []
    for label, p in [("initial_0.8pct_Aug05", 0.008), ("peak_16pct_Aug31", 0.16)]:
        for s_sessions in [1, 2, 3, 5, 10, 20, 45]:
            reach = 1.0 - (1.0 - p) ** s_sessions
            reach_table.append(
                {
                    "regime": label,
                    "p_misroute": p,
                    "sessions_S": s_sessions,
                    "user_reach_prob": round(reach, 4),
                }
            )

    # Composite multi-week Claude Code user reach (illustrative 示意 session mix):
    # 24 baseline sessions at 0.8% + 1 peak session at 16% -> ~30.67%
    p_comp_24_1 = 1.0 - ((1.0 - 0.008) ** 24) * (1.0 - 0.16)
    # 2 sessions during peak window at 16% -> 29.44%
    p_peak_2 = 1.0 - (1.0 - 0.16) ** 2
    # 44 sessions at 0.8% alone -> 29.77%
    p_base_44 = 1.0 - (1.0 - 0.008) ** 44

    # Within-session damage over K=10 turns (illustrative coding loop)
    k_turns = 10
    within_session = {}
    for regime_name, p in [("initial_0.8pct", 0.008), ("peak_16pct", 0.16)]:
        within_session[regime_name] = {}
        for s_label, s_val in [
            ("stateless_s=0.00", 0.0),
            ("sticky_s=0.90", 0.90),
            ("sticky_s=0.95", 0.95),
            ("pure_sticky_s=1.00", 1.0),
        ]:
            within_session[regime_name][s_label] = markov_bad_turn_dist(k_turns, p, s_val)

    # Amplification ratios (pure sticky vs stateless)
    stateless_peak_half = within_session["peak_16pct"]["stateless_s=0.00"]["p_ge_half_bad_turns"]
    sticky_peak_half = within_session["peak_16pct"]["pure_sticky_s=1.00"]["p_ge_half_bad_turns"]
    stateless_init_half = within_session["initial_0.8pct"]["stateless_s=0.00"]["p_ge_half_bad_turns"]
    sticky_init_half = within_session["initial_0.8pct"]["pure_sticky_s=1.00"]["p_ge_half_bad_turns"]

    # Variance amplification ratio: pure sticky Var = p(1-p), stateless Var = p(1-p)/K -> exact factor K
    var_ratio_k10 = (
        within_session["peak_16pct"]["pure_sticky_s=1.00"]["var_bad_fraction"]
        / within_session["peak_16pct"]["stateless_s=0.00"]["var_bad_fraction"]
    )

    return {
        "k_turns_illustrative": k_turns,
        "composite_30pct_explanations_illustrative": {
            "24_sessions_at_0.8pct_plus_1_at_16pct": round(p_comp_24_1, 4),
            "2_sessions_at_16pct": round(p_peak_2, 4),
            "44_sessions_at_0.8pct": round(p_base_44, 4),
        },
        "reach_table": reach_table,
        "within_session_k10": within_session,
        "catastrophic_session_amplification_ge_5_of_10": {
            "peak_16pct_sticky_vs_stateless_x": round(sticky_peak_half / stateless_peak_half, 2),
            "initial_0.8pct_sticky_vs_stateless_x": round(sticky_init_half / stateless_init_half, 1),
            "user_experience_variance_ratio_k10_x": round(var_ratio_k10, 2),
        },
    }


def two_sample_z_n(q0: float, q1: float, alpha: float = 0.01, power: float = 0.90) -> int:
    """Required sample size PER ARM for a one-sided two-sample z-test of proportions."""
    z_a = normal_ppf(1.0 - alpha)
    z_b = normal_ppf(power)
    p_bar = 0.5 * (q0 + q1)
    num = (
        z_a * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
        + z_b * math.sqrt(q0 * (1.0 - q0) + q1 * (1.0 - q1))
    ) ** 2
    den = (q0 - q1) ** 2
    return math.ceil(num / den)


def one_sample_z_n(q0: float, q1: float, alpha: float = 0.01, power: float = 0.90) -> int:
    """Required sample size for a one-sided one-sample z-test against known baseline q0."""
    z_a = normal_ppf(1.0 - alpha)
    z_b = normal_ppf(power)
    num = (z_a * math.sqrt(q0 * (1.0 - q0)) + z_b * math.sqrt(q1 * (1.0 - q1))) ** 2
    den = (q0 - q1) ** 2
    return math.ceil(num / den)


def wald_sprt_asn(q0: float, q1: float, alpha: float = 0.01, beta: float = 0.10) -> dict[str, float]:
    """Wald's SPRT Average Sample Number (ASN) under H1 (q = q1) vs H0 (q = q0)."""
    a_bound = math.log((1.0 - beta) / alpha)
    b_bound = math.log(beta / (1.0 - alpha))
    # KL(q1 || q0) = E_{H1}[log(P_1(X)/P_0(X))]
    kl_1_0 = q1 * math.log(q1 / q0) + (1.0 - q1) * math.log((1.0 - q1) / (1.0 - q0))
    # KL(q0 || q1) = -E_{H0}[log(P_1(X)/P_0(X))]
    kl_0_1 = q0 * math.log(q0 / q1) + (1.0 - q0) * math.log((1.0 - q0) / (1.0 - q1))
    asn_h1 = ((1.0 - beta) * a_bound + beta * b_bound) / kl_1_0
    asn_h0 = -((1.0 - alpha) * b_bound + alpha * a_bound) / kl_0_1
    return {
        "upper_threshold_A": round(a_bound, 4),
        "lower_threshold_B": round(b_bound, 4),
        "kl_q1_q0": round(kl_1_0, 8),
        "asn_under_H1": math.ceil(asn_h1),
        "asn_under_H0": math.ceil(asn_h0),
    }


def model_2_silent_eval_detection() -> dict[str, Any]:
    """Model 2: Fixed-horizon z-test vs SPRT for HTTP 200 semantic drift."""
    # Illustrative parameters (示意):
    # Baseline hard coding/reasoning canary eval pass rate q0 = 0.85.
    # A misconfigured 1M pool drops pass rate by delta_pool = 0.25 (0.85 -> 0.60).
    # Canary continuous eval throughput = 500 evals/hour per arm.
    q0 = 0.85
    delta_pool = 0.25
    alpha = 0.01
    beta = 0.10
    power = 1.0 - beta
    eval_rate_per_hour = 500.0

    scenarios = []
    for name, traffic_share in [
        ("global_unstratified_0.8pct_Aug05", 0.008),
        ("global_unstratified_16pct_Aug31", 0.16),
        ("pool_isolated_canary_100pct", 1.00),
    ]:
        delta = traffic_share * delta_pool
        q1 = q0 - delta
        n_two = two_sample_z_n(q0, q1, alpha=alpha, power=power)
        n_one = one_sample_z_n(q0, q1, alpha=alpha, power=power)
        sprt = wald_sprt_asn(q0, q1, alpha=alpha, beta=beta)
        sprt_saving_vs_one = 1.0 - (sprt["asn_under_H1"] / n_one)
        scenarios.append(
            {
                "scenario": name,
                "affected_traffic_share": traffic_share,
                "q0_baseline": q0,
                "q1_degraded": round(q1, 4),
                "abs_pass_rate_drop": round(delta, 4),
                "two_sample_z_n_per_arm": n_two,
                "two_sample_detect_hours_at_500_per_h": round(n_two / eval_rate_per_hour, 2),
                "one_sample_z_n": n_one,
                "one_sample_detect_hours_at_500_per_h": round(n_one / eval_rate_per_hour, 2),
                "sprt_asn_H1": sprt["asn_under_H1"],
                "sprt_detect_hours_at_500_per_h": round(sprt["asn_under_H1"] / eval_rate_per_hour, 3),
                "sprt_detect_minutes_at_500_per_h": round((sprt["asn_under_H1"] / eval_rate_per_hour) * 60.0, 2),
                "sprt_saving_vs_fixed_one_sample_pct": round(sprt_saving_vs_one * 100.0, 1),
            }
        )

    # Speedup ratio: global 0.8% vs pool-isolated 100%
    n_global_08 = scenarios[0]["two_sample_z_n_per_arm"]
    n_pool_100 = scenarios[2]["two_sample_z_n_per_arm"]

    # Rare abnormal-token online detector (Defect 2: TPU Thai/Chinese gibberish tokens)
    # Illustrative: baseline false-positive rate p0 = 1e-4, corrupted pool p1 = 5e-3 (50x jump)
    p0_tok = 1e-4
    p1_tok = 5e-3
    tok_sprt = wald_sprt_asn(p0_tok, p1_tok, alpha=1e-4, beta=0.01)
    tok_fixed_one = one_sample_z_n(p0_tok, p1_tok, alpha=1e-4, power=0.99)
    # At 500 req/s on 1P TPU pool
    tok_rate_rps = 500.0

    return {
        "parameters_illustrative": {
            "q0_baseline_pass_rate": q0,
            "delta_pool_on_bad_server": delta_pool,
            "alpha_one_sided": alpha,
            "power_1_minus_beta": power,
            "eval_rate_per_hour": eval_rate_per_hour,
        },
        "semantic_eval_scenarios": scenarios,
        "stratification_sample_reduction_factor_0.8pct_to_100pct": round(n_global_08 / n_pool_100, 1),
        "abnormal_token_detector_illustrative": {
            "p0_clean_rate": p0_tok,
            "p1_corrupted_rate": p1_tok,
            "llr_per_abnormal_token": round(math.log(p1_tok / p0_tok), 3),
            "sprt_asn_H1_responses": tok_sprt["asn_under_H1"],
            "sprt_detect_seconds_at_500rps": round(tok_sprt["asn_under_H1"] / tok_rate_rps, 2),
            "fixed_one_sample_responses": tok_fixed_one,
            "fixed_detect_seconds_at_500rps": round(tok_fixed_one / tok_rate_rps, 2),
        },
    }


def entropy_bits(probs: list[float]) -> float:
    return -sum(p * math.log2(p) for p in probs if p > 0.0)


def model_3_attribution_and_isolation() -> dict[str, Any]:
    """Model 3: 3x3 hardware x 3 concurrent defects attribution confusion & canary cost."""
    # During Aug 25 - Sep 2 overlap on 1P API, 3 independent bugs + normal noise generate user tickets.
    # Illustrative priors P(Cause) among degraded complaints (示意):
    #   B1: 1M context misrouting (Sonnet 4, multi-HW) -> 0.45
    #   B2: TPU token probability corruption (Opus 4/4.1, Sonnet 4 on TPU) -> 0.20
    #   B3: XLA:TPU approx top-k miscompilation (Haiku 3.5, suspected Sonnet 4/Opus 3 on TPU) -> 0.20
    #   N0: Baseline subjective user perception / prompt variance -> 0.15
    priors = {"B1_ctx_misroute": 0.45, "B2_tpu_token_corrupt": 0.20, "B3_xla_topk_bug": 0.20, "N0_baseline_noise": 0.15}
    causes = list(priors.keys())

    # Observable symptom categories in unstratified community reports (示意):
    #   S1: Subtle reasoning/context drop ("feels dumber")
    #   S2: Foreign/garbled characters ("random Thai/Chinese")
    #   S3: Code/tool syntax breakage ("broken diffs / bad JSON")
    likelihoods = {
        "B1_ctx_misroute": {"S1_subtle_drop": 0.65, "S2_garbled_char": 0.05, "S3_code_syntax": 0.30},
        "B2_tpu_token_corrupt": {"S1_subtle_drop": 0.15, "S2_garbled_char": 0.55, "S3_code_syntax": 0.30},
        "B3_xla_topk_bug": {"S1_subtle_drop": 0.50, "S2_garbled_char": 0.10, "S3_code_syntax": 0.40},
        "N0_baseline_noise": {"S1_subtle_drop": 0.70, "S2_garbled_char": 0.02, "S3_code_syntax": 0.28},
    }
    symptoms = ["S1_subtle_drop", "S2_garbled_char", "S3_code_syntax"]

    # Bayes posterior P(Cause | Symptom) under black-box unstratified tickets
    posterior_unstratified: dict[str, dict[str, float]] = {}
    symptom_marginals: dict[str, float] = {}
    map_accuracy_unstratified = 0.0
    avg_entropy_unstratified = 0.0

    for s in symptoms:
        p_s = sum(priors[c] * likelihoods[c][s] for c in causes)
        symptom_marginals[s] = round(p_s, 4)
        post = {c: (priors[c] * likelihoods[c][s]) / p_s for c in causes}
        posterior_unstratified[s] = {c: round(v, 4) for c, v in post.items()}
        map_accuracy_unstratified += p_s * max(post.values())
        avg_entropy_unstratified += p_s * entropy_bits(list(post.values()))

    # Now add stratified telemetry tags: (hw_platform in {GPU, TPU, Trainium}, pool_id in {200K, 1M}, model)
    # Illustrative hardware split on 1P API: GPU 40%, TPU 35%, Trainium 25%.
    # With pool_id + hw_platform + xla_rev tags attached to every trace:
    # - B1 is uniquely identified whenever short-context request lands on pool_id == 1M (99% precision)
    # - B2 & B3 only happen on hw_platform == TPU, separated by compiler rev & char-anomaly score (96% precision)
    # - N0 occurs uniformly on clean cells -> overall stratified attribution accuracy ~96.5%
    # Compute exact posterior on TPU-tagged subset for S1/S2/S3 assuming pool_id already isolates B1:
    tpu_priors = {"B2_tpu_token_corrupt": 0.40, "B3_xla_topk_bug": 0.40, "N0_baseline_noise": 0.20}
    tpu_causes = list(tpu_priors.keys())
    # Adding char-anomaly + exact-vs-approx top-k diff probe boosts likelihood separation:
    tpu_probe_likelihood = {
        "B2_tpu_token_corrupt": {"P_char_spike": 0.92, "P_topk_drift": 0.05, "P_clean": 0.03},
        "B3_xla_topk_bug": {"P_char_spike": 0.04, "P_topk_drift": 0.91, "P_clean": 0.05},
        "N0_baseline_noise": {"P_char_spike": 0.01, "P_topk_drift": 0.03, "P_clean": 0.96},
    }
    probes = ["P_char_spike", "P_topk_drift", "P_clean"]
    tpu_map_acc = 0.0
    tpu_avg_ent = 0.0
    for pr in probes:
        p_pr = sum(tpu_priors[c] * tpu_probe_likelihood[c][pr] for c in tpu_causes)
        post = {c: (tpu_priors[c] * tpu_probe_likelihood[c][pr]) / p_pr for c in tpu_causes}
        tpu_map_acc += p_pr * max(post.values())
        tpu_avg_ent += p_pr * entropy_bits(list(post.values()))

    # Hypothesis space & canary isolation cost across 4 models x 3 HW platforms x 2 context pools = 24 cells
    n_models = 4
    n_hw = 3
    n_pools = 2
    n_cells = n_models * n_hw * n_pools
    n_concurrent_bugs = 3
    non_empty_bug_subsets = (2**n_concurrent_bugs) - 1

    # Canary isolation overhead model (illustrative 示意):
    # - Dedicated static canary slice per cell = 2.0% fleet capacity
    # - Continuous synthetic + shadow equivalence eval token compute = 0.8% fleet capacity
    # - Cross-platform parity diff (exact top-k reference on GPU vs TPU/Trainium) = 0.5% fleet capacity
    canary_slice_pct = 2.0
    continuous_eval_pct = 0.8
    parity_diff_pct = 0.5
    total_isolation_overhead_pct = round(canary_slice_pct + continuous_eval_pct + parity_diff_pct, 2)

    # Wave rollout timing (4 waves: 1% -> 5% -> 25% -> 100%, 30 min soak per wave)
    wave_soak_min = 30
    n_waves = 4
    total_rollout_hours = (wave_soak_min * n_waves) / 60.0

    return {
        "parameters_illustrative": {
            "priors_unstratified": priors,
            "fleet_cells": {"models": n_models, "hw_platforms": n_hw, "context_pools": n_pools, "total_cells": n_cells},
            "non_empty_concurrent_bug_subsets": non_empty_bug_subsets,
        },
        "unstratified_blackbox_attribution": {
            "symptom_marginals": symptom_marginals,
            "posterior_P_cause_given_symptom": posterior_unstratified,
            "map_correct_attribution_rate": round(map_accuracy_unstratified, 4),
            "misattribution_rate": round(1.0 - map_accuracy_unstratified, 4),
            "avg_conditional_entropy_bits": round(avg_entropy_unstratified, 4),
            "prior_entropy_bits": round(entropy_bits(list(priors.values())), 4),
        },
        "stratified_telemetry_tpu_probes": {
            "map_correct_attribution_rate": round(tpu_map_acc, 4),
            "misattribution_rate": round(1.0 - tpu_map_acc, 4),
            "avg_conditional_entropy_bits": round(tpu_avg_ent, 4),
        },
        "canary_isolation_cost_illustrative": {
            "dedicated_canary_slice_pct": canary_slice_pct,
            "continuous_eval_compute_pct": continuous_eval_pct,
            "cross_hw_parity_diff_pct": parity_diff_pct,
            "total_fleet_overhead_pct": total_isolation_overhead_pct,
            "max_blast_radius_pct": canary_slice_pct,
            "staggered_4wave_rollout_hours": total_rollout_hours,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PM-22 quantitative verification models")
    parser.add_argument("--json", action="store_true", help="Output JSON format")
    args = parser.parse_args()

    result = {
        "chapter": "PM-22",
        "title": "Anthropic 2025 Silent Degradation (Misrouting + TPU Corruption + XLA Top-K)",
        "model_1_sticky_amplification": model_1_sticky_amplification(),
        "model_2_silent_eval_detection": model_2_silent_eval_detection(),
        "model_3_attribution_and_isolation": model_3_attribution_and_isolation(),
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print("=== PM-22 定量复算结果（Anthropic 2025 静默劣化）===\n")
    m1 = result["model_1_sticky_amplification"]
    print("[模型 1] 粘性会话对误路由的用户触达率与单会话持续受损放大（K=10 轮，示意）")
    comp = m1["composite_30pct_explanations_illustrative"]
    print(f"  - 24 次基线会话(0.8%) + 1 次峰值会话(16%) 至少踩坑 1 次概率: {comp['24_sessions_at_0.8pct_plus_1_at_16pct']*100:.2f}%")
    print(f"  - 峰值窗口仅发起 2 次会话(16%) 至少踩坑 1 次概率: {comp['2_sessions_at_16pct']*100:.2f}%")
    print(f"  - 纯基线期 44 次会话(0.8%) 至少踩坑 1 次概率: {comp['44_sessions_at_0.8pct']*100:.2f}%")
    amp = m1["catastrophic_session_amplification_ge_5_of_10"]
    p_st_0 = m1["within_session_k10"]["peak_16pct"]["stateless_s=0.00"]["p_ge_half_bad_turns"]
    p_st_1 = m1["within_session_k10"]["peak_16pct"]["pure_sticky_s=1.00"]["p_ge_half_bad_turns"]
    p_in_0 = m1["within_session_k10"]["initial_0.8pct"]["stateless_s=0.00"]["p_ge_half_bad_turns"]
    p_in_1 = m1["within_session_k10"]["initial_0.8pct"]["pure_sticky_s=1.00"]["p_ge_half_bad_turns"]
    print(f"  - 16% 峰值期半数以上轮次受损概率: 无状态 {p_st_0*100:.2f}% -> 纯粘性 {p_st_1*100:.2f}% ({amp['peak_16pct_sticky_vs_stateless_x']}x)")
    print(f"  - 0.8% 初期半数以上轮次受损概率: 无状态 {p_in_0:.2e} -> 纯粘性 {p_in_1*100:.2f}% ({amp['initial_0.8pct_sticky_vs_stateless_x']}x)")
    print(f"  - 个体受损比例方差放大（体验撕裂度, K=10）: {amp['user_experience_variance_ratio_k10_x']}x\n")

    m2 = result["model_2_silent_eval_detection"]
    print("[模型 2] HTTP 200 静默语义劣化：固定双样本 z 检验 vs Wald SPRT（示意 q0=0.85, 池内降 0.25, 500 eval/h）")
    for sc in m2["semantic_eval_scenarios"]:
        print(
            f"  - {sc['scenario']}: q1={sc['q1_degraded']:.4f} | "
            f"双样本z={sc['two_sample_z_n_per_arm']:,}/臂 ({sc['two_sample_detect_hours_at_500_per_h']}h) | "
            f"单样本z={sc['one_sample_z_n']:,} | "
            f"SPRT ASN={sc['sprt_asn_H1']:,} ({sc['sprt_detect_minutes_at_500_per_h']}min, 省 {sc['sprt_saving_vs_fixed_one_sample_pct']}%)"
        )
    print(
        f"  - 池级分层隔离相对 0.8% 全局稀释的样本量压缩倍数: "
        f"{m2['stratification_sample_reduction_factor_0.8pct_to_100pct']:,.1f}x"
    )
    tok = m2["abnormal_token_detector_illustrative"]
    print(
        f"  - 异常字符在线检测(p0=1e-4 -> p1=5e-3, 500rps): "
        f"单次异常 LLR={tok['llr_per_abnormal_token']}, SPRT ASN={tok['sprt_asn_H1_responses']} 次响应 ({tok['sprt_detect_seconds_at_500rps']}s)\n"
    )

    m3 = result["model_3_attribution_and_isolation"]
    ub = m3["unstratified_blackbox_attribution"]
    st = m3["stratified_telemetry_tpu_probes"]
    ci = m3["canary_isolation_cost_illustrative"]
    print("[模型 3] 3 异构硬件 × 3 并发缺陷归因混淆矩阵与隔离金丝雀成本（示意）")
    print(
        f"  - 黑盒口碑工单归因: MAP 准确率 {ub['map_correct_attribution_rate']*100:.2f}%, "
        f"误归因率 {ub['misattribution_rate']*100:.2f}%, 条件熵 {ub['avg_conditional_entropy_bits']:.3f} bits "
        f"(先验熵 {ub['prior_entropy_bits']:.3f} bits)"
    )
    print(
        f"  - 分层遥测+TPU 专项探针归因: MAP 准确率 {st['map_correct_attribution_rate']*100:.2f}%, "
        f"误归因率 {st['misattribution_rate']*100:.2f}%, 条件熵 {st['avg_conditional_entropy_bits']:.3f} bits"
    )
    print(
        f"  - 24 逻辑单元独立金丝雀+连续评测+跨平台等价性校验总算力开销: {ci['total_fleet_overhead_pct']}%, "
        f"爆炸半径上限 {ci['max_blast_radius_pct']}%, 4 波次滚动发布耗时 {ci['staggered_4wave_rollout_hours']}h"
    )


if __name__ == "__main__":
    main()
