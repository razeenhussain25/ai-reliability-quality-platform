// Power Query for the curated CSV files. One blank query per block; name each as its header says.
// No credentials, no network access.

// ===== CuratedFolder  (parameter: change to your folder, no trailing backslash) =====
"C:\path\to\ai-reliability-quality-platform\data\curated" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]

// ===== fnLoad  (function) =====
(file as text, types as list) as table =>
let
    Source = Csv.Document(File.Contents(CuratedFolder & "\" & file),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Nulls = Table.ReplaceValue(Headers, "", null, Replacer.ReplaceValue, Table.ColumnNames(Headers)),
    // A missing or renamed column, or a bad value, fails the refresh instead of passing silently.
    Typed = Table.TransformColumnTypes(Nulls, types, "en-US")
in
    Typed

// ===== dim_run =====
fnLoad("dim_run.csv", {
    {"execution_id", type text},
    {"run_label", type text},
    {"run_type", type text},
    {"module_name", type text},
    {"environment", type text},
    {"application_id", type text},
    {"application_version", type text},
    {"git_commit", type text},
    {"data_origin", type text},
    {"started_at_utc", type datetime},
    {"is_latest", Int64.Type}
})

// ===== dim_date =====
fnLoad("dim_date.csv", {
    {"date", type date},
    {"year", Int64.Type},
    {"month_number", Int64.Type},
    {"month", type text},
    {"day", Int64.Type}
})

// ===== dim_case =====
fnLoad("dim_case.csv", {
    {"case_key", type text},
    {"case_id", type text},
    {"dataset_version", type text},
    {"split", type text},
    {"intent", type text},
    {"risk_tier", type text},
    {"tenant", type text},
    {"expected_behavior", type text}
})

// ===== dim_metric =====
fnLoad("dim_metric.csv", {
    {"metric_name", type text},
    {"metric_label", type text},
    {"metric_group", type text},
    {"is_gate_metric", Int64.Type},
    {"sort_order", Int64.Type}
})

// ===== fact_requests =====
fnLoad("fact_requests.csv", {
    {"request_id", type text},
    {"execution_id", type text},
    {"date", type date},
    {"event_at_utc", type datetime},
    {"endpoint", type text},
    {"status", type text},
    {"is_success", Int64.Type},
    {"error_category", type text},
    {"latency_ms", type number},
    {"test_case_id", type text},
    {"data_origin", type text}
})

// ===== fact_model_calls =====
fnLoad("fact_model_calls.csv", {
    {"call_id", type text},
    {"request_id", type text},
    {"execution_id", type text},
    {"date", type date},
    {"provider", type text},
    {"model", type text},
    {"status", type text},
    {"retry_index", Int64.Type},
    {"latency_ms", type number},
    {"input_tokens", Int64.Type},
    {"output_tokens", Int64.Type},
    {"estimated_cost", type number},
    {"actual_cost", type number},
    {"currency", type text},
    {"price_version", type text},
    {"data_origin", type text}
})

// ===== fact_test_results =====
fnLoad("fact_test_results.csv", {
    {"result_id", type text},
    {"execution_id", type text},
    {"date", type date},
    {"test_suite", type text},
    {"test_layer", type text},
    {"test_case_id", type text},
    {"browser", type text},
    {"attempt", Int64.Type},
    {"test_status", type text},
    {"is_final_attempt", Int64.Type},
    {"outcome", type text},
    {"duration_ms", type number},
    {"error_category", type text}
})

// ===== fact_evaluations =====
fnLoad("fact_evaluations.csv", {
    {"evaluation_id", type text},
    {"execution_id", type text},
    {"date", type date},
    {"request_id", type text},
    {"test_suite", type text},
    {"test_case_id", type text},
    {"case_key", type text},
    {"metric_name", type text},
    {"score_status", type text},
    {"score", type number},
    {"k", Int64.Type},
    {"evaluator_type", type text},
    {"evaluator_version", type text},
    {"dataset_version", type text},
    {"is_failure", Int64.Type}
})
