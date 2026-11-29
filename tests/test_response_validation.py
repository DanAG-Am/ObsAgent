from multi_agent_framework.response_validation import validate_portfolio_response


def _call(mob, rate):
    return {
        "tool": "cohort_curve",
        "arguments": {"filters": {"vintage": 202401, "mob": mob}},
        "result": [{"vintage": 202401, "mob": mob, "metrics": {"delinquency_rate_amount": rate}}],
    }


def test_warns_about_unsupported_percentages_and_missing_requested_periods():
    warnings = validate_portfolio_response(
        "Para la cosecha 202401 muestra MOB 0, 1 y 2",
        "MOB 0: 0.0%, MOB 1: 9.99%.",
        [_call(0, 0), _call(1, 0.0062)],
    )
    assert any("9.99%" in warning for warning in warnings)
    assert any("MOB 2" in warning for warning in warnings)


def test_accepts_rounded_evidence_and_detects_answer_filter_mismatch():
    calls = [_call(0, 0), _call(1, 0.00616), _call(2, 0.01974)]
    warnings = validate_portfolio_response(
        "Cosecha 202401, MOB 0, 1 y 2",
        "Cosecha 202402: MOB 0: 0%, MOB 1: 0.62%, MOB 2: 1.97%.",
        calls,
    )
    assert any("202402" in warning for warning in warnings)
    assert not any("%" in warning for warning in warnings)


def test_warns_when_percentages_are_swapped_between_months():
    warnings = validate_portfolio_response(
        "Morosidad por monto de cosecha 202401 en MOB 1 y 2",
        "MOB 1: 1.97%. MOB 2: 0.62%.",
        [_call(1, 0.0062), _call(2, 0.0197)],
    )
    assert any("MOB 1" in warning for warning in warnings)
    assert any("MOB 2" in warning for warning in warnings)


def test_warns_when_chart_does_not_cover_requested_months():
    calls = [_call(0, 0), _call(1, 0.0062), _call(2, 0.0197)]
    chart = {"kind": "line", "x": "MOB", "data": [{"MOB": 0}]}
    warnings = validate_portfolio_response("MOB 0, 1 y 2", "0%", calls, chart)
    assert any("gráfica" in warning and "1, 2" in warning for warning in warnings)


def test_warns_when_requested_metric_is_not_in_tool_evidence():
    calls = [{
        "tool": "portfolio_kpis",
        "arguments": {"filters": {"vintage": 202401, "mob": 6}},
        "result": {"metrics": {"net_chargeoff_rate": 0.1}},
    }]
    warnings = validate_portfolio_response(
        "Morosidad por monto de cosecha 202401 en MOB 6", "La tasa es 10%.", calls,
    )
    assert any("indicador solicitado" in warning for warning in warnings)


def test_warns_when_requested_product_does_not_match_tool_filter():
    calls = [{
        "tool": "portfolio_kpis",
        "arguments": {"filters": {"vintage": 202401, "mob": 6, "product": "Oro"}},
        "result": {"metrics": {"delinquency_rate_amount": 0.1}},
    }]
    warnings = validate_portfolio_response(
        "Morosidad por monto del producto Affinity para la cosecha 202401 y MOB 6.",
        "La tasa es 10%.", calls,
    )
    assert any("Affinity" in warning for warning in warnings)
