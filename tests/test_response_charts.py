from multi_agent_framework.file_context import UploadedFileContext
from multi_agent_framework.response_charts import (
    build_response_chart,
    build_uploaded_file_chart,
    vintage_bar_chart,
)


METRIC_LABELS = {
    "delinquency_rate_amount": "Tasa de morosidad (monto)",
    "delinquency_rate_accounts": "Tasa de morosidad (cuentas)",
    "gross_chargeoff_rate": "Tasa de castigo bruto",
    "net_chargeoff_rate": "Tasa de castigo neto",
    "recovery_rate": "Tasa de recuperación",
    "utilization_rate": "Tasa de utilización",
    "operating_margin": "Margen operativo",
    "operating_margin_rate": "Tasa de margen operativo",
    "efficiency_ratio": "Índice de eficiencia",
    "acquisition_cost_per_account": "Costo de adquisición por cuenta",
}
NON_PERCENTAGE_METRICS = {"operating_margin", "acquisition_cost_per_account"}


def test_cohort_curve_selects_requested_metric_and_scales_percentages():
    chart = build_response_chart(
        [
            {
                "tool": "cohort_curve",
                "result": [
                    {
                        "vintage": 2024,
                        "mob": 3,
                        "metrics": {
                            "delinquency_rate_accounts": 0.125,
                            "delinquency_rate_amount": 0.2,
                        },
                    }
                ],
            }
        ],
        "Compara la morosidad por cuenta",
        METRIC_LABELS,
        NON_PERCENTAGE_METRICS,
    )

    assert chart is not None
    assert chart["kind"] == "line"
    assert chart["data"] == [
        {
            "MOB": 3,
            "Cosecha": "2024",
            "Tasa de morosidad (cuentas)": 12.5,
        }
    ]


def test_segment_ranking_uses_group_label_and_skips_missing_metrics():
    chart = build_response_chart(
        [
            {
                "tool": "segment_ranking",
                "result": [
                    {
                        "strategy": "A",
                        "metrics": {"operating_margin": 1250.5},
                    },
                    {
                        "strategy": "B",
                        "metrics": {"operating_margin": None},
                    },
                ],
            }
        ],
        "Margen operativo por estrategia",
        METRIC_LABELS,
        NON_PERCENTAGE_METRICS,
    )

    assert chart is not None
    assert chart["kind"] == "bar"
    assert chart["data"] == [{"Estrategia": "A", "Margen operativo": 1250.5}]


def test_portfolio_kpis_without_a_dimension_do_not_create_a_chart():
    chart = build_response_chart(
        [
            {
                "tool": "portfolio_kpis",
                "result": {"metrics": {"delinquency_rate_amount": 0.1}},
            }
        ],
        "Tasa de morosidad",
        METRIC_LABELS,
        NON_PERCENTAGE_METRICS,
    )

    assert chart is None


def test_vintage_comparison_builds_a_two_bar_chart():
    chart = build_response_chart(
        [
            {
                "tool": "vintage_comparison",
                "result": {
                    "baseline_vintage": 2023,
                    "comparison_vintage": 2024,
                    "metric_delta": {"delinquency_rate_amount": 0.02},
                    "baseline": {"metrics": {"delinquency_rate_amount": 0.1}},
                    "comparison": {"metrics": {"delinquency_rate_amount": 0.12}},
                },
            }
        ],
        "Compara tasa de morosidad",
        METRIC_LABELS,
        NON_PERCENTAGE_METRICS,
    )

    assert chart is not None
    assert chart["data"] == [
        {"Cosecha": "2023", "Tasa de morosidad (monto)": 10.0},
        {"Cosecha": "2024", "Tasa de morosidad (monto)": 12.0},
    ]


def test_uploaded_file_chart_uses_only_numeric_rows_and_the_requested_columns():
    uploaded = UploadedFileContext(
        "data.csv",
        "digest",
        "",
        ["month", "revenue", "segment"],
        [
            {"month": "Jan", "revenue": "10", "segment": "A"},
            {"month": "Feb", "revenue": "invalid", "segment": "A"},
            {"month": "Mar", "revenue": "20", "segment": "B"},
        ],
        False,
    )

    chart = build_uploaded_file_chart(
        [uploaded],
        {"kind": "line", "x": "month", "y": "revenue", "series": "segment"},
    )

    assert chart is not None
    assert chart["kind"] == "line"
    assert chart["data"] == [
        {"month": "Jan", "revenue": 10.0, "segment": "A"},
        {"month": "Mar", "revenue": 20.0, "segment": "B"},
    ]


def test_cohort_chart_combines_compatible_calls_and_deduplicates_points():
    calls = [
        {
            "tool": "cohort_curve",
            "arguments": {"filters": {"vintage": 202401, "mob": mob, "product": "Affinity"}},
            "result": [{"vintage": 202401, "mob": mob, "metrics": {"delinquency_rate_amount": value}}],
        }
        for mob, value in [(0, 0), (1, 0.0062), (2, 0.0197), (1, 0.0062)]
    ]
    chart = build_response_chart(calls, "morosidad por monto", METRIC_LABELS, NON_PERCENTAGE_METRICS)
    assert chart is not None
    assert [(row["MOB"], row["Tasa de morosidad (monto)"]) for row in chart["data"]] == [
        (0, 0), (1, 0.62), (2, 1.97),
    ]


def test_cohort_chart_never_combines_different_filters_or_conflicting_points():
    calls = [
        {"tool": "cohort_curve", "arguments": {"filters": {"vintage": 202401, "mob": 0, "product": "Affinity"}},
         "result": [{"vintage": 202401, "mob": 0, "metrics": {"delinquency_rate_amount": 0.1}}]},
        {"tool": "cohort_curve", "arguments": {"filters": {"vintage": 202401, "mob": 1, "product": "Oro"}},
         "result": [{"vintage": 202401, "mob": 1, "metrics": {"delinquency_rate_amount": 0.2}}]},
        {"tool": "cohort_curve", "arguments": {"filters": {"vintage": 202401, "mob": 0, "product": "Affinity"}},
         "result": [{"vintage": 202401, "mob": 0, "metrics": {"delinquency_rate_amount": 0.3}}]},
    ]
    chart = build_response_chart(calls, "morosidad", METRIC_LABELS, NON_PERCENTAGE_METRICS)
    assert chart is not None
    assert chart["data"] == [{"MOB": 0, "Cosecha": "202401", "Tasa de morosidad (monto)": 10.0}]
    assert chart["warning"]


def test_separate_kpi_results_form_a_cohort_curve():
    calls = [
        {
            "tool": "portfolio_kpis",
            "arguments": {"filters": {"vintage": 202401, "mob": mob}},
            "result": {"metrics": {"delinquency_rate_amount": rate}, "row_count": 1},
        }
        for mob, rate in ((0, 0), (1, 0.0062), (2, 0.0197))
    ]
    chart = build_response_chart(calls, "morosidad por monto", METRIC_LABELS, NON_PERCENTAGE_METRICS)
    assert chart is not None
    assert [(row["MOB"], row["Tasa de morosidad (monto)"]) for row in chart["data"]] == [
        (0, 0), (1, 0.62), (2, 1.97),
    ]


def test_requested_bar_chart_compares_vintages_at_the_same_mob():
    calls = [
        {
            "tool": "portfolio_kpis",
            "arguments": {"filters": {"vintage": vintage, "mob": 6}},
            "result": {"metrics": {"delinquency_rate_amount": rate}, "row_count": 1},
        }
        for vintage, rate in ((202401, 0.0958), (202402, 0.0941))
    ]
    chart = build_response_chart(
        calls,
        "Gráfica de barras de morosidad por monto de cosechas 202401 y 202402 en MOB 6",
        METRIC_LABELS, NON_PERCENTAGE_METRICS,
    )
    assert chart is not None
    assert chart["kind"] == "bar"
    assert chart["x"] == "Cosecha"
    assert chart["data"] == [
        {"Cosecha": "202401", "Tasa de morosidad (monto)": 9.58},
        {"Cosecha": "202402", "Tasa de morosidad (monto)": 9.41},
    ]
    assert "MOB 6" in chart["alt"]


def test_vintage_bar_conversion_preserves_warnings_and_rejects_mixed_mobs():
    chart = {
        "kind": "line", "x": "MOB", "y": "Tasa", "color": "Cosecha",
        "alt": "Tasa por MOB", "warning": "Filtros incompatibles.",
        "data": [
            {"MOB": 6, "Cosecha": "202401", "Tasa": 9.58},
            {"MOB": 6, "Cosecha": "202402", "Tasa": 9.41},
        ],
    }
    converted = vintage_bar_chart(chart)
    assert converted is not None
    assert converted["warning"] == "Filtros incompatibles."
    assert converted["data"] == [
        {"Cosecha": "202401", "Tasa": 9.58},
        {"Cosecha": "202402", "Tasa": 9.41},
    ]
    assert chart["kind"] == "line"
    chart["data"][1]["MOB"] = 7
    assert vintage_bar_chart(chart) is None


def test_chart_does_not_substitute_an_unrequested_metric():
    calls = [{
        "tool": "cohort_curve",
        "result": [{"vintage": 202401, "mob": 1, "metrics": {"net_chargeoff_rate": 0.1}}],
    }]
    assert build_response_chart(calls, "morosidad por monto", METRIC_LABELS, NON_PERCENTAGE_METRICS) is None


def test_chart_prefers_specific_operating_margin_rate_over_amount():
    calls = [{
        "tool": "cohort_curve",
        "result": [{"vintage": 202401, "mob": 1, "metrics": {
            "operating_margin": 1000, "operating_margin_rate": 0.1,
        }}],
    }]
    chart = build_response_chart(
        calls, "Tasa de margen operativo", METRIC_LABELS, NON_PERCENTAGE_METRICS,
    )
    assert chart is not None
    assert chart["y"] == "Tasa de margen operativo"
    assert chart["data"][0]["Tasa de margen operativo"] == 10


if __name__ == "__main__":
    test_cohort_curve_selects_requested_metric_and_scales_percentages()
    test_segment_ranking_uses_group_label_and_skips_missing_metrics()
    test_portfolio_kpis_without_a_dimension_do_not_create_a_chart()
    test_vintage_comparison_builds_a_two_bar_chart()
    test_uploaded_file_chart_uses_only_numeric_rows_and_the_requested_columns()
    print("All response chart tests passed.")
