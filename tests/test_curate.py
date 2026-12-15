import csv
import re
import tempfile
import unittest
from pathlib import Path

from observability import curate
from observability.contract import ROOT


class CurateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        records, cls.rejected = curate.load([curate.SAMPLES])
        cls.tables = curate.build(records)

    def test_one_row_per_source_record(self):
        self.assertEqual(self.rejected, [])
        for table, count in (("fact_requests", 20), ("fact_model_calls", 20),
                             ("fact_test_results", 20), ("fact_evaluations", 18), ("dim_run", 2)):
            self.assertEqual(len(self.tables[table]), count, table)

    def test_relationship_keys_are_unique_and_resolve(self):
        for dim, key, column in (("dim_run", "execution_id", "execution_id"),
                                 ("dim_date", "date", "date"),
                                 ("dim_metric", "metric_name", "metric_name")):
            keys = [r[key] for r in self.tables[dim]]
            self.assertEqual(len(keys), len(set(keys)), dim)
            for name, rows in self.tables.items():
                if name.startswith("fact_") and rows and column in rows[0]:
                    self.assertLessEqual({r[column] for r in rows}, set(keys), name)

    def test_latest_run_is_the_newest(self):
        latest = [r["execution_id"] for r in self.tables["dim_run"] if r["is_latest"]]
        self.assertEqual(latest, ["run_sample_b"])

    def test_retry_that_passes_is_flaky_and_counted_once(self):
        records, _ = curate.load([curate.SAMPLES])
        first = next(r for r in records["test_result"] if r["test_status"] == "failed")
        records["test_result"].append(dict(first, result_id="res_retry", attempt=2,
                                           test_status="passed", error_category=None))
        rows = [r for r in curate.build(records)["fact_test_results"]
                if (r["execution_id"], r["test_case_id"])
                == (first["execution_id"], first["test_case_id"])]
        self.assertEqual([(r["is_final_attempt"], r["outcome"]) for r in rows],
                         [(0, "failed"), (1, "flaky")])

    def test_percentile_matches_inclusive_definition(self):
        self.assertEqual(curate.percentile([10, 20, 30, 40], 0.5), 25)
        self.assertEqual(curate.percentile([10, 20, 30, 40], 0.95), 38.5)
        self.assertIsNone(curate.percentile([], 0.5))

    def test_files_keep_the_column_contract_and_blank_unknowns(self):
        with tempfile.TemporaryDirectory() as folder:
            curate.write(self.tables, Path(folder))
            for table, spec in curate.COLUMNS.items():
                with (Path(folder) / f"{table}.csv").open(encoding="utf-8", newline="") as handle:
                    rows = list(csv.DictReader(handle))
                self.assertEqual(list(rows[0]), [n for n, _ in spec], table)
                if table == "fact_model_calls":
                    self.assertIn("", [r["estimated_cost"] for r in rows])
                    self.assertEqual({r["actual_cost"] for r in rows}, {""})

    def test_power_query_lists_every_column(self):
        text = (ROOT / "powerbi" / "queries.pq").read_text(encoding="utf-8")
        for table, spec in curate.COLUMNS.items():
            block = re.search(rf'fnLoad\("{table}\.csv", \{{(.*?)\n\}}\)', text, re.S).group(1)
            self.assertEqual(re.findall(r'\{"(\w+)"', block), [n for n, _ in spec], table)

    def test_no_data_exits_2(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(curate.main(["--raw", folder, "--out", folder]), 2)


if __name__ == "__main__":
    unittest.main()
