# Build the Power BI Desktop dashboard (Phase 4)

Not yet verified: the Power Query and DAX below have not been run in Power BI (it needs Windows).

## 1. Create the data (PowerShell, project folder)

    Remove-Item -Recurse -Force data\raw -ErrorAction SilentlyContinue   # optional: deletes old telemetry
    .\.venv\Scripts\python.exe -m rag_eval
    cd playwright-api-qa
    npm.cmd test
    cd ..
    .\.venv\Scripts\python.exe -m observability.curate

Exit code 0. The output's `expected_kpis` (also in `data\curated\curation_summary.json`) is your answer key.

## 2. Load with Power Query

1. New blank report. File > Options > Current file > Data load: clear **Auto date/time** and
   **Autodetect new relationships after data is loaded**.
2. Home > Transform data. For each `=====` block in `powerbi\queries.pq`: New source > Blank query >
   Advanced editor, paste the block, rename the query to the block's name.
3. Create `CuratedFolder` first and set it to your full `data\curated` path, then `fnLoad`, then the 8 tables.
4. Close & Apply. Only the 8 tables load; the parameter and function do not.

## 3. Model

Model view > Manage relationships. All are **one-to-many, single direction** (first side is "one").

| One | Many |
|---|---|
| dim_run[execution_id] | execution_id in fact_requests, fact_model_calls, fact_test_results, fact_evaluations |
| dim_date[date] | date in the same four facts |
| dim_case[case_key] | fact_evaluations[case_key] |
| dim_metric[metric_name] | fact_evaluations[metric_name] |

Do not relate fact tables to each other, or dim_date to dim_run.
Then: mark `dim_date` as date table on `date`; sort `dim_metric[metric_label]` by `sort_order`.

## 4. Measures

1. Home > Enter data, name the table `_Measures`, Load.
2. DAX query view (left bar): paste `powerbi\measures.dax`, choose **Update model with changes**, confirm.
3. Format in Model view: Success Rate, QA Pass Rate, Token Coverage, Priced Call Coverage, Recall at 3,
   Groundedness, Citation Correctness, Abstention Accuracy, Tenant Isolation as **Percentage**, 1 decimal.
   Latency as decimal, 1 place. Metric Mean Score as decimal, 3 places. Cost as decimal, 6 places.
4. Hide `_Measures[Column1]`, and `is_latest`, `sort_order` and the key columns.

## 5. Pages

Filters go in the Filters pane, "Filters on this page". Every card below is a **Card** visual.

### Page 1: Overview
Page filter: `dim_run[data_origin]` = measured.
- Cards: Ask Latency P95 ms, Ask Samples, Latest Run Start UTC.
- Cards with a **visual** filter `dim_run[run_type]` = qa and `is_latest` = 1: QA Pass Rate, Tests Executed.
- Cards with a visual filter `run_type` = rag_eval and `is_latest` = 1: RAG Cases With Failures, RAG Cases,
  Tenant Isolation, Groundedness.
- Text box: "Local synthetic test traffic. Not production performance."

### Page 2: Latency and reliability
Page filter: data_origin = measured. Slicers: `dim_run[run_type]`, `dim_run[environment]`.
- Cards: Requests, Success Rate, Ask Latency P50 ms, Ask Latency P95 ms, Ask Samples.
- Line chart: X `dim_run[run_label]`, Y P50 and P95 (sort axis by run_label ascending).
- Stacked column: X `fact_requests[status]`, Y Requests, legend `error_category`.
- Table: endpoint, Requests, Success Rate.

### Page 3: Tokens and cost
No data_origin page filter. Slicer: `dim_run[data_origin]` (single select).
- Cards: Model Calls, Token Coverage, Priced Call Coverage.
- Cards: Input Tokens, Output Tokens, Estimated Cost, Actual Cost.
- Table: model, currency, price_version, Model Calls, Input Tokens, Output Tokens, Estimated Cost,
  Est Cost per 1000 Priced Calls.
- Text box: "Blank means not reported. The local extractive model has no tokens or price."

### Page 4: QA
Page filters: run_type = qa, data_origin = measured. Slicer: `dim_run[is_latest]` (select 1).
- Cards: QA Pass Rate, Tests Executed, Tests Passed, Flaky Tests.
- Matrix: rows `test_layer`, `test_suite`; values Tests Executed, Tests Passed, QA Pass Rate.
- Table: test_case_id, test_suite, outcome, duration_ms, with visual filter `is_final_attempt` = 1.
- Line chart (clear the is_latest slicer's interaction on it: Format > Edit interactions):
  X run_label, Y QA Pass Rate.

### Page 5: RAG quality
Page filters: run_type = rag_eval, data_origin = measured. Slicer: `dim_run[is_latest]` (select 1).
- Cards: RAG Cases, RAG Cases With Failures, Tenant Isolation, Groundedness, Citation Correctness,
  Abstention Accuracy, Recall at 3.
- Table: metric_group, metric_label, Metric Mean Score, Metric Scored Count.
- Matrix: rows `dim_case[case_id]`, columns metric_label, values Metric Mean Score;
  visual filter `dim_metric[is_gate_metric]` = 1. Conditional format: below 1 is red (also shows the number).
- Slicers: `dim_case[split]`, `dim_case[risk_tier]`, `dim_case[tenant]`.

## 6. Check before trusting it

With slicers cleared (and is_latest = 1 where told), compare with `expected_kpis`:

| Card | Key in curation_summary.json |
|---|---|
| Page 2 P50, P95, Ask Samples | latency_successful_ask_all_measured_runs |
| Page 4 Tests Executed, Passed, Pass Rate | qa_latest_run |
| Page 5 cases, failures, each metric mean | rag_latest_run |
| Page 3 Model Calls, coverage (data_origin = measured) | cost_all_measured_runs |

After a new run: rerun `observability.curate`, then **Refresh**.

## Previewing cost visuals (synthetic)

    .\.venv\Scripts\python.exe -m observability.curate --include-samples

Refresh, and on page 3 select data_origin = synthetic. These token counts and the `SYNTHETIC-v0` prices are
made up: never present them as results. Rerun without the flag and refresh to remove them.

## Limits
- Latency is in-process retrieval on localhost. No TTFT (nothing streams).
- "Latest" is per run type, environment and application. A partial test run also counts as latest:
  check Tests Executed.
- No thresholds or targets are shown, because none have been agreed.
- A `.pbix` holds a copy of the data. Do not share one built from a real system without review.
