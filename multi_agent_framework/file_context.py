"""Extract bounded, in-memory context from user-uploaded files."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from io import BytesIO, StringIO
from itertools import islice
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pypdf import PdfReader
from pypdf.errors import PdfReadError


MAX_UPLOAD_FILE_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_FILES = 3
MAX_FILE_CONTEXT_CHARS = 6_000
MAX_TABLE_ROWS = 500
MAX_PROMPT_TABLE_ROWS = 60
MAX_PDF_PAGES = 20
MAX_WORKSHEETS = 5
TRUNCATION_NOTICE = "\n[Se omitió contenido por el límite de contexto.]"


@dataclass(frozen=True)
class UploadedFileContext:
    name: str
    digest: str
    content: str
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool

    def prompt_value(self) -> dict[str, Any]:
        return {
            "nombre": self.name,
            "contenido": self.content,
            "contenido_recortado": self.truncated,
        }


def _column_names(values: tuple[Any, ...] | list[Any]) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for index, value in enumerate(values, start=1):
        name = str(value).strip() if value is not None else ""
        if not name:
            name = f"Columna {index}"
        count = seen.get(name, 0)
        seen[name] = count + 1
        names.append(name if count == 0 else f"{name}_{count + 1}")
    if not names or len(names) > 100:
        raise ValueError("El archivo debe tener entre 1 y 100 columnas.")
    return names


def _table_context(columns: list[str], rows: list[dict[str, Any]]) -> tuple[str, bool]:
    included = rows[:MAX_PROMPT_TABLE_ROWS]
    truncated = len(rows) > len(included)
    while True:
        content = json.dumps(
            {"columnas": columns, "filas": included},
            ensure_ascii=False,
            default=str,
        )
        if len(content) <= MAX_FILE_CONTEXT_CHARS:
            break
        truncated = True
        if included:
            included = included[: max(0, len(included) // 2)]
            continue
        content = json.dumps(
            {"columnas": columns[:30], "filas": []},
            ensure_ascii=False,
            default=str,
        )
        if len(content) > MAX_FILE_CONTEXT_CHARS:
            raise ValueError("Los encabezados del archivo exceden el límite de contexto.")
        break
    if truncated:
        notice = "\n[Se omitieron filas por el límite de contexto.]"
        while len(content) + len(notice) > MAX_FILE_CONTEXT_CHARS and included:
            included = included[: max(0, len(included) // 2)]
            content = json.dumps(
                {"columnas": columns, "filas": included},
                ensure_ascii=False,
                default=str,
            )
        if len(content) + len(notice) > MAX_FILE_CONTEXT_CHARS:
            raise ValueError("Los encabezados del archivo exceden el límite de contexto.")
        content += notice
    return content, truncated


def _read_csv(data: bytes) -> tuple[list[str], list[dict[str, Any]], bool]:
    try:
        text = data.decode("utf-8-sig")
        reader = csv.DictReader(StringIO(text))
        if not reader.fieldnames:
            raise ValueError("El CSV no contiene encabezados.")
        columns = _column_names(reader.fieldnames)
        source_columns = reader.fieldnames
        rows: list[dict[str, Any]] = []
        for row in islice(reader, MAX_TABLE_ROWS + 1):
            if None in row:
                raise ValueError("Una fila del CSV contiene más valores que encabezados.")
            rows.append({
                column: row.get(source_column)
                for column, source_column in zip(columns, source_columns)
            })
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValueError(f"No se pudo leer el CSV como UTF-8: {error}") from error
    truncated = len(rows) > MAX_TABLE_ROWS
    return columns, rows[:MAX_TABLE_ROWS], truncated


def _read_xlsx(data: bytes) -> tuple[list[str], list[dict[str, Any]], bool]:
    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException, OSError, ValueError) as error:
        raise ValueError(f"No se pudo abrir el archivo XLSX: {error}") from error

    all_rows: list[dict[str, Any]] = []
    all_columns: list[str] = []
    truncated = len(workbook.worksheets) > MAX_WORKSHEETS
    try:
        for sheet in workbook.worksheets[:MAX_WORKSHEETS]:
            iterator = sheet.iter_rows(values_only=True)
            header_row = next(iterator, None)
            if not header_row or not any(value is not None for value in header_row):
                continue
            columns = _column_names(header_row)
            all_columns.extend(f"{sheet.title}.{column}" for column in columns)
            for row in islice(iterator, MAX_TABLE_ROWS + 1):
                if not any(value is not None for value in row):
                    continue
                if len(all_rows) == MAX_TABLE_ROWS:
                    truncated = True
                    break
                all_rows.append({
                    f"{sheet.title}.{column}": row[index] if index < len(row) else None
                    for index, column in enumerate(columns)
                })
            if len(all_rows) >= MAX_TABLE_ROWS:
                truncated = True
                break
    finally:
        workbook.close()

    if not all_columns:
        raise ValueError("El XLSX no contiene hojas con encabezados y datos.")
    return all_columns, all_rows, truncated


def _read_pdf(data: bytes) -> tuple[str, bool]:
    try:
        reader = PdfReader(BytesIO(data), strict=True)
    except (PdfReadError, OSError, ValueError) as error:
        raise ValueError(f"No se pudo abrir el PDF: {error}") from error
    if reader.is_encrypted:
        raise ValueError("No se pueden analizar archivos PDF protegidos con contraseña.")

    page_count = len(reader.pages)
    pages = reader.pages[:MAX_PDF_PAGES]
    extracted = [
        f"Página {index + 1}:\n{page.extract_text() or ''}"
        for index, page in enumerate(pages)
    ]
    text = "\n\n".join(extracted).strip()
    if not text:
        raise ValueError("El PDF no contiene texto extraíble; no se admite OCR.")
    truncated = page_count > MAX_PDF_PAGES or len(text) > MAX_FILE_CONTEXT_CHARS
    if truncated:
        text = text[:MAX_FILE_CONTEXT_CHARS - len(TRUNCATION_NOTICE)]
        text += TRUNCATION_NOTICE
    return text, truncated


def extract_uploaded_file(name: str, data: bytes) -> UploadedFileContext:
    if not data:
        raise ValueError("El archivo está vacío.")
    if len(data) > MAX_UPLOAD_FILE_BYTES:
        raise ValueError("El archivo supera el límite de 10 MB.")

    extension = Path(name).suffix.casefold()
    columns: list[str] = []
    rows: list[dict[str, Any]] = []
    truncated = False
    if extension == ".csv":
        columns, rows, truncated = _read_csv(data)
        content, context_truncated = _table_context(columns, rows)
        truncated = truncated or context_truncated
    elif extension == ".xlsx":
        columns, rows, truncated = _read_xlsx(data)
        content, context_truncated = _table_context(columns, rows)
        truncated = truncated or context_truncated
    elif extension == ".pdf":
        content, truncated = _read_pdf(data)
    elif extension == ".txt":
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError("El archivo TXT debe estar codificado en UTF-8.") from error
        truncated = len(content) > MAX_FILE_CONTEXT_CHARS
        if truncated:
            content = content[:MAX_FILE_CONTEXT_CHARS - len(TRUNCATION_NOTICE)]
            content += TRUNCATION_NOTICE
    else:
        raise ValueError("Formato no compatible. Usa CSV, XLSX, PDF o TXT.")

    return UploadedFileContext(
        name=name,
        digest=hashlib.sha256(data).hexdigest(),
        content=content,
        columns=columns,
        rows=rows,
        truncated=truncated,
    )
