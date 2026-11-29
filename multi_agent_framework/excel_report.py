"""Build local Excel workbooks from chat or dashboard results."""

from __future__ import annotations

import json
import math
import re
from copy import deepcopy
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
from openpyxl.chart.axis import NumericAxis, TextAxis
from openpyxl.chart.data_source import NumFmt
from openpyxl.drawing.image import Image as SpreadsheetImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from .brand_assets import banamex_logo_png


MAX_CELL_CHARS = 32_000
TEXT_CHUNK_CHARS = 700


def _add_logo(sheet: Worksheet, anchor: str = "D1") -> None:
    image = SpreadsheetImage(BytesIO(banamex_logo_png()))
    aspect_ratio = image.height / image.width
    image.width = 220
    image.height = image.width * aspect_ratio
    sheet.add_image(image, anchor)
    sheet.row_dimensions[1].height = max(sheet.row_dimensions[1].height or 15, 34)


def _append(sheet: Worksheet, values: list[Any]) -> None:
    values = [
        json.dumps(value, ensure_ascii=False, default=str)
        if isinstance(value, (dict, list)) else value
        for value in values
    ]
    for value in values:
        if isinstance(value, str) and (
            ILLEGAL_CHARACTERS_RE.search(value) or len(value) > MAX_CELL_CHARS
        ):
            raise ValueError("El contenido contiene caracteres o texto no compatibles con Excel.")
    sheet.append(values)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def _add_text(sheet: Worksheet, label: str, text: str) -> None:
    for index in range(0, len(text), TEXT_CHUNK_CHARS):
        _append(sheet, [
            label if index == 0 else f"{label} (continuación)",
            text[index:index + TEXT_CHUNK_CHARS],
        ])
    if not text:
        _append(sheet, [label, ""])


def _finish(workbook: Workbook) -> bytes:
    for sheet in workbook.worksheets:
        sheet.freeze_panes = "B2"
        sheet.column_dimensions["A"].width = 28
        sheet.column_dimensions["B"].width = 72
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0B2030")
    buffer = BytesIO()
    workbook.save(buffer)
    data = buffer.getvalue()
    checked = load_workbook(BytesIO(data), read_only=True)
    try:
        if checked.sheetnames != workbook.sheetnames:
            raise ValueError("No se pudieron validar las hojas del archivo Excel.")
    finally:
        checked.close()
    return data


def _add_chat_chart(workbook: Workbook, chart_data: dict[str, Any]) -> None:
    rows = chart_data.get("data")
    x_key = chart_data.get("x")
    y_key = chart_data.get("y")
    color_key = chart_data.get("color")
    if (
        chart_data.get("kind") not in {"line", "bar"}
        or not isinstance(rows, list) or not rows
        or not isinstance(x_key, str) or not isinstance(y_key, str)
        or (color_key is not None and not isinstance(color_key, str))
        or any(not isinstance(row, dict) for row in rows)
    ):
        raise ValueError("La gráfica no contiene datos compatibles con Excel.")

    categories: list[str] = []
    values: dict[str, dict[str, float]] = {}
    numeric_mob = chart_data.get("kind") == "line" and x_key == "MOB"
    for row in rows:
        category_value = row.get(x_key)
        series_name = row.get(color_key) if color_key else y_key
        value = row.get(y_key)
        if (
            category_value is None or series_name is None
            or isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("La gráfica contiene categorías o valores no compatibles.")
        if numeric_mob and (
            isinstance(category_value, bool) or not isinstance(category_value, int)
        ):
            raise ValueError("La gráfica de MOB requiere meses enteros.")
        category, name = str(category_value), str(series_name)
        if category not in categories:
            categories.append(category)
        series_values = values.setdefault(name, {})
        if category in series_values:
            raise ValueError("La gráfica contiene valores repetidos para la misma categoría y serie.")
        series_values[category] = float(value)

    if numeric_mob:
        min_mob, max_mob = min(map(int, categories)), max(map(int, categories))
        if max_mob - min_mob > 5000:
            raise ValueError("El rango de meses de la gráfica es demasiado amplio para Excel.")
        categories = [str(mob) for mob in range(min_mob, max_mob + 1)]
    sheet = workbook.create_sheet("Gráfica")
    _append(sheet, [x_key, *values])
    for category in categories:
        _append(sheet, [
            int(category) if numeric_mob else category,
            *(points.get(category) for points in values.values()),
        ])
    if numeric_mob:
        chart = ScatterChart(scatterStyle="lineMarker")
        for index, name in enumerate(values, start=2):
            x_values = Reference(sheet, min_col=1, min_row=2, max_row=len(categories) + 1)
            y_values = Reference(sheet, min_col=index, min_row=2, max_row=len(categories) + 1)
            series = Series(y_values, x_values, title=name)
            series.marker.symbol = "circle"
            chart.series.append(series)
    else:
        chart = LineChart() if chart_data["kind"] == "line" else BarChart()
        chart.add_data(
            Reference(sheet, min_col=2, max_col=len(values) + 1,
                      min_row=1, max_row=len(categories) + 1),
            titles_from_data=True,
        )
        chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=len(categories) + 1))
    chart.legend = None if len(values) == 1 else chart.legend
    chart.display_blanks = "gap"

    chart.title = y_key
    if numeric_mob:
        x_axis = NumericAxis(axId=10, crossAx=20, axPos="b", title=x_key)
        y_axis = NumericAxis(axId=20, crossAx=10, title=y_key)
    else:
        x_axis = TextAxis(axId=10, crossAx=100, axPos="b", title=x_key)
        y_axis = NumericAxis(axId=100, crossAx=10, title=y_key)
    chart.width, chart.height = 20, 10
    if chart_data.get("unit") == "%":
        y_axis.numFmt = NumFmt(formatCode='0.00"%"')
        y_axis.title = f"{y_key} (%)"
    chart.x_axis = x_axis
    chart.y_axis = y_axis
    _add_logo(sheet)
    sheet.add_chart(chart, "D4")
    summary = workbook["Hallazgos"]
    summary.add_chart(deepcopy(chart), f"A{summary.max_row + 3}")
    sheet.auto_filter.ref = sheet.dimensions


def build_chat_excel(
    question: str,
    answer: str,
    chart: dict[str, Any] | None = None,
    rows: list[dict[str, Any]] | None = None,
    warnings: list[str] | None = None,
) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Hallazgos"
    _add_logo(sheet)
    _append(sheet, ["Sección", "Contenido"])
    _append(sheet, ["Hallazgos", ""])
    for line in answer.splitlines():
        line = line.strip()
        if not line:
            continue
        heading = re.fullmatch(r"(?:#{1,6}\s+(.+?)|\*\*(.+?)\*\*:?)", line)
        if heading:
            title = (heading.group(1) or heading.group(2)).rstrip(":")
            if title.casefold() != "hallazgos":
                _append(sheet, [title, ""])
            continue
        line = re.sub(r"^(?:[-*]\s+|\d+[.)]\s+)", "", line)
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        _add_text(sheet, "", line)
    notices = list(warnings or [])
    if chart and isinstance(chart.get("warning"), str) and chart["warning"] not in notices:
        notices.append(chart["warning"])
    if chart is None:
        notices.append("No hay una gráfica compatible; indica las columnas para generarla.")
    for notice in notices:
        _add_text(sheet, "Aviso", notice)
    _add_text(sheet, "Consulta", question)
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        value = row[1].value
        if isinstance(value, str):
            sheet.row_dimensions[row[0].row].height = min(200, max(24, 15 * (len(value) // 65 + 1)))
        if row[0].value:
            row[0].font = Font(bold=True, color="0B2030")
    if rows:
        data_sheet = workbook.create_sheet("Datos")
        columns = list(dict.fromkeys(key for row in rows for key in row))
        if not columns:
            raise ValueError("No hay columnas disponibles para exportar a Excel.")
        _append(data_sheet, columns)
        for row in rows:
            _append(data_sheet, [row.get(column) for column in columns])
        data_sheet.auto_filter.ref = data_sheet.dimensions
    if chart is not None:
        _add_chat_chart(workbook, chart)
    workbook.active = workbook.sheetnames.index("Hallazgos")
    return _finish(workbook)


def build_dashboard_excel(
    metric_label: str,
    metric_value: float | None,
    accounts: float,
    vintage: int | None,
    mob: int | None,
    evolution: list[dict[str, Any]],
    rankings: list[dict[str, Any]],
    metric: str,
    is_percentage: bool,
    segment_filters: dict[str, str] | None = None,
) -> bytes:
    workbook = Workbook()
    summary = workbook.active
    assert summary is not None
    summary.title = "Resumen"
    _add_logo(summary)
    _append(summary, ["Campo", "Valor"])
    _append(summary, ["Cosecha", vintage if vintage is not None else "Todas"])
    _append(summary, ["Mes en libros", mob if mob is not None else "Todos"])
    _append(summary, [metric_label, metric_value])
    if is_percentage and metric_value is not None:
        summary.cell(summary.max_row, 2).number_format = "0.00%"
    _append(summary, ["Cuentas analizadas", accounts])
    _add_text(summary, "Alcance", "Las cuentas sumadas entre meses no son necesariamente únicas.")
    _add_text(summary, "Evolución", "Todos los meses de las cosechas seleccionadas; no aplica el filtro de mes.")
    _add_text(summary, "Clasificación", "Hasta 10 cosechas; no aplican los filtros de cosecha ni mes.")
    if segment_filters:
        labels = {"product": "Producto", "channel": "Canal", "strategy": "Estrategia"}
        _add_text(summary, "Segmentos", "; ".join(
            f"{labels[name]}: {value}" for name, value in segment_filters.items()
        ))

    ordered_evolution = sorted(evolution, key=lambda row: (row["vintage"], row["mob"]))
    for name, rows, header in (
        ("Evolución", ordered_evolution, ["Cosecha", "Mes en libros", metric_label, "Cuentas"]),
        ("Clasificación", rankings, ["Cosecha", metric_label, "Cuentas"]),
    ):
        sheet = workbook.create_sheet(name)
        _append(sheet, header)
        for row in rows:
            values = [row["vintage"]]
            if name == "Evolución":
                values.append(row["mob"])
            values.extend([row["metrics"][metric], row["measures"]["accounts"]])
            _append(sheet, values)
            metric_column = 3 if name == "Evolución" else 2
            if is_percentage and row["metrics"][metric] is not None:
                sheet.cell(sheet.max_row, metric_column).number_format = "0.00%"
        sheet.auto_filter.ref = sheet.dimensions

    charts = workbook.create_sheet("Gráficas")
    _add_logo(charts)
    _append(charts, ["Gráficas del panel", "Alcance"])
    _add_text(charts, "Evolución", "Todos los meses de las cosechas seleccionadas; no aplica el filtro de mes.")
    _add_text(charts, "Clasificación", "Hasta 10 cosechas; no aplican los filtros de cosecha ni mes.")
    _add_text(charts, "Cuentas", "Observaciones por mes; no son necesariamente cuentas únicas.")
    if segment_filters:
        _add_text(charts, "Segmentos", "; ".join(
            f"{labels[name]}: {value}" for name, value in segment_filters.items()
        ))
    workbook.active = workbook.sheetnames.index("Gráficas")

    evolution_sheet = workbook["Evolución"]
    groups: dict[int, list[int]] = {}
    for index, row in enumerate(ordered_evolution, start=2):
        groups.setdefault(row["vintage"], []).append(index)

    for column, title, anchor in (
        (3, f"{metric_label} por mes en libros", "A8"),
        (4, "Cuentas por mes en libros", "A27"),
    ):
        chart = ScatterChart(scatterStyle="lineMarker")
        chart.title = title
        chart.x_axis = NumericAxis(axId=10, crossAx=20, axPos="b", title="Mes en libros (MOB)")
        chart.y_axis = NumericAxis(
            axId=20, crossAx=10, title=metric_label if column == 3 else "Cuentas",
            numFmt=NumFmt(formatCode="0.00%") if column == 3 and is_percentage else None,
        )
        chart.width, chart.height = 24, 9
        for vintage_value, indices in groups.items():
            if column == 3 and all(
                ordered_evolution[index - 2]["metrics"][metric] is None for index in indices
            ):
                continue
            x_values = Reference(evolution_sheet, min_col=2, min_row=indices[0], max_row=indices[-1])
            y_values = Reference(evolution_sheet, min_col=column, min_row=indices[0], max_row=indices[-1])
            series = Series(y_values, x_values, title=str(vintage_value))
            series.marker.symbol = "circle"
            chart.series.append(series)
        if chart.series:
            charts.add_chart(chart, anchor)

    if rankings and any(row["metrics"][metric] is not None for row in rankings):
        ranking_sheet = workbook["Clasificación"]
        chart = BarChart()
        chart.title = f"{metric_label} por cosecha"
        chart.x_axis = TextAxis(axPos="b", title="Cosecha")
        chart.y_axis = NumericAxis(
            title=metric_label, numFmt=NumFmt(formatCode="0.00%") if is_percentage else None,
        )
        chart.width, chart.height = 24, 9
        chart.legend = None
        chart.add_data(Reference(ranking_sheet, min_col=2, min_row=1, max_row=len(rankings) + 1), titles_from_data=True)
        chart.set_categories(Reference(ranking_sheet, min_col=1, min_row=2, max_row=len(rankings) + 1))
        charts.add_chart(chart, "A46")
    return _finish(workbook)
