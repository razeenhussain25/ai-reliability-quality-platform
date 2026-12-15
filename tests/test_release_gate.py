import json
import tempfile
import unittest
from pathlib import Path

from observability import release_gate as gate


def result(case, suite="api/ask", status="passed", attempt=1, browser=None):
    return {"test_suite": suite, "test_case_id": case, "browser": browser,
            "attempt": attempt, "test_status": status}


def healthy(extra=()):
    return [result("API-ASK-001"), result("API-AUTH-001", "api/auth"),
            result("UI-ASK-001", "chromium/ask", browser="chromium"), *extra]


RAG_PASS = {"gate": "pass", "gate_reasons": [], "cases": 30, "cases_with_failures": 6,
            "execution_id": "run_x"}


def decide(results, rag=RAG_PASS, **options):
    return gate.decide(gate.qa_summary(results), rag, **options)


class QaSummary(unittest.TestCase):
    def test_counts_and_pass_rate_per_project(self):
        qa = gate.qa_summary(healthy([result("API-ASK-002", status="failed")]))
        self.assertEqual((qa["total"], qa["passed"], qa["failed"]), (4, 3, 1))
        self.assertEqual(qa["projects"]["api"]["pass_rate"], 0.6667)
        self.assertEqual(qa["projects"]["chromium"]["pass_rate"], 1.0)
        self.assertEqual(qa["projects"]["api"]["failed_ids"], ["API-ASK-002"])

    def test_only_the_final_attempt_counts(self):
        qa = gate.qa_summary([result("A", status="failed"), result("A", attempt=2)])
        self.assertEqual((qa["total"], qa["passed"], qa["failed"], qa["flaky"]), (1, 1, 0, 1))
        qa = gate.qa_summary([result("A", attempt=1), result("A", status="failed", attempt=2)])
        self.assertEqual((qa["total"], qa["failed"], qa["flaky"]), (1, 1, 0))

    def test_same_case_in_two_browsers_is_two_tests(self):
        qa = gate.qa_summary([result("UI-1", "chromium/x", browser="chromium"),
                              result("UI-1", "chromium/x", browser="firefox")])
        self.assertEqual(qa["total"], 2)

    def test_skipped_is_not_a_pass_and_not_in_the_rate(self):
        qa = gate.qa_summary([result("A"), result("B", status="skipped")])
        self.assertEqual((qa["passed"], qa["skipped"], qa["executed"]), (1, 1, 1))
        self.assertEqual(qa["pass_rate"], 1.0)

    def test_no_results_gives_an_empty_summary(self):
        qa = gate.qa_summary([])
        self.assertEqual((qa["total"], qa["pass_rate"], qa["projects"]), (0, None, {}))


class Verdict(unittest.TestCase):
    def test_everything_green_passes(self):
        verdict = decide(healthy())
        self.assertEqual((verdict["verdict"], verdict["exit_code"]), ("pass", 0))
        self.assertEqual(verdict["failures"] + verdict["errors"] + verdict["warnings"], [])

    def test_a_failed_test_blocks_and_is_named(self):
        for status in gate.FAILED:
            verdict = decide(healthy([result("API-SEC-002", status=status)]))
            self.assertEqual(verdict["exit_code"], 1, status)
            self.assertIn("API-SEC-002", verdict["failures"][0])
            self.assertIn("api", verdict["failures"][0])

    def test_flaky_test_warns_but_does_not_block(self):
        verdict = decide(healthy([result("API-X", status="failed"), result("API-X", attempt=2)]))
        self.assertEqual(verdict["exit_code"], 0)
        self.assertIn("API-X", verdict["warnings"][0])
        self.assertIn("flaky", verdict["warnings"][0])

    def test_skipped_test_warns_but_does_not_block(self):
        verdict = decide(healthy([result("API-S", status="skipped")]))
        self.assertEqual(verdict["exit_code"], 0)
        self.assertIn("API-S", verdict["warnings"][0])

    def test_missing_or_fully_skipped_project_cannot_be_trusted(self):
        api_only = [r for r in healthy() if r["browser"] is None]
        self.assertEqual(decide(api_only)["exit_code"], 2)
        self.assertIn("chromium", decide(api_only)["errors"][0])
        skipped = api_only + [result("UI-1", "chromium/x", "skipped", browser="chromium")]
        self.assertEqual(decide(skipped)["exit_code"], 2)

    def test_missing_results_cannot_be_trusted(self):
        self.assertEqual(gate.decide(None, RAG_PASS)["exit_code"], 2)
        self.assertEqual(gate.decide(gate.qa_summary(healthy()), None)["exit_code"], 2)

    def test_rag_failure_blocks_with_its_reasons(self):
        rag = dict(RAG_PASS, gate="fail", gate_reasons=["critical: RAG-001 grounded"])
        verdict = decide(healthy(), rag)
        self.assertEqual(verdict["exit_code"], 1)
        self.assertEqual(verdict["failures"], ["rag: critical: RAG-001 grounded"])

    def test_qa_and_rag_failures_are_both_listed(self):
        rag = dict(RAG_PASS, gate="fail", gate_reasons=["regression: RAG-002 recall_at_k 1 -> 0.5"])
        verdict = decide(healthy([result("API-Z", status="failed")]), rag)
        self.assertEqual(len(verdict["failures"]), 2)

    def test_untrustworthy_evidence_beats_a_failure(self):
        verdict = decide(healthy([result("API-Z", status="failed")]),
                         errors=["telemetry: 1 QA record(s) rejected by the contract"])
        self.assertEqual((verdict["verdict"], verdict["exit_code"]), ("error", 2))
        self.assertTrue(verdict["failures"])


class ExitCodeCheck(unittest.TestCase):
    def test_runner_exit_code_must_agree_with_telemetry(self):
        green, red = (gate.qa_summary(healthy()),
                      gate.qa_summary(healthy([result("A", status="failed")])))
        self.assertIsNone(gate.check_exit_code(0, green))
        self.assertIsNone(gate.check_exit_code(1, red))
        self.assertIn("exited 0", gate.check_exit_code(0, red))
        self.assertIn("exited 1", gate.check_exit_code(1, green))

    def test_flaky_pass_agrees_with_exit_code_zero(self):
        qa = gate.qa_summary(healthy([result("A", status="failed"), result("A", attempt=2)]))
        self.assertIsNone(gate.check_exit_code(0, qa))


class Report(unittest.TestCase):
    def report(self):
        verdict = decide(healthy([result("API-Z", status="failed")]))
        return {"pipeline_id": "pipe_x", "started_at_utc": "t0", "ended_at_utc": "t1",
                "environment": "local", "git_commit": None,
                "steps": [{"name": "qa", "status": "failed", "exit_code": 1, "seconds": 1.5,
                           "detail": "a | b\nc"}],
                "qa": gate.qa_summary(healthy([result("API-Z", status="failed")])),
                "rag": RAG_PASS, "telemetry": {}, "curation": None, **verdict}

    def test_markdown_states_verdict_reasons_and_limits(self):
        text = gate.markdown(self.report())
        self.assertIn("Verdict: **FAIL** (exit 1)", text)
        self.assertIn("API-Z", text)
        self.assertIn("not a claim that quality is acceptable", text)
        self.assertNotIn("a | b", text)  # table cells cannot break the table

    def test_write_creates_json_and_markdown(self):
        with tempfile.TemporaryDirectory() as folder:
            path = gate.write(self.report(), Path(folder) / "out")
            self.assertEqual(path.name, "release_gate.md")
            data = json.loads((path.parent / "release_gate.json").read_text(encoding="utf-8"))
            self.assertEqual(data["exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
