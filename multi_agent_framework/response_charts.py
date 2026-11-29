"""Build chart-ready data from validated analytical tool results."""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .file_context import UploadedFileContext


DIMENSION_LABELS = {
    "vintage": "Cosecha",
    "strategy": "Estrategia",
    "strategy_segment": "Segmento de estrategia",
    "product": "Producto",
    "channel": "Canal",
    "age_tag": "Etiqueta de edad",
    "score_tag": "Grupo de puntuación",
    "mob": "Mes en libros (MOB)",
}

METRIC_KEYWORDS = (
    ("delinquency_rate_accounts", ("morosidad por cuenta", "morosidad de cuentas")),
    ("gross_chargeoff_rate", ("castigo bruto",)),
    ("net_chargeoff_rate", ("castigo neto",)),
    ("recovery_rate", ("recuperación", "recovery rate")),
    ("utilization_rate", ("utilización", "utilization rate")),
    ("operating_margin_rate", ("tasa de margen", "margen porcentual")),
    ("operating_margin", ("margen operativo",)),
    ("efficiency_ratio", ("eficiencia", "efficiency ratio")),
    (
        "acquisition_cost_per_account",
        ("costo de adquisición", "costo por cuenta"),
    ),
    ("delinquency_rate_amount", ("morosidad", "delinquency")),
)


def _select_metric(
    request: str,
    available_metrics: set[str],
    metric_labels: dict[str, str],
) -> str | None:
    normalized_request = request.casefold()
    for metric, label in sorted(metric_labels.items(), key=lambda item: len(item[1]), reverse=True):
        if (
            metric.casefold() in normalized_request
            or label.casefold() in normalized_request
        ):
            return metric if metric in available_metrics else None
    for metric, keywords in METRIC_KEYWORDS:
        if any(keyword in normalized_request for keyword in keywords):
            return metric if metric in available_metrics else None
    return next(
        (metric for metric in metric_labels if metric in available_metrics),
        None,
    )


def _chart_value(
    value: Any,
    metric: str,
    non_percentage_metrics: set[str],
) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    numeric_value = float(value)
    return numeric_value if metric in non_percentage_metrics else numeric_value * 100


def _cohort_chart(
    calls: list[dict[str, Any]],
    first_index: int,
    metric: str,
    label: str,
    non_percentage_metrics: set[str],
) -> dict[str, Any] | None:
    first = calls[first_index]
    arguments = first.get("arguments")
    filters = arguments.get("filters") if isinstance(arguments, dict) else None
    comparable = (
        isinstance(arguments, dict)
        and isinstance(filters, dict)
        and set(arguments) == {"filters"}
    )
    segments = (
        {key: value for key, value in filters.items() if key not in {"vintage", "mob"}}
        if isinstance(filters, dict) and comparable else None
    )
    points: dict[tuple[str, int], dict[str, Any]] = {}
    warning = False

    for index, call in enumerate(calls[first_index:], start=first_index):
        if call.get("tool") != "cohort_curve" or not isinstance(call.get("result"), list):
            continue
        if index != first_index:
            other_args = call.get("arguments")
            other_filters = other_args.get("filters") if isinstance(other_args, dict) else None
            if (
                not comparable
                or not isinstance(other_args, dict)
                or not isinstance(other_filters, dict)
                or set(other_args) != {"filters"}
                or {key: value for key, value in other_filters.items() if key not in {"vintage", "mob"}} != segments
            ):
                warning = True
                continue
        for row in call["result"]:
            value = _chart_value(row.get("metrics", {}).get(metric), metric, non_percentage_metrics)
            if value is None:
                continue
            key = (str(row["vintage"]), row["mob"])
            point = {"MOB": row["mob"], "Cosecha": str(row["vintage"]), label: value}
            if key in points and points[key] != point:
                warning = True
            else:
                points[key] = point

    if not points:
        return None
    chart = {
        "kind": "line",
        "data": [points[key] for key in sorted(points)],
        "x": "MOB",
        "y": label,
        "color": "Cosecha",
        "alt": f"{label} por mes en libros y cosecha",
    }
    if warning:
        chart["warning"] = (
            "La gráfica omite resultados con filtros incompatibles o valores contradictorios; "
            "comprueba su alcance antes de interpretarla."
        )
    return chart


def _cohort_call(call: dict[str, Any]) -> dict[str, Any] | None:
    if call.get("tool") == "cohort_curve":
        return call
    arguments = call.get("arguments")
    filters = arguments.get("filters") if isinstance(arguments, dict) else None
    result = call.get("result")
    if (
        call.get("tool") != "portfolio_kpis"
        or not isinstance(arguments, dict)
        or not isinstance(filters, dict)
        or set(arguments) != {"filters"}
        or not isinstance(result, dict)
        or "error" in result
        or result.get("row_count") == 0
    ):
        return None
    vintage, mob = filters.get("vintage"), filters.get("mob")
    if not all(
        isinstance(value, int) and not isinstance(value, bool)
        or isinstance(value, str) and value.isascii() and value.isdecimal()
        for value in (vintage, mob)
    ):
        return None
    return {
        "tool": "cohort_curve",
        "arguments": arguments,
        "result": [{**result, "vintage": int(vintage), "mob": int(mob)}],
    }


def requests_bar_chart(request: str) -> bool:
    return bool(re.search(r"\b(?:barras?|bar)\b", request, re.IGNORECASE))


def vintage_bar_chart(chart: dict[str, Any]) -> dict[str, Any] | None:
    """Convert a single-MOB cohort chart into a comparison without changing values."""
    if chart.get("kind") == "bar":
        return chart
    rows = chart.get("data")
    metric = chart.get("y")
    if (
        chart.get("kind") != "line" or chart.get("x") != "MOB"
        or chart.get("color") != "Cosecha" or not isinstance(metric, str)
        or not isinstance(rows, list) or len(rows) < 2
        or any(not isinstance(row, dict) or "MOB" not in row or "Cosecha" not in row
               or metric not in row for row in rows)
    ):
        return None
    mobs = {row["MOB"] for row in rows}
    vintages = {row["Cosecha"] for row in rows}
    if len(mobs) != 1 or len(vintages) != len(rows):
        return None
    mob = next(iter(mobs))
    return {
        **{key: value for key, value in chart.items() if key != "color"},
        "kind": "bar",
        "x": "Cosecha",
        "data": [{"Cosecha": row["Cosecha"], metric: row[metric]} for row in rows],
        "alt": f"{metric} por cosecha en MOB {mob}",
    }


def _cohort_chart_for_request(chart: dict[str, Any], request: str) -> dict[str, Any]:
    if not requests_bar_chart(request):
        return chart
    converted = vintage_bar_chart(chart)
    if converted is not None:
        return converted
    warning = (
        "No se puede comparar por cosecha en un solo MOB con estos datos; "
        "se muestra la evolución disponible."
    )
    existing = chart.get("warning")
    return {**chart, "warning": f"{existing} {warning}" if existing else warning}


def build_response_chart(
    tool_results: list[dict[str, Any]],
    request: str,
    metric_labels: dict[str, str],
    non_percentage_metrics: set[str],
) -> dict[str, Any] | None:
    """Build a chart from compatible analytical evidence."""
    for index, tool_result in enumerate(tool_results):
        tool = tool_result.get("tool")
        result = tool_result.get("result")

        if tool == "portfolio_kpis":
            if _cohort_call(tool_result) is None:
                continue
            calls = [
                converted for call in tool_results[index:]
                if (converted := _cohort_call(call)) is not None
            ]
            if not calls or not isinstance(calls[0]["result"], list):
                continue
            rows = calls[0]["result"]
            if not rows:
                continue
            metric = _select_metric(request, set(rows[0].get("metrics", {})), metric_labels)
            if metric is not None:
                chart = _cohort_chart(calls, 0, metric, metric_labels[metric], non_percentage_metrics)
                if chart and (len(chart["data"]) > 1 or chart.get("warning")):
                    return _cohort_chart_for_request(chart, request)

        if tool == "cohort_curve" and isinstance(result, list) and result:
            metric = _select_metric(
                request,
                set(result[0].get("metrics", {})),
                metric_labels,
            )
            if metric is None:
                continue
            label = metric_labels[metric]
            calls = [
                converted for call in tool_results[index:]
                if (converted := _cohort_call(call)) is not None
            ]
            chart = _cohort_chart(calls, 0, metric, label, non_percentage_metrics)
            if chart:
                return _cohort_chart_for_request(chart, request)

        if tool in {"segment_ranking", "kpis_by_dimension", "anomaly_candidates"}:
            if not isinstance(result, list) or not result:
                continue
            dimension = next(
                (name for name in DIMENSION_LABELS if name in result[0]),
                None,
            )
            metric = _select_metric(
                request,
                set(result[0].get("metrics", {})),
                metric_labels,
            )
            if dimension is None or metric is None:
                continue
            label = metric_labels[metric]
            group_label = DIMENSION_LABELS[dimension]
            chart_rows = result
            if tool == "kpis_by_dimension":
                chart_rows = sorted(
                    result,
                    key=lambda row: row.get("metrics", {}).get(metric)
                    if isinstance(row.get("metrics", {}).get(metric), (int, float))
                    else float("-inf"),
                    reverse=True,
                )
            data = [
                {group_label: str(row[dimension]), label: value}
                for row in chart_rows[:10]
                if (value := _chart_value(
                    row.get("metrics", {}).get(metric),
                    metric,
                    non_percentage_metrics,
                )) is not None
            ]
            if data:
                return {
                    "kind": "bar",
                    "data": data,
                    "x": group_label,
                    "y": label,
                    "alt": f"{label} por {group_label.lower()}",
                }

        if tool == "vintage_comparison" and isinstance(result, dict):
            metric = _select_metric(
                request,
                set(result.get("metric_delta", {})),
                metric_labels,
            )
            if metric is None:
                continue
            label = metric_labels[metric]
            data = [
                {
                    "Cosecha": str(result.get(f"{side}_vintage")),
                    label: value,
                }
                for side in ("baseline", "comparison")
                if (value := _chart_value(
                    result.get(side, {}).get("metrics", {}).get(metric),
                    metric,
                    non_percentage_metrics,
                )) is not None
            ]
            if data:
                arguments = tool_result.get("arguments")
                mob = result.get("mob")
                if mob is None and isinstance(arguments, dict):
                    mob = arguments.get("mob")
                scope = (
                    f" en MOB {mob}" if isinstance(mob, int) and not isinstance(mob, bool)
                    else ""
                )
                return {
                    "kind": "bar",
                    "data": data,
                    "x": "Cosecha",
                    "y": label,
                    "alt": f"{label} para las cosechas comparadas{scope}",
                }

    return None


def build_uploaded_file_chart(
    files: list[UploadedFileContext],
    chart_spec: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if chart_spec is None:
        return None
    if not files:
        return None
    x_key = chart_spec["x"]
    y_key = chart_spec["y"]
    series_key = chart_spec.get("series")
    for uploaded in files:
        required = {x_key, y_key}
        if series_key:
            required.add(series_key)
        if not required.issubset(uploaded.columns):
            continue

        data: list[dict[str, Any]] = []
        for row in uploaded.rows:
            x_value = row.get(x_key)
            y_value = row.get(y_key)
            if y_value is None or isinstance(y_value, bool):
                continue
            try:
                numeric_value = float(y_value)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(numeric_value) or x_value is None:
                continue
            item: dict[str, Any] = {x_key: str(x_value), y_key: numeric_value}
            if series_key and row.get(series_key) is not None:
                item[series_key] = str(row[series_key])
            data.append(item)

        if data:
            chart = {
                "kind": chart_spec["kind"],
                "data": data,
                "x": x_key,
                "y": y_key,
                "color": series_key,
                "alt": f"{y_key} por {x_key}",
            }
            if series_key:
                chart["color"] = series_key
            return chart
    raise ValueError("No se encontraron datos numéricos para la gráfica solicitada.")


def infer_uploaded_file_chart(files: list[UploadedFileContext]) -> dict[str, Any] | None:
    """Chart a two-column table only when its category and numeric value are unambiguous."""
    tables = [file for file in files if file.rows]
    if len(tables) != 1:
        return None
    table = tables[0]
    if len(table.columns) != 2 or len(table.rows) < 2:
        return None

    def numeric(column: str) -> bool:
        for row in table.rows:
            value = row.get(column)
            if value is None or isinstance(value, bool):
                return False
            try:
                number = float(value)
            except (TypeError, ValueError):
                return False
            if not math.isfinite(number):
                return False
        return True

    numeric_columns = [column for column in table.columns if numeric(column)]
    if len(numeric_columns) != 1:
        return None
    y = numeric_columns[0]
    x = next(column for column in table.columns if column != y)
    categories = [row.get(x) for row in table.rows]
    if any(value is None or not str(value).strip() for value in categories):
        return None
    if len({str(value) for value in categories}) != len(categories):
        return None
    return build_uploaded_file_chart(files, {"kind": "bar", "x": x, "y": y})
