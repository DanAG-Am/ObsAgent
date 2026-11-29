from multi_agent_framework.file_context import UploadedFileContext
from multi_agent_framework.tabular_export import rows_for_export


def test_export_uses_available_tabular_data():
    uploaded = UploadedFileContext(
        "data.csv",
        "digest",
        '{"columnas":["name"],"filas":[{"name":"A"}]}',
        ["name"],
        [{"name": "A"}],
        False,
    )
    assert rows_for_export([], [uploaded], None) == [{"name": "A"}]
    assert rows_for_export([], [], None) == []


def test_export_flattens_structured_rows():
    calls = [{
        "tool": "segment_ranking", "result": [
            {"product": "A", "metrics": {"rate": 0.1}},
        ],
    }]
    assert rows_for_export(calls, [], None) == [
        {"product": "A", "metrics.rate": 0.1},
    ]


def test_export_single_kpi_result_as_a_data_row():
    rows = rows_for_export(
        [{"tool": "portfolio_kpis", "arguments": {"filters": {"vintage": 202401}},
          "result": {"metrics": {"rate": 0.1}, "row_count": 1}}],
        [], None,
    )
    assert rows == [{"filters.vintage": 202401, "metrics.rate": 0.1, "row_count": 1}]


def test_export_combined_cohort_points_without_losing_later_calls():
    calls = [
        {"tool": "portfolio_kpis", "result": {"metrics": {"rate": 0.1}}},
        {"tool": "portfolio_kpis", "result": {"metrics": {"rate": 0.2}}},
    ]
    chart = {
        "kind": "line", "x": "MOB", "y": "Tasa", "unit": "%",
        "data": [{"MOB": 0, "Tasa": 10.0}, {"MOB": 1, "Tasa": 20.0}],
    }
    assert rows_for_export(calls, [], chart) == [
        {"MOB": 0, "Tasa (%)": 10.0}, {"MOB": 1, "Tasa (%)": 20.0},
    ]
    chart = {
        "kind": "bar", "x": "Cosecha", "y": "Tasa", "unit": "%",
        "data": [{"Cosecha": "202401", "Tasa": 9.58}, {"Cosecha": "202402", "Tasa": 9.41}],
    }
    assert rows_for_export(calls, [], chart) == [
        {"Cosecha": "202401", "Tasa (%)": 9.58}, {"Cosecha": "202402", "Tasa (%)": 9.41},
    ]


if __name__ == "__main__":
    test_export_uses_available_tabular_data()
    test_export_flattens_structured_rows()
    test_export_single_kpi_result_as_a_data_row()
    test_export_combined_cohort_points_without_losing_later_calls()
    print("Tabular export tests passed.")
