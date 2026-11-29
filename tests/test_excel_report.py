from io import BytesIO

from openpyxl import load_workbook

from multi_agent_framework.excel_report import build_chat_excel, build_dashboard_excel


def test_chat_excel_preserves_long_text_and_treats_formulas_as_text():
    question = "=HYPERLINK(\"https://example.invalid\",\"click\")"
    answer = "A" * 32001
    data = build_chat_excel(question, answer)
    workbook = load_workbook(BytesIO(data), data_only=False)
    sheet = workbook["Hallazgos"]
    assert workbook.sheetnames == ["Hallazgos"]
    question_cell = next(row[1] for row in sheet if row[0].value == "Consulta")
    assert question_cell.value == question
    assert question_cell.data_type == "s"
    answer_chunks = [
        row[1].value for row in sheet
        if row[0].value in (None, " (continuación)") and isinstance(row[1].value, str)
    ]
    assert "".join(answer_chunks) == answer
    assert all("NO VERIFICADO" not in str(value) for row in sheet.values for value in row)
    assert len(sheet._images) == 1
    workbook.close()


def test_chat_excel_exports_tabular_rows_and_requested_chart():
    chart = {
        "kind": "bar",
        "data": [{"product": "A", "rate": 10.0}],
        "x": "product",
        "y": "rate",
        "alt": "rate by product",
    }
    data = build_chat_excel(
        "Create a chart",
        "Rate is 10%.",
        chart=chart,
        rows=[{"product": "A", "rate": 10.0}],
    )
    workbook = load_workbook(BytesIO(data), data_only=False)

    assert workbook.sheetnames == ["Hallazgos", "Datos", "Gráfica"]
    assert workbook.active.title == "Hallazgos"
    assert workbook["Datos"]["A2"].value == "A"
    assert workbook["Gráfica"]._charts[0].title.tx.rich.p[0].r[0].t == "rate"
    assert len(workbook["Gráfica"]._images) == 1
    workbook.close()


def test_chat_excel_keeps_numeric_mob_gaps_and_percentage_units():
    chart = {
        "kind": "line", "x": "MOB", "y": "Morosidad", "color": "Cosecha", "unit": "%",
        "data": [
            {"MOB": 2, "Cosecha": "202401", "Morosidad": 1.97},
            {"MOB": 0, "Cosecha": "202401", "Morosidad": 0.0},
        ],
    }
    workbook = load_workbook(BytesIO(build_chat_excel("Consulta", "Hallazgo", chart=chart)))
    sheet = workbook["Gráfica"]
    assert [sheet.cell(row, 1).value for row in range(2, 5)] == [0, 1, 2]
    assert sheet["B3"].value is None
    plot = workbook["Hallazgos"]._charts[0]
    assert plot.display_blanks == "gap"
    assert plot.y_axis.numFmt.formatCode == '0.00"%"'
    assert plot.series[0].xVal.numRef.f == "'Gráfica'!$A$2:$A$4"
    workbook.close()


def test_dashboard_excel_preserves_null_zero_and_percent_units():
    rows = [
        {"vintage": 202401, "mob": 0, "metrics": {"rate": None}, "measures": {"accounts": 0}},
        {"vintage": 202401, "mob": 1, "metrics": {"rate": 0.125}, "measures": {"accounts": 10}},
    ]
    data = build_dashboard_excel("Tasa", 0.0, 0, 202401, 0, rows, [], "rate", True)
    workbook = load_workbook(BytesIO(data))
    assert workbook["Resumen"]["B3"].value == 0
    assert len(workbook["Resumen"]._images) == 1
    assert len(workbook["Gráficas"]._images) == 1
    assert workbook["Resumen"]["B4"].value == 0
    assert workbook["Resumen"]["B4"].number_format == "0.00%"
    assert workbook["Evolución"]["C2"].value is None
    assert workbook["Evolución"]["C3"].value == 0.125
    assert workbook["Evolución"]["C3"].number_format == "0.00%"
    assert len(workbook["Gráficas"]._charts) == 2
    workbook.close()


def test_excel_opens_with_readable_insights_chart_and_warnings():
    chart = {
        "kind": "bar", "x": "Segmento", "y": "Ventas", "unit": None,
        "data": [{"Segmento": "A", "Ventas": 20}, {"Segmento": "B", "Ventas": 10}],
    }
    data = build_chat_excel(
        "Compara segmentos",
        "### Hallazgos\n- El segmento A vende el doble que B.\n"
        "### Acciones sugeridas\n- Revisar el desempeño de B.",
        chart=chart, rows=chart["data"], warnings=["La cobertura es parcial."],
    )
    workbook = load_workbook(BytesIO(data))
    sheet = workbook.active
    assert sheet.title == "Hallazgos"
    values = [cell.value for row in sheet for cell in row if isinstance(cell.value, str)]
    assert "El segmento A vende el doble que B." in values
    assert "Revisar el desempeño de B." in values
    assert "La cobertura es parcial." in values
    assert sheet["B3"].alignment.wrap_text
    assert len(sheet._charts) == 1
    assert sheet._charts[0].anchor._from.col == 0
    assert sheet._charts[0].anchor._from.row > sheet.max_row - 1
    assert workbook["Datos"]["B2"].value == 20
    assert not any("###" in value or "**" in value for value in values)
    workbook.close()


def test_dashboard_excel_charts_reference_separate_cohorts_and_ranking():
    rows = [
        {"vintage": 202402, "mob": 2, "metrics": {"rate": 0.2}, "measures": {"accounts": 30}},
        {"vintage": 202401, "mob": 1, "metrics": {"rate": None}, "measures": {"accounts": 10}},
        {"vintage": 202401, "mob": 0, "metrics": {"rate": 0.125}, "measures": {"accounts": 5}},
    ]
    rankings = [
        {"vintage": 202402, "metrics": {"rate": 0.2}, "measures": {"accounts": 30}},
        {"vintage": 202401, "metrics": {"rate": 0.125}, "measures": {"accounts": 15}},
    ]
    data = build_dashboard_excel(
        "Tasa", 0.125, 5, 202401, 0, rows, rankings, "rate", True, {"product": "A"},
    )
    workbook = load_workbook(BytesIO(data))
    assert workbook.active.title == "Gráficas"
    assert workbook["Resumen"]["B9"].value == "Producto: A"
    assert workbook["Gráficas"]["B5"].value == "Producto: A"
    evolution = workbook["Evolución"]
    assert [(evolution.cell(i, 1).value, evolution.cell(i, 2).value) for i in range(2, 5)] == [
        (202401, 0), (202401, 1), (202402, 2),
    ]
    assert evolution["C3"].value is None
    charts = workbook["Gráficas"]._charts
    assert len(charts) == 3
    metric, accounts, ranking = charts
    assert metric.y_axis.numFmt.formatCode == "0.00%"
    assert metric.display_blanks == "gap"
    assert [series.tx.v for series in metric.series] == ["202401", "202402"]
    assert metric.series[0].xVal.numRef.f == "'Evolución'!$B$2:$B$3"
    assert metric.series[0].yVal.numRef.f == "'Evolución'!$C$2:$C$3"
    assert accounts.series[1].yVal.numRef.f == "'Evolución'!$D$4"
    assert ranking.series[0].val.numRef.f == "'Clasificación'!$B$2:$B$3"
    assert ranking.series[0].cat.numRef.f == "'Clasificación'!$A$2:$A$3"
    assert ranking.y_axis.numFmt.formatCode == "0.00%"
    workbook.close()


def test_dashboard_excel_keeps_monetary_chart_units_and_skips_empty_series():
    rows = [{"vintage": 202401, "mob": 0, "metrics": {"amount": None}, "measures": {"accounts": 5}}]
    data = build_dashboard_excel("Monto", None, 5, None, None, rows, [], "amount", False)
    workbook = load_workbook(BytesIO(data))
    charts = workbook["Gráficas"]._charts
    assert len(charts) == 1
    assert charts[0].y_axis.numFmt is None
    workbook.close()


if __name__ == "__main__":
    test_chat_excel_preserves_long_text_and_treats_formulas_as_text()
    test_chat_excel_exports_tabular_rows_and_requested_chart()
    test_dashboard_excel_preserves_null_zero_and_percent_units()
    test_dashboard_excel_charts_reference_separate_cohorts_and_ranking()
    test_dashboard_excel_keeps_monetary_chart_units_and_skips_empty_series()
    print("Excel report tests passed.")
