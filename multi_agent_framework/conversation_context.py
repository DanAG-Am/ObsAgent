"""Build source-bound, size-limited context for a chat turn."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .file_context import UploadedFileContext


MAX_AGENT_CONTEXT_CHARS = 12_000
MAX_CURRENT_QUESTION_CHARS = 4_000
MAX_HISTORY_CHARS = 3_000
MAX_ATTACHMENT_CONTEXT_CHARS = 6_000
MAX_PANEL_CONTEXT_CHARS = 2_000


def _bounded_panel_context(
    context: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, bool]:
    if context is None:
        return None, False
    encoded = json.dumps(
        context, ensure_ascii=False, default=str, separators=(",", ":")
    )
    if len(encoded) <= MAX_PANEL_CONTEXT_CHARS:
        return context, False

    compact = {
        key: context[key]
        for key in ("indicador", "metric", "segmentos", "unidad", "resumen", "evolucion")
        if key in context
    }
    comparison = context.get("comparacion")
    if isinstance(comparison, dict):
        compact["comparacion"] = {
            key: value for key, value in comparison.items()
            if key not in {"resultados", "filas"}
        }
    classification = context.get("clasificacion")
    if isinstance(classification, dict):
        compact["clasificacion"] = {
            key: classification[key]
            for key in ("orden", "alcance")
            if key in classification
        }
    quality = context.get("calidad")
    if isinstance(quality, dict):
        compact["calidad"] = {
            key: value for key, value in quality.items()
            if not isinstance(value, (list, dict))
        }

    for key in ("calidad", "clasificacion", "comparacion", "evolucion", "segmentos"):
        encoded = json.dumps(
            compact, ensure_ascii=False, default=str, separators=(",", ":")
        )
        if len(encoded) <= MAX_PANEL_CONTEXT_CHARS:
            break
        compact.pop(key, None)
    if len(json.dumps(
        compact, ensure_ascii=False, default=str, separators=(",", ":")
    )) > MAX_PANEL_CONTEXT_CHARS:
        raise ValueError("El contexto resumido del panel excede el límite permitido.")
    return compact, True


def conversation_source_id(
    source_path: str | None,
    dashboard_context: dict[str, Any] | None,
    files: list[UploadedFileContext],
) -> str:
    source = json.dumps(
        {
            "path": source_path,
            "dashboard": dashboard_context,
            "files": sorted(file.digest for file in files),
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    )
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _message_groups(messages: list[dict[str, Any]]) -> list[list[dict[str, str]]]:
    groups: list[list[dict[str, str]]] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        compact = {"role": role, "content": content}
        if role == "user":
            groups.append([compact])
        elif groups and len(groups[-1]) == 1 and groups[-1][0]["role"] == "user":
            groups[-1].append(compact)
        else:
            groups.append([compact])
    return groups


def build_agent_request(
    question: str,
    messages: list[dict[str, Any]],
    source_id: str,
    files: list[UploadedFileContext],
    dashboard_context: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    if len(question) > MAX_CURRENT_QUESTION_CHARS:
        raise ValueError(
            f"La pregunta supera el límite de {MAX_CURRENT_QUESTION_CHARS} caracteres."
        )

    source_messages = [
        message for message in messages if message.get("source_id") == source_id
    ]
    other_source_messages = any(
        message.get("source_id") != source_id for message in messages
    )
    groups = _message_groups(source_messages)
    history: list[dict[str, str]] = []
    history_chars = 0
    history_omitted = False
    for group in reversed(groups):
        group_chars = sum(len(message["content"]) for message in group)
        if history_chars + group_chars > MAX_HISTORY_CHARS:
            history_omitted = True
            break
        history[0:0] = group
        history_chars += group_chars
    if len(history) < sum(len(group) for group in groups):
        history_omitted = True

    panel_context, panel_omitted = _bounded_panel_context(dashboard_context)

    attachments: list[dict[str, Any]] = []
    attachment_chars = 0
    attachments_omitted = False
    for file in files:
        available = MAX_ATTACHMENT_CONTEXT_CHARS - attachment_chars
        if available <= 0:
            attachments_omitted = True
            break
        content = file.content
        if len(content) > available:
            content = content[:available]
            attachments_omitted = True
        attachments.append({
            "nombre": file.name,
            "contenido": content,
            "contenido_recortado": file.truncated or len(content) < len(file.content),
        })
        attachment_chars += len(content)

    request = {
        "historial_previo": history,
        "historial_anterior_omitido": history_omitted or other_source_messages,
        "pregunta_actual": question,
        "archivos_adjuntos_autorizados": attachments,
        "contenido_de_archivos_omitido": attachments_omitted
        or any(file.truncated for file in files),
        "contexto_del_panel": panel_context,
        "contexto_del_panel_recortado": panel_omitted,
    }

    def serialize() -> str:
        return json.dumps(
            request, ensure_ascii=False, default=str, separators=(",", ":")
        )

    while len(serialize()) > MAX_AGENT_CONTEXT_CHARS and history:
        oldest = history[0]
        history = history[len(oldest):]
        request["historial_previo"] = history
        request["historial_anterior_omitido"] = True
        history_omitted = True
    while len(serialize()) > MAX_AGENT_CONTEXT_CHARS and attachments:
        attachments.pop()
        request["contenido_de_archivos_omitido"] = True
    if len(serialize()) > MAX_AGENT_CONTEXT_CHARS:
        raise ValueError("El contexto actual excede el límite permitido para el modelo.")
    context_omitted = (
        history_omitted
        or panel_omitted
        or request["contenido_de_archivos_omitido"]
    )
    return serialize(), context_omitted
