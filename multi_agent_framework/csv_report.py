"""Build CSV downloads from structured query results."""

from __future__ import annotations

import csv
import json
from io import StringIO
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .file_context import UploadedFileContext


def _cell(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        try:
            float(value)
        except ValueError:
            return "'" + value
    return value


def build_csv_report(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        raise ValueError("No hay filas tabulares disponibles para exportar.")
    columns = list(dict.fromkeys(key for row in rows for key in row))
    if not columns:
        raise ValueError("No hay columnas disponibles para exportar.")
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: _cell(row.get(key)) for key in columns})
    return buffer.getvalue().encode("utf-8-sig")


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
    for call in tool_results:
        result = call.get("result")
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
