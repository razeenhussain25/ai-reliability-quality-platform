import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observability import run_pipeline as pipeline
from observability.writer import TelemetryWriter, new_id, utc_now

SECRET = "s3cret-value-that-must-not-leak"
HEALTHY = [("api/ask", "API-ASK-001", None, "passed", 1),
           ("api/auth", "API-AUTH-001", None, "passed", 1),
           ("chromium/ask", "UI-ASK-001", "chromium", "passed", 1)]
CATEGORY = {"failed": "assertion", "timed_out": "timeout"}


def fake_qa(tests=HEALTHY, exit_code=0, write=True, junk=False):
    """A stand-in for the Playwright suite: writes what its reporter would write."""
    def runner(raw, execution_id, port, timeout):
        if write:
            writer = TelemetryWriter(raw, execution_id, "playwright_qa")
            writer.write("run", module_name="playwright_api_qa", application_id="demo_support",
                         environment="local", application_version="0.1.0",
                         started_at_utc=utc_now(), ended_at_utc=utc_now())
            for suite, case, browser, status, attempt in tests:
                writer.write("test_result", result_id=new_id("res"), test_suite=suite,
                             test_case_id=case, attempt=attempt, browser=browser,
                             test_status=status, duration_ms=5,
                             error_category=CATEGORY.get(status))
            if junk:
                with writer.path.open("a", encoding="utf-8") as handle:
                    handle.write("not json\n")
        return exit_code
    return runner


def fake_rag(gate="pass", reasons=()):
    calls = []

    def runner(raw, out):
        calls.append((raw, out))
        execution_id = new_id("run")
        TelemetryWriter(raw, execution_id, "rag_eval").write(
            "run", module_name="rag_evaluation", application_id="demo_support",
            environment="local", application_version="0.1.0", started_at_utc=utc_now())
        return {"gate": gate, "gate_reasons": list(reasons), "cases": 30,
                "cases_with_failures": 6, "execution_id": execution_id}
    runner.calls = calls
    return runner


class PipelineCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def run_it(self, qa=None, rag=None):
        return pipeline.run_pipeline(
            raw=self.dir / "raw", curated=self.dir / "curated",
            report_dir=self.dir / "gate", rag_report=self.dir / "rag",
            qa_runner=qa or fake_qa(), rag_runner=rag or fake_rag())

    def step(self, report, name):
        return next(s for s in report["steps"] if s["name"] == name)


class Verdicts(PipelineCase):
    def test_green_run_passes_and_writes_everything(self):
        report = self.run_it()
        self.assertEqual((report["verdict"], report["exit_code"]), ("pass", 0))
        self.assertEqual([s["status"] for s in report["steps"]], ["ok"] * 4)
        self.assertEqual(report["qa"]["total"], 3)
        for name in ("release_gate.json", "release_gate.md"):
            self.assertTrue((self.dir / "gate" / name).is_file(), name)
        self.assertTrue((self.dir / "curated" / "fact_test_results.csv").is_file())
        self.assertEqual(report["curation"]["rejected"], 0)

    def test_failed_test_blocks(self):
        tests = HEALTHY + [("api/security", "API-SEC-002", None, "failed", 1)]
        report = self.run_it(qa=fake_qa(tests, exit_code=1))
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("API-SEC-002", report["failures"][0])
        self.assertEqual(self.step(report, "qa")["status"], "failed")

    def test_flaky_test_warns_only(self):
        tests = HEALTHY + [("api/ask", "API-ASK-009", None, "failed", 1),
                           ("api/ask", "API-ASK-009", None, "passed", 2)]
        report = self.run_it(qa=fake_qa(tests))
        self.assertEqual(report["exit_code"], 0)
        self.assertTrue(any("API-ASK-009" in w for w in report["warnings"]))

    def test_rag_gate_failure_blocks(self):
        report = self.run_it(rag=fake_rag("fail", ["critical: RAG-001 grounded"]))
        self.assertEqual(report["exit_code"], 1)
        self.assertEqual(report["failures"], ["rag: critical: RAG-001 grounded"])

    def test_qa_crash_is_exit_2_and_the_other_steps_still_run(self):
        def crash(*_):
            raise pipeline.StepError("npm was not found on PATH")
        rag = fake_rag()
        report = self.run_it(qa=crash, rag=rag)
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(len(rag.calls), 1)
        self.assertEqual(self.step(report, "qa")["status"], "error")
        self.assertEqual(self.step(report, "curate")["status"], "ok")

    def test_unexpected_exception_is_reported_not_raised(self):
        def boom(*_):
            raise RuntimeError("boom")
        report = self.run_it(rag=boom)
        self.assertEqual(report["exit_code"], 2)
        self.assertIn("RuntimeError: boom", self.step(report, "rag")["detail"])

    def test_missing_qa_telemetry_cannot_be_trusted(self):
        report = self.run_it(qa=fake_qa(write=False))
        self.assertEqual(report["exit_code"], 2)
        self.assertTrue(any("no QA telemetry" in e for e in report["errors"]))

    def test_exit_code_that_disagrees_with_telemetry_cannot_be_trusted(self):
        report = self.run_it(qa=fake_qa(exit_code=1))
        self.assertEqual(report["exit_code"], 2)
        self.assertTrue(any("exited 1" in e for e in report["errors"]))

    def test_rejected_record_cannot_be_trusted(self):
        report = self.run_it(qa=fake_qa(junk=True))
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(report["telemetry"]["qa"]["rejected"], 1)
        self.assertEqual(self.step(report, "validate")["status"], "error")

    def test_missing_chromium_project_cannot_be_trusted(self):
        report = self.run_it(qa=fake_qa(HEALTHY[:2]))
        self.assertEqual(report["exit_code"], 2)
        self.assertTrue(any("chromium" in e for e in report["errors"]))

    def test_curated_qa_rows_match_the_gate(self):
        tests = HEALTHY + [("api/ask", "API-ASK-009", None, "failed", 1),
                           ("api/ask", "API-ASK-009", None, "passed", 2)]
        report = self.run_it(qa=fake_qa(tests))
        self.assertEqual(pipeline._curated_final_tests(
            self.dir / "curated", report["telemetry"]["qa"]["execution_id"]), report["qa"]["total"])


class Output(PipelineCase):
    def test_report_has_no_environment_values(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD_ACME": SECRET}):
            self.run_it()
        for path in (self.dir / "gate").iterdir():
            self.assertNotIn(SECRET, path.read_text(encoding="utf-8"))

    def test_main_prints_a_verdict_and_returns_the_exit_code(self):
        out = io.StringIO()
        argv = ["--raw", str(self.dir / "raw"), "--curated", str(self.dir / "c"),
                "--report-dir", str(self.dir / "g"), "--rag-report", str(self.dir / "r")]
        with contextlib.redirect_stdout(out):
            code = pipeline.main(argv, qa_runner=fake_qa(exit_code=0), rag_runner=fake_rag())
            failing = pipeline.main(argv, qa_runner=fake_qa(HEALTHY[:2]), rag_runner=fake_rag())
        self.assertEqual((code, failing), (0, 2))
        self.assertIn("RELEASE GATE PASS (exit 0)", out.getvalue())
        self.assertIn("RELEASE GATE ERROR (exit 2)", out.getvalue())

    def test_main_has_no_skip_or_baseline_options(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            pipeline.main(["--skip-ui"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            pipeline.main(["--update-baseline"])


class Runners(unittest.TestCase):
    def test_rag_runner_never_updates_the_baseline(self):
        with mock.patch.object(pipeline.rag_run, "run", return_value={}) as run:
            pipeline.run_rag("raw", "out")
        run.assert_called_once_with(raw="raw", out="out")

    def test_playwright_command_is_safe_and_scoped(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "node_modules").mkdir()
            with mock.patch.object(pipeline.shutil, "which", return_value="/bin/npm"), \
                    mock.patch.object(pipeline.subprocess, "run") as run:
                run.return_value.returncode = 1
                code = pipeline.run_playwright(Path(folder) / "raw", "run_qa_1", 4321, 99,
                                               project_dir=folder)
        self.assertEqual(code, 1)
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["/bin/npm", "run", "test"])
        self.assertFalse(kwargs.get("shell", False))
        self.assertEqual(kwargs["timeout"], 99)
        env = kwargs["env"]
        self.assertEqual((env["QA_EXECUTION_ID"], env["QA_PORT"], env["PYTHON"]),
                         ("run_qa_1", "4321", sys.executable))
        self.assertTrue(Path(env["TELEMETRY_DIR"]).is_absolute())

    def test_playwright_preflight_and_timeout_messages(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(pipeline.shutil, "which", return_value=None):
                with self.assertRaisesRegex(pipeline.StepError, "npm was not found"):
                    pipeline.run_playwright(folder, "run_qa_1", 1, 1, project_dir=folder)
            with mock.patch.object(pipeline.shutil, "which", return_value="/bin/npm"):
                with self.assertRaisesRegex(pipeline.StepError, "node_modules is missing"):
                    pipeline.run_playwright(folder, "run_qa_1", 1, 1, project_dir=folder)
                (Path(folder) / "node_modules").mkdir()
                with mock.patch.object(pipeline.subprocess, "run",
                                       side_effect=subprocess.TimeoutExpired("npm", 5)):
                    with self.assertRaisesRegex(pipeline.StepError, "did not finish within 5"):
                        pipeline.run_playwright(folder, "run_qa_1", 1, 5, project_dir=folder)

    def test_free_port_is_usable(self):
        self.assertGreater(pipeline.free_port(), 0)


class RealRagEvaluation(PipelineCase):
    def test_real_rag_step_with_stand_in_qa(self):
        report = pipeline.run_pipeline(
            raw=self.dir / "raw", curated=self.dir / "curated", report_dir=self.dir / "gate",
            rag_report=self.dir / "rag", qa_runner=fake_qa())
        self.assertEqual((report["exit_code"], report["rag"]["gate"]), (0, "pass"))
        self.assertEqual(report["rag"]["cases_with_failures"], 6)
        self.assertEqual(report["telemetry"]["rag"]["rejected"], 0)
        summary = json.loads((self.dir / "curated" / "curation_summary.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(summary["rejected"], 0)
        self.assertTrue((self.dir / "rag" / "report.md").is_file())


if __name__ == "__main__":
    unittest.main()
