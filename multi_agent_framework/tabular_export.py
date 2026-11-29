"""Extract tabular rows from structured query results."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .file_context import UploadedFileContext


def _flatten_row(row: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flattened: dict[str, Any] = {}
    for key, value in row.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            flattened.update(_flatten_row(value, name))
        else:
            flattened[name] = value
    return flattened


def rows_for_export(
    tool_results: list[dict[str, Any]],
    files: list[UploadedFileContext],
    chart: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    cohort_calls = [
        call for call in tool_results
        if call.get("tool") in {"cohort_curve", "portfolio_kpis"}
        and call.get("result")
        and not (isinstance(call["result"], dict) and "error" in call["result"])
    ]
    if (
        len(cohort_calls) > 1 and chart
        and (chart.get("kind"), chart.get("x")) in {("line", "MOB"), ("bar", "Cosecha")}
    ):
        rows = chart.get("data")
        if isinstance(rows, list) and rows and all(isinstance(row, dict) for row in rows):
            y_key = chart.get("y")
            if chart.get("unit") == "%" and isinstance(y_key, str):
                return [
                    {f"{key} (%)" if key == y_key else key: value for key, value in row.items()}
                    for row in rows
                ]
            return rows
    for call in tool_results:
        result = call.get("result")
        if (
            call.get("tool") == "portfolio_kpis"
            and isinstance(result, dict) and "error" not in result
            and result.get("row_count") != 0
            and isinstance(result.get("metrics"), dict)
        ):
            arguments = call.get("arguments")
            filters = arguments.get("filters") if isinstance(arguments, dict) else None
            return [_flatten_row({
                **({"filters": filters} if isinstance(filters, dict) else {}),
                **result,
            })]
        rows = result if isinstance(result, list) else (
            result.get("resultados") if isinstance(result, dict) else None
        )
        if isinstance(rows, list) and rows and all(isinstance(row, dict) for row in rows):
            return [_flatten_row(row) for row in rows]
    for uploaded in files:
        if uploaded.rows:
            return uploaded.rows
    if chart is not None and isinstance(chart.get("data"), list):
        rows = chart["data"]
        if rows and all(isinstance(row, dict) for row in rows):
            return rows
    return []
