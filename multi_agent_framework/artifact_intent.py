"""Recognize explicit file-generation requests as a fallback to model routing."""

from __future__ import annotations

import re
import unicodedata


_ACTION = re.compile(
    r"\b(?:crea(?:r)?|genera(?:r)?|prepara(?:r)?|elabora(?:r)?|"
    r"arma(?:r)?|haz(?:me)?|haces|hacer|exporta(?:r)?|descarga(?:r)?|"
    r"dame|quiero|necesito|requiero|solicito|quisiera|"
    r"create|generate|prepare|make|export|download)\b"
)
_NEGATION = re.compile(
    r"\b(?:no|sin|evita|cancela|cancelar|omit(?:e|ir)?)\b[^.!?;,\n]{0,60}$"
)
_FORMAT_PATTERNS = {
    "pptx": re.compile(r"\b(?:pptx|ppt|powerpoint|presentacion(?:es)?)\b"),
    "xlsx": re.compile(
        r"\b(?:xlsx|excel|hoja de calculo|archivo con graficos|"
        r"archivo con graficas|spreadsheet)\b"
    ),
    "csv": re.compile(r"\bcsv\b"),
    "pdf": re.compile(r"\bpdf\b"),
}
_REPORT = re.compile(r"\b(?:reporte(?:s)?|informe(?:s)?|report)\b")


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(
        character for character in decomposed
        if not unicodedata.combining(character)
    )


def _has_positive_match(text: str, pattern: re.Pattern[str]) -> bool:
    for match in pattern.finditer(text):
        prefix = text[max(0, match.start() - 60):match.start()]
        if not _NEGATION.search(prefix):
            return True
    return False


def requested_artifact_type(request: str) -> str | None:
    """Return a file type only when the request explicitly asks to create one."""
    if not isinstance(request, str):
        return None
    text = _normalize(request)
    if not _ACTION.search(text):
        return None

    for artifact_type in ("pptx", "xlsx", "csv", "pdf"):
        if _has_positive_match(text, _FORMAT_PATTERNS[artifact_type]):
            return artifact_type
    if _has_positive_match(text, _REPORT):
        return "pdf"
    return None
