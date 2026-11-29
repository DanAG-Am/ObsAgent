"""Conservative checks of portfolio answers against analytical tool results."""

from __future__ import annotations

import math
import re
from typing import Any

from .display_labels import FIELD_LABELS
from .response_charts import METRIC_KEYWORDS, _cohort_call, _select_metric


ANALYTICAL_TOOLS = {
    "portfolio_kpis", "cohort_curve", "kpis_by_dimension",
    "vintage_comparison", "segment_ranking", "anomaly_candidates",
}
NON_PERCENTAGE_METRICS = {"operating_margin", "acquisition_cost_per_account"}
NUMBER_LIST = r"\d+(?:(?:\s*,\s*|\s+y\s+|\s+e\s+)\d+)*"
SEGMENT_NAMES = {"producto": "product", "canal": "channel", "estrategia": "strategy"}


def _mentioned_numbers(text: str, prefix: str) -> set[int]:
    matches = re.finditer(rf"\b{prefix}\s*:?\s*({NUMBER_LIST})", text, re.IGNORECASE)
    return {int(number) for match in matches for number in re.findall(r"\d+", match.group(1))}


def _collect_metrics(value: Any, percentages: list[float], names: set[str]) -> None:
    if isinstance(value, list):
        for item in value:
            _collect_metrics(item, percentages, names)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in {"metrics", "metric_delta"} and isinstance(item, dict):
                if key == "metrics":
                    names.update(item)
                percentages.extend(
                    float(number) * 100
                    for metric, number in item.items()
                    if metric not in NON_PERCENTAGE_METRICS
                    and isinstance(number, (int, float))
                    and not isinstance(number, bool)
                    and math.isfinite(number)
                )
            elif isinstance(item, (dict, list)):
                _collect_metrics(item, percentages, names)


def _coverage(call: dict[str, Any]) -> tuple[set[int], set[int]]:
    vintages: set[int] = set()
    mobs: set[int] = set()
    result = call["result"]
    if isinstance(result, list):
        for row in result:
            if isinstance(row, dict):
                if isinstance(row.get("vintage"), int):
                    vintages.add(row["vintage"])
                if isinstance(row.get("mob"), int):
                    mobs.add(row["mob"])
    elif isinstance(result, dict):
        for key in ("baseline_vintage", "comparison_vintage"):
            if isinstance(result.get(key), int):
                vintages.add(result[key])
        if isinstance(result.get("mob"), int):
            mobs.add(result["mob"])
    arguments = call.get("arguments")
    filters = arguments.get("filters") if isinstance(arguments, dict) else None
    has_rows = bool(result) and not (isinstance(result, dict) and result.get("row_count") == 0)
    if isinstance(filters, dict) and has_rows:
        for name, target in (("vintage", vintages), ("mob", mobs)):
            value = filters.get(name)
            if not target and (isinstance(value, int) or isinstance(value, str) and value.isdecimal()):
                target.add(int(value))
    return vintages, mobs


def validate_portfolio_response(
    question: str, answer: str, calls: list[dict[str, Any]],
    chart: dict[str, Any] | None = None,
) -> list[str]:
    """Flag detectable mismatches; this does not certify narrative accuracy."""
    analytical = [
        call for call in calls
        if call.get("tool") in ANALYTICAL_TOOLS
        and isinstance(call.get("result"), (dict, list))
        and not (isinstance(call["result"], dict) and "error" in call["result"])
    ]
    if not analytical:
        return []

    percentages: list[float] = []
    available_metrics: set[str] = set()
    vintages: set[int] = set()
    mobs: set[int] = set()
    for call in analytical:
        _collect_metrics(call["result"], percentages, available_metrics)
        call_vintages, call_mobs = _coverage(call)
        vintages.update(call_vintages)
        mobs.update(call_mobs)

    warnings = []
    if not re.search(r"\bcompar(?:a|ar|ación|acion)\b", question, re.IGNORECASE):
        for label, dimension in SEGMENT_NAMES.items():
            match = re.search(
                rf"\b{label}\s+(?!(?:con|por|de|en|y|ni|que|para|más|mas|mayor|menor|seleccionado|seleccionada)\b)"
                r"([^\d,.;:]+?)(?=\s+(?:para|de|del|en|con|y|sin)\b|[,.;:]|$)",
                question, re.IGNORECASE,
            )
            if not match:
                continue
            requested = match.group(1).strip().strip("\"'")
            filters = [
                call["arguments"].get("filters") if isinstance(call.get("arguments"), dict) else None
                for call in analytical
            ]
            if not filters or any(
                not isinstance(item, dict)
                or not isinstance(item.get(dimension), str)
                or item[dimension].strip().casefold() != requested.casefold()
                for item in filters
            ):
                warnings.append(
                    f"No se pudo comprobar el filtro {label} {requested} en todos los resultados."
                )
    if any(
        keyword in question.casefold()
        for _, keywords in METRIC_KEYWORDS for keyword in keywords
    ) and _select_metric(
        question, available_metrics,
        {name: FIELD_LABELS[name] for name in available_metrics if name in FIELD_LABELS},
    ) is None:
        warnings.append("No se encontró el indicador solicitado en los resultados consultados.")
    for prefix, available, label in (
        (r"cosechas?", vintages, "cosecha"),
        (r"MOB", mobs, "MOB"),
    ):
        mentioned = _mentioned_numbers(question, prefix) | _mentioned_numbers(answer, prefix)
        if missing := sorted(mentioned - available):
            warnings.append(
                f"No se pudo comprobar {label} "
                + ", ".join(str(value) for value in missing)
                + " en la evidencia consultada."
            )

    if chart and chart.get("kind") == "line" and chart.get("x") == "MOB":
        requested_vintages = _mentioned_numbers(question, r"cosechas?")
        chart_mobs = {
            row["MOB"] for row in chart["data"]
            if len(requested_vintages) != 1
            or str(row.get("Cosecha")) == str(next(iter(requested_vintages)))
        }
        missing = sorted(_mentioned_numbers(question, r"MOB") - chart_mobs)
        if missing:
            warnings.append(
                "La gráfica no incluye los MOB solicitados: "
                + ", ".join(str(value) for value in missing)
                + "."
            )

    unmatched = []
    for match in re.finditer(r"(?<![\w.,])([+-]?\d+(?:[.,]\d+)?)\s*%", answer):
        number = match.group(1).replace(",", ".")
        value = float(number)
        digits = len(number.partition(".")[2])
        tolerance = 0.5 * 10 ** -digits + 1e-9
        if not any(abs(value - candidate) <= tolerance for candidate in percentages):
            unmatched.append(match.group(0))
    if unmatched:
        warnings.append(
            "No se pudieron contrastar estos porcentajes con los resultados: "
            + ", ".join(dict.fromkeys(unmatched))
            + "."
        )

    cohort_rows = []
    for call in analytical:
        converted = _cohort_call(call)
        if converted and isinstance(converted.get("result"), list):
            cohort_rows.extend(row for row in converted["result"] if isinstance(row, dict))
    metric_names = {
        metric
        for row in cohort_rows
        for metric in row.get("metrics", {})
        if metric not in NON_PERCENTAGE_METRICS
    }
    metric = _select_metric(
        question, metric_names,
        {name: FIELD_LABELS[name] for name in metric_names if name in FIELD_LABELS},
    )
    if metric:
        for match in re.finditer(
            r"\bMOB\s+(\d+)\s*\**\s*:\s*"
            r"(?:(?!\bMOB\b).){0,160}?([+-]?\d+(?:[.,]\d+)?)\s*%",
            answer, re.IGNORECASE | re.DOTALL,
        ):
            mob = int(match.group(1))
            number = match.group(2).replace(",", ".")
            value = float(number)
            tolerance = 0.5 * 10 ** -len(number.partition(".")[2]) + 1e-9
            expected = {
                float(row["metrics"][metric]) * 100
                for row in cohort_rows
                if row.get("mob") == mob
                and isinstance(row.get("metrics", {}).get(metric), (int, float))
                and not isinstance(row["metrics"][metric], bool)
                and math.isfinite(row["metrics"][metric])
            }
            if len(expected) == 1 and not any(abs(value - item) <= tolerance for item in expected):
                warnings.append(f"El porcentaje indicado para MOB {mob} no coincide con la evidencia.")
    return warnings
