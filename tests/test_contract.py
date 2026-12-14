import csv
import json
import tempfile
import unittest
from pathlib import Path

from observability import make_dictionary, make_samples
from observability.contract import check_record, columns
from observability.validate import export, main, validate
from observability.writer import TelemetryWriter

VALID = make_samples.SAMPLES / "valid"
INVALID = make_samples.SAMPLES / "invalid"


def first(kind):
    rows = make_samples.sample_run("run_test", "0.1.0", 1)
    return next(dict(r) for r in rows if r["event_type"] == kind)


class RecordRules(unittest.TestCase):
    def test_each_bad_value_is_rejected(self):
        cases = [
            ("request", {"latency_ms": -1}),
            ("request", {"latency_ms": "100"}),
            ("request", {"ttft_ms": 999999}),
            ("request", {"schema_version": "2.0.0"}),
            ("request", {"event_timestamp_utc": "2026-01-01 10:00:00"}),
            ("request", {"event_timestamp_utc": "2026-13-01T10:00:00Z"}),
            ("request", {"trace_id": "abc"}),
            ("request", {"status": "ok"}),
            ("request", {"error_category": "timeout"}),
            ("request", {"prompt_text": "free text is not allowed"}),
            ("run", {"ended_at_utc": "2025-01-01T00:00:00Z"}),
            ("model_call", {"input_tokens": -5}),
            ("model_call", {"currency": None}),
            ("model_call", {"price_version": None}),
            ("test_result", {"attempt": 0}),
            ("test_result", {"test_status": "failed"}),
            ("evaluation", {"score": 2}),
            ("evaluation", {"score": None}),
            ("evaluation", {"k": None}),
            ("retrieval_hit", {"rank": 0}),
        ]
        for kind, change in cases:
            with self.subTest(kind=kind, change=change):
                self.assertEqual(check_record(first(kind)), [])
                self.assertTrue(check_record({**first(kind), **change}))

    def test_missing_field_and_unknown_type_are_rejected(self):
        record = first("request")
        del record["ttft_ms"]
        self.assertTrue(check_record(record))
        self.assertTrue(check_record({"event_type": "other"}))
        self.assertTrue(check_record([1]))

    def test_reasons_do_not_echo_values(self):
        errors = check_record({**first("request"), "endpoint": "secret?token=abc"})
        self.assertNotIn("abc", " ".join(errors))


class Pipeline(unittest.TestCase):
    def test_valid_samples_are_all_accepted(self):
        accepted, rejected = validate(VALID)
        self.assertEqual(rejected, [])
        self.assertEqual({k: len(v) for k, v in accepted.items()},
                         {"run": 2, "request": 20, "model_call": 20, "test_result": 20,
                          "evaluation": 18, "retrieval_hit": 18})

    def test_invalid_sample_rejects_exactly_five(self):
        accepted, rejected = validate(INVALID)
        self.assertEqual(sorted(r["line"] for r in rejected), [3, 4, 5, 6, 7])
        self.assertEqual(len(accepted["request"]), 1)

    def test_orphans_and_wrong_run_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = make_samples.sample_run("run_test", "0.1.0", 1)
            children = [r for r in rows if r["event_type"] in ("run", "model_call")]
            make_samples.write_jsonl(Path(folder) / "a.jsonl", children)
            accepted, rejected = validate(folder)
            self.assertEqual(accepted["model_call"], [])
            self.assertEqual(len(rejected), 10)

    def test_broken_lines_and_nan_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "a.jsonl").write_text('{oops\n{"x": NaN}\n', encoding="utf-8")
            self.assertEqual(len(validate(folder)[1]), 2)

    def test_csv_export(self):
        with tempfile.TemporaryDirectory() as folder:
            export(*validate(VALID), folder)
            with open(Path(folder, "requests.csv"), encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(list(rows[0]), columns("request"))
            self.assertEqual(len(rows), 20)
            self.assertEqual(rows[0]["ttft_ms"], "")

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(main([str(VALID), folder]), 0)
            self.assertEqual(main([str(INVALID), folder]), 1)
            self.assertEqual(main([str(Path(folder, "none")), folder]), 2)

    def test_writer(self):
        with tempfile.TemporaryDirectory() as folder:
            writer = TelemetryWriter(folder, "run_writer", "rag_eval")
            writer.write("run", module_name="rag_evaluation", application_id="demo_support",
                         environment="local", application_version="0.1.0",
                         started_at_utc="2026-01-01T00:00:00Z")
            with self.assertRaises(ValueError), self.assertLogs("telemetry", "ERROR"):
                writer.write("request", latency_ms=-1)
            accepted, rejected = validate(folder)
            self.assertEqual((len(accepted["run"]), rejected), (1, []))


class CommittedFiles(unittest.TestCase):
    def test_samples_match_generator(self):
        good, bad = make_samples.build()
        expected = {("valid", k): v for k, v in good.items()}
        expected[("invalid", "run_bad")] = bad
        for (group, run), rows in expected.items():
            path = make_samples.SAMPLES / group / run / "sample_generator.jsonl"
            stored = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(stored, rows)

    def test_dictionary_is_current(self):
        self.assertEqual(make_dictionary.TARGET.read_text(encoding="utf-8"),
                         make_dictionary.render())


if __name__ == "__main__":
    unittest.main()
