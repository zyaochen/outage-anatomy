"""Tests for tools/arith.py and calc/01.py..22.py: python3 -m unittest discover -s tools -v"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path

import arith

ROOT = Path(__file__).resolve().parent.parent


class ArithFormulaTest(unittest.TestCase):
    def test_dns_retry_amp(self) -> None:
        r = arith.dns_retry_amp()
        self.assertEqual(r["chapter"], "PM-01")
        self.assertAlmostEqual(r["app_amplification_x"], 20.0)
        self.assertAlmostEqual(r["human_amplification_x"], 10.0)
        self.assertAlmostEqual(r["total_amplification_x"], 30.0)
        self.assertAlmostEqual(r["normal_miss_qps"], 20.0)
        self.assertAlmostEqual(r["normal_inflight"], 0.4)
        self.assertAlmostEqual(r["outage_inbound_qps"], 60_000.0)
        self.assertAlmostEqual(r["naive_inflight"], 600_000.0)
        self.assertAlmostEqual(r["naive_inflight_multiplier_x"], 1_500_000.0)
        self.assertAlmostEqual(r["coalesced_upstream_qps"], 5.0)
        self.assertAlmostEqual(r["coalesced_inflight"], 50.0)
        self.assertAlmostEqual(r["coalesced_reduction_x"], 12_000.0)
        with self.assertRaises(ValueError):
            arith.dns_retry_amp(normal_cache_hit=1.0)

    def test_redos_backtrack(self) -> None:
        r = arith.redos_backtrack(input_bytes=1000)
        self.assertEqual(r["chapter"], "PM-02")
        self.assertEqual(r["backtrack_states_cubic"], 167_668_501)
        self.assertEqual(r["thompson_nfa_ops"], 2000)
        self.assertEqual(r["dfa_byte_steps"], 1000)
        self.assertAlmostEqual(r["bt_ms"], 1676.685, places=3)
        self.assertAlmostEqual(r["dfa_ms"], 0.002, places=6)
        self.assertAlmostEqual(r["capped_worst_ms"], 0.1, places=4)
        self.assertAlmostEqual(r["match_limit_speedup_x"], 16_766.9, places=1)
        r20 = arith.redos_backtrack(input_bytes=20)
        self.assertEqual(r20["backtrack_states_cubic"], 1771)
        self.assertEqual(r20["thompson_nfa_ops"], 40)
        with self.assertRaises(ValueError):
            arith.redos_backtrack(input_bytes=0)

    def test_cdn_escape_budget(self) -> None:
        r = arith.cdn_escape_budget()
        self.assertEqual(r["chapter"], "PM-03")
        self.assertAlmostEqual(r["annual_budget_min"], 52.56, places=2)
        self.assertAlmostEqual(r["single_cdn_eq_outage_min"], 41.65, places=2)
        self.assertAlmostEqual(r["single_cdn_budget_consumed_pct"], 79.24, places=2)
        self.assertAlmostEqual(r["effective_exposed_min"], 3.0, places=2)
        self.assertAlmostEqual(r["multi_cdn_eq_outage_min"], 1.275, places=4)
        self.assertAlmostEqual(r["multi_cdn_budget_consumed_pct"], 2.43, places=2)
        self.assertAlmostEqual(r["budget_reduction_pct"], 96.94, places=2)
        self.assertAlmostEqual(r["compression_x"], 32.67, places=2)
        with self.assertRaises(ValueError):
            arith.cdn_escape_budget(slo=1.0)

    def test_pareto_blast(self) -> None:
        r = arith.pareto_blast()
        self.assertEqual(r["chapter"], "PM-04")
        self.assertEqual(r["n_total_sites"], 475)
        self.assertEqual(r["n_legacy_sites"], 456)
        self.assertAlmostEqual(r["density_multiplier_x"], 24.0, places=2)
        self.assertAlmostEqual(r["zipf_exponent_s"], 0.9686, places=4)
        self.assertAlmostEqual(r["blast_compression_uniform_x"], 19.0, places=2)
        self.assertAlmostEqual(r["canary_smallest_mcp_traffic_pct"], 0.78, places=2)
        self.assertAlmostEqual(r["blast_compression_smallest_x"], 63.89, places=2)
        self.assertAlmostEqual(r["actual_lost_traffic_min"], 26.5, places=2)
        self.assertAlmostEqual(r["lost_traffic_min_reduction_x"], 677.2, places=1)
        with self.assertRaises(ValueError):
            arith.pareto_blast(n_mcp=10, canary_mcps=11)

    def test_all_to_all_threads(self) -> None:
        r = arith.all_to_all_threads()
        self.assertEqual(r["chapter"], "PM-07")
        self.assertEqual(r["n_crit_servers"], 7993)
        self.assertEqual(r["threads_per_host"], 33_196)
        self.assertEqual(r["overflow_threads"], 428)
        self.assertTrue(r["exceeds_limit"])
        self.assertEqual(r["fleet_peer_threads"], 8100 * 4 * 8099)
        self.assertEqual(r["servers_per_cell"], 507)
        self.assertEqual(r["cell_threads_per_host"], 2824)
        self.assertAlmostEqual(r["host_thread_reduction_pct"], 91.49, places=2)
        self.assertAlmostEqual(r["cell_blast_radius_pct"], 6.25, places=2)
        r_safe = arith.all_to_all_threads(n_servers=7850)
        self.assertFalse(r_safe["exceeds_limit"])
        self.assertEqual(r_safe["threads_per_host"], 32_196)

    def test_enactor_toctou(self) -> None:
        r = arith.enactor_toctou()
        self.assertEqual(r["chapter"], "PM-09")
        self.assertAlmostEqual(r["min_stall_s"], 600.0, places=1)
        self.assertAlmostEqual(r["p_collision_given_stall_pct"], 20.0, places=2)
        self.assertAlmostEqual(r["fleet_hazard_per_yr"], 0.15, places=4)
        self.assertAlmostEqual(r["mtbf_yr"], 6.67, places=2)
        self.assertAlmostEqual(r["cum_prob_1yr_pct"], 13.93, places=2)
        self.assertAlmostEqual(r["cum_prob_horizon_pct"], 52.76, places=2)
        self.assertEqual(r["with_cas_fencing_pct"], 0.0)
        with self.assertRaises(ValueError):
            arith.enactor_toctou(n_enactors=0)

    def test_backup_decay(self) -> None:
        r = arith.backup_decay()
        self.assertEqual(r["chapter"], "PM-12")
        self.assertAlmostEqual(r["naive_all_fail_prob"], 1e-5, places=10)
        self.assertAlmostEqual(r["single_layer_silent_fail_prob"], 0.7631, places=4)
        self.assertAlmostEqual(r["remaining_layers_ind_fail_prob"], 0.3390, places=4)
        self.assertAlmostEqual(r["total_fail_prob_with_ccf"], 0.4580, places=4)
        self.assertAlmostEqual(r["effective_recovery_prob"], 0.5420, places=4)
        self.assertAlmostEqual(r["risk_amplification_vs_naive_x"], 45_802.0, places=0)
        r_fresh = arith.backup_decay(months_untested=1.0)
        self.assertGreater(r_fresh["effective_recovery_prob"], 0.80)

    def test_boltdb_write_amp(self) -> None:
        r = arith.boltdb_write_amp()
        self.assertEqual(r["chapter"], "PM-14")
        self.assertAlmostEqual(r["space_amplification_x"], 8.80, places=2)
        self.assertEqual(r["free_pages"], 975_821)
        self.assertAlmostEqual(r["freelist_mb_decimal"], 7.807, places=3)
        self.assertAlmostEqual(r["raw_freelist_amp_x"], 476.5, places=1)
        self.assertAlmostEqual(r["total_commit_amp_x"], 478.0, places=1)
        self.assertAlmostEqual(r["usl_n_peak"], 48.99, places=2)
        self.assertAlmostEqual(r["usl_c_before"], 12.47, places=2)
        self.assertAlmostEqual(r["usl_c_after_same_beta"], 10.17, places=2)
        self.assertAlmostEqual(r["usl_c_after_cross_numa"], 6.71, places=2)
        self.assertAlmostEqual(r["throughput_change_cross_numa_pct"], -46.2, places=1)
        self.assertAlmostEqual(r["wait_inflation_cross_numa_x"], 1.86, places=2)

    def test_ups_peukert(self) -> None:
        r = arith.ups_peukert()
        self.assertEqual(r["chapter"], "PM-16")
        self.assertAlmostEqual(r["t_hold_min"], 3.98, places=2)
        self.assertAlmostEqual(r["retention_pct"], 39.8, places=1)
        self.assertAlmostEqual(r["gap_vs_manual_min"], -17.02, places=2)
        self.assertAlmostEqual(r["gap_vs_15min"], -11.02, places=2)
        self.assertAlmostEqual(r["gap_vs_30min"], -26.02, places=2)
        r_design = arith.ups_peukert(l_actual=0.70, soh=1.0, v_drop=1.0, eta_jar=1.0)
        self.assertAlmostEqual(r_design["t_hold_min"], 10.0, places=2)
        with self.assertRaises(ValueError):
            arith.ups_peukert(peukert_k=0.9)

    def test_quorum_colocation(self) -> None:
        r = arith.quorum_colocation(p_building=1e-4, p_replica=0.0)
        self.assertEqual(r["chapter"], "PM-17")
        self.assertAlmostEqual(r["loss_111"], 2.9998e-8, places=12)
        self.assertAlmostEqual(r["loss_210"], 1e-4, places=10)
        self.assertAlmostEqual(r["amplification_x"], 3333.56, places=2)
        self.assertAlmostEqual(r["nines_111"], 7.52, places=2)
        self.assertAlmostEqual(r["nines_210"], 4.00, places=2)
        self.assertAlmostEqual(r["nines_lost"], 3.52, places=2)
        r_comb = arith.quorum_colocation(p_building=1e-4, p_replica=1e-3)
        self.assertGreater(r_comb["amplification_x"], 25.0)
        self.assertLess(r_comb["amplification_x"], 35.0)

    def test_ring_rollout_blast(self) -> None:
        r = arith.ring_rollout_blast()
        self.assertEqual(r["chapter"], "PM-18")
        self.assertEqual(r["ring0_hosts"], 8500)
        self.assertAlmostEqual(r["global_person_hours"], 2_125_000.0, places=2)
        self.assertAlmostEqual(r["global_person_days_8h"], 265_625.0, places=2)
        self.assertAlmostEqual(r["global_person_years_2000h"], 1062.5, places=2)
        self.assertAlmostEqual(r["ring0_person_hours"], 2125.0, places=2)
        self.assertAlmostEqual(r["blast_compression_x"], 1000.0, places=2)
        self.assertAlmostEqual(r["blast_reduction_pct"], 99.9, places=2)
        self.assertAlmostEqual(r["full_rollout_min"], 120.0, places=1)

    def test_sticky_eval_sprt(self) -> None:
        r = arith.sticky_eval_sprt()
        self.assertEqual(r["chapter"], "PM-22")
        self.assertAlmostEqual(r["user_reach_prob"], 0.2944, places=4)
        self.assertAlmostEqual(r["sticky_catastrophic_amp_x"], 12.3, places=1)
        self.assertAlmostEqual(r["variance_amplification_x"], 10.0, places=1)
        self.assertEqual(r["two_sample_n_diluted"], 834_377)
        self.assertEqual(r["one_sample_n_diluted"], 416_526)
        self.assertEqual(r["two_sample_n_isolated"], 81)
        self.assertEqual(r["one_sample_n_isolated"], 35)
        self.assertEqual(r["sprt_asn_isolated"], 21)
        self.assertAlmostEqual(
            r["stratification_sample_reduction_x"], 10_301.0, places=1
        )
        self.assertAlmostEqual(r["sprt_detect_min_isolated"], 2.52, places=2)


class ArithCliTest(unittest.TestCase):
    def test_all_mode_text_and_json(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = arith.main(["--all"])
        self.assertEqual(rc, 0)
        text = out.getvalue()
        self.assertEqual(len(arith.MODELS), 12)
        for name in arith.MODELS:
            self.assertIn(name, text)

        out_json = io.StringIO()
        with contextlib.redirect_stdout(out_json):
            rc_json = arith.main(["--all", "--json"])
        self.assertEqual(rc_json, 0)
        data = json.loads(out_json.getvalue())
        self.assertEqual(set(data.keys()), set(arith.MODELS.keys()))

    def test_subcommand_cli_and_errors(self) -> None:
        for name in arith.MODELS:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = arith.main([name, "--json"])
            self.assertEqual(rc, 0, msg=f"subcommand {name} failed")
            parsed = json.loads(out.getvalue())
            self.assertEqual(parsed["model"], name)

        out_err = io.StringIO()
        with contextlib.redirect_stdout(out_err), contextlib.redirect_stderr(out_err):
            self.assertEqual(arith.main([]), 2)
            self.assertEqual(arith.main(["redos_backtrack", "--input-bytes", "0"]), 2)
            self.assertEqual(arith.main(["unknown_model"]), 2)


class CalcScriptsBatchTest(unittest.TestCase):
    def test_all_22_calc_scripts_json_and_exit_zero(self) -> None:
        calc_dir = ROOT / "calc"
        expected = [f"{i:02d}.py" for i in range(1, 23)]
        actual = sorted(p.name for p in calc_dir.glob("[0-9][0-9].py"))
        self.assertEqual(actual, expected)

        for filename in expected:
            script = calc_dir / filename
            with self.subTest(script=filename):
                res = subprocess.run(
                    [sys.executable, str(script), "--json"],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                self.assertEqual(
                    res.returncode,
                    0,
                    msg=f"{filename} --json exited {res.returncode}: {res.stderr}",
                )
                parsed = json.loads(res.stdout)
                self.assertIsInstance(parsed, dict)
                self.assertTrue(parsed, msg=f"{filename} --json emitted empty JSON")


if __name__ == "__main__":
    unittest.main()
