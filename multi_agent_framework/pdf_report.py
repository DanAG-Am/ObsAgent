"""Generate local PDF reports from chat responses and chart evidence."""

from __future__ import annotations

import colorsys
import math
import re
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import reportlab
from pypdf import PdfReader
from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as ReportLabImage
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .brand_assets import banamex_logo_png


FONT_NAME = "ObsAgentVera"
BOLD_FONT = "ObsAgentVeraBold"
if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
    font_dir = Path(reportlab.__file__).parent / "fonts"
    pdfmetrics.registerFont(TTFont(FONT_NAME, str(font_dir / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD_FONT, str(font_dir / "VeraBd.ttf")))
    pdfmetrics.registerFontFamily(FONT_NAME, normal=FONT_NAME, bold=BOLD_FONT)

NAVY = colors.HexColor("#0B2030")
RED = colors.HexColor("#CF243A")
PALETTE = [colors.HexColor(color) for color in (
    "#0075A8", "#CF243A", "#50894B", "#8A5EAA", "#B8751F", "#417D82",
)]


def _series_color(index: int, count: int) -> colors.Color:
    if count <= len(PALETTE):
        return PALETTE[index]
    return colors.Color(*colorsys.hsv_to_rgb(index / count, 0.7, 0.7))


def _validate_text(text: str) -> None:
    supported = pdfmetrics.getFont(FONT_NAME).face.charWidths
    unsupported = sorted({
        char for char in text
        if char not in "\n\r\t" and ord(char) not in supported
    })
    if unsupported:
        raise ValueError(
            "El PDF no admite estos caracteres: "
            + ", ".join(f"U+{ord(char):04X}" for char in unsupported)
        )


def _inline(text: str) -> str:
    safe = escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)


def _split_actions(answer: str) -> tuple[list[str], list[str]]:
    main: list[str] = []
    actions: list[str] = []
    in_actions = False
    for line in answer.splitlines():
        stripped = line.strip()
        heading = re.fullmatch(r"(?:#{1,6}\s+(.+?)|\*\*(.+?)\*\*:?)", stripped)
        if heading:
            title = (heading.group(1) or heading.group(2)).strip().rstrip(":")
            in_actions = bool(re.match(r"acciones\b", title, re.IGNORECASE))
            if in_actions:
                continue
        (actions if in_actions else main).append(line)
    return main, actions


def _text_flowables(lines: list[str], body: ParagraphStyle, subheading: ParagraphStyle) -> list:
    flowables: list = []
    for line in lines:
        line = line.strip()
        if not line:
            flowables.append(Spacer(1, 3 * mm))
            continue
        heading = re.fullmatch(r"(?:#{1,6}\s+(.+?)|\*\*(.+?)\*\*:?)", line)
        if heading:
            flowables.append(Paragraph(_inline(heading.group(1) or heading.group(2)), subheading))
            continue
        bullet = re.match(r"^(?:[-*]\s+|\d+[.)]\s+)(.+)", line)
        if bullet:
            flowables.append(Paragraph(_inline(bullet.group(1)), body, bulletText="-"))
        else:
            flowables.append(Paragraph(_inline(line), body))
    return flowables


def _chart_data(chart: dict[str, Any]) -> tuple[str, str, str | None, list[str], dict[str, dict[str, float]], dict[str, float]]:
    kind, rows, x_key, y_key, color_key = (
        chart.get("kind"), chart.get("data"), chart.get("x"),
        chart.get("y"), chart.get("color"),
    )
    if (
        kind not in {"line", "bar"} or not isinstance(rows, list) or not rows
        or not isinstance(x_key, str) or not isinstance(y_key, str)
        or (color_key is not None and not isinstance(color_key, str))
    ):
        raise ValueError("La gráfica no contiene datos compatibles con el PDF.")
    categories: list[str] = []
    values: dict[str, dict[str, float]] = {}
    numeric_categories: dict[str, float] = {}
    for row in rows:
        if (
            not isinstance(row, dict) or row.get(x_key) is None
            or (color_key is not None and row.get(color_key) is None)
        ):
            raise ValueError("La gráfica contiene categorías o series incompletas.")
        raw_category = row[x_key]
        category = str(raw_category)
        name = str(row[color_key]) if color_key else y_key
        value = row.get(y_key)
        if (
            isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("La gráfica contiene un valor numérico no compatible.")
        for text in (category, name, x_key, y_key):
            _validate_text(text)
        if category not in categories:
            categories.append(category)
        if isinstance(raw_category, (int, float)) and not isinstance(raw_category, bool):
            if not math.isfinite(raw_category):
                raise ValueError("La gráfica contiene una categoría numérica no compatible.")
            numeric_categories[category] = float(raw_category)
        series = values.setdefault(name, {})
        if category in series:
            raise ValueError("La gráfica contiene valores repetidos para la misma categoría y serie.")
        series[category] = float(value)
    if len(numeric_categories) == len(categories) and kind == "line":
        categories.sort(key=numeric_categories.__getitem__)
    numeric = numeric_categories if len(numeric_categories) == len(categories) else {}
    return x_key, y_key, color_key, categories, values, numeric


def _chart_drawing(
    kind: str, categories: list[str], series: dict[str, dict[str, float]],
    numeric_categories: dict[str, float], is_mob: bool,
) -> Drawing:
    drawing = Drawing(500, 220)
    left, bottom, width, height = 60.0, 40.0, 420.0, 155.0
    all_values = [value for points in series.values() for value in points.values()]
    low, high = min(0.0, min(all_values)), max(0.0, max(all_values))
    if low == high:
        high = low + 1
    span = high - low
    if not math.isfinite(span) or span <= 0:
        raise ValueError("El rango de valores de la gráfica no es compatible con el PDF.")
    for index in range(5):
        y = bottom + height * index / 4
        drawing.add(Line(left, y, left + width, y, strokeColor=colors.HexColor("#DFE6E9")))
        drawing.add(String(left - 6, y - 3, f"{low + span * index / 4:.4g}",
                           fontName=FONT_NAME, fontSize=7, textAnchor="end", fillColor=NAVY))
    drawing.add(Line(left, bottom, left, bottom + height, strokeColor=NAVY))
    baseline = bottom + (-low / span) * height
    drawing.add(Line(left, baseline, left + width, baseline, strokeColor=NAVY))
    step = width / max(len(categories), 1)
    if kind == "line" and len(numeric_categories) > 1:
        min_x, max_x = min(numeric_categories.values()), max(numeric_categories.values())
        if not math.isfinite(max_x - min_x) or max_x == min_x:
            raise ValueError("El rango de categorías de la gráfica no es compatible con el PDF.")
        positions = {
            category: left + 10 + (numeric_categories[category] - min_x) / (max_x - min_x) * (width - 20)
            for category in categories
        }
    else:
        positions = {
            category: left + step * (index + 0.5)
            for index, category in enumerate(categories)
        }
    tick_every = max(1, math.ceil(len(categories) / 8))
    for index, category in enumerate(categories):
        if index % tick_every == 0 or index == len(categories) - 1:
            label = category if len(category) <= 14 else category[:11] + "..."
            drawing.add(String(positions[category], 22, label,
                               fontName=FONT_NAME, fontSize=7, textAnchor="middle", fillColor=NAVY))
    for series_index, points in enumerate(series.values()):
        color = _series_color(series_index, len(series))
        previous: tuple[float, float] | None = None
        previous_category: str | None = None
        for index, category in enumerate(categories):
            if category not in points:
                previous = None
                previous_category = None
                continue
            y = bottom + (points[category] - low) / span * height
            x = positions[category]
            if kind == "line":
                if (
                    previous is not None
                    and not (
                        is_mob and numeric_categories and previous_category is not None
                        and numeric_categories[category] - numeric_categories[previous_category] > 1
                    )
                ):
                    drawing.add(Line(*previous, x, y, strokeColor=color, strokeWidth=1.5))
                drawing.add(Circle(x, y, 2.7, fillColor=color, strokeColor=color))
                previous = (x, y)
                previous_category = category
            else:
                bar_width = step * 0.75 / len(series)
                x += (series_index - (len(series) - 1) / 2) * bar_width
                drawing.add(Rect(x - bar_width / 2, min(y, baseline), bar_width,
                                 abs(y - baseline), fillColor=color, strokeColor=color))
    return drawing


def _page_decoration(canvas: Any, doc: Any) -> None:
    canvas.saveState()
    canvas.setFillColor(RED)
    canvas.rect(0, doc.pagesize[1] - 5, doc.pagesize[0], 5, fill=1, stroke=0)
    canvas.setFont(FONT_NAME, 8)
    canvas.setFillColor(colors.HexColor("#667884"))
    canvas.drawString(doc.leftMargin, 22, "ObsAgent | Reporte de análisis")
    canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 22, str(doc.page))
    canvas.restoreState()


def build_pdf_report(
    question: str,
    answer: str,
    chart: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
) -> bytes:
    """Render a report using only the supplied narrative, chart and notices."""
    for text in [question, answer, *(warnings or [])]:
        _validate_text(text)
    body = ParagraphStyle(
        "body", fontName=FONT_NAME, fontSize=9, leading=14,
        textColor=NAVY, spaceAfter=4, wordWrap="CJK",
    )
    title = ParagraphStyle(
        "title", parent=body, fontName=BOLD_FONT, fontSize=21,
        leading=27, spaceBefore=9, spaceAfter=15,
    )
    heading = ParagraphStyle(
        "heading", parent=body, fontName=BOLD_FONT, fontSize=13,
        leading=18, textColor=NAVY, spaceBefore=10, spaceAfter=6, keepWithNext=True,
    )
    subheading = ParagraphStyle(
        "subheading", parent=body, fontName=BOLD_FONT, fontSize=10,
        leading=14, spaceBefore=5, keepWithNext=True,
    )
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=11)
    logo = ReportLabImage(BytesIO(banamex_logo_png()))
    logo.drawWidth = 45 * mm
    logo.drawHeight = logo.drawWidth * logo.imageHeight / logo.imageWidth
    story: list = [
        logo, Paragraph("Reporte de análisis", title),
        Paragraph("Alcance de la consulta", heading),
        *_text_flowables(question.splitlines(), body, subheading),
        Paragraph("Resumen y hallazgos", heading),
    ]
    main, actions = _split_actions(answer)
    story.extend(_text_flowables(main, body, subheading))
    story.append(Paragraph("Visualización", heading))
    data_table = None
    if chart is None:
        story.append(Paragraph("No hay datos compatibles para una gráfica.", body))
    else:
        x_key, y_key, color_key, categories, series, numeric_categories = _chart_data(chart)
        unit = chart.get("unit")
        if unit is not None and not isinstance(unit, str):
            raise ValueError("La unidad de la gráfica no es compatible con el PDF.")
        if unit:
            _validate_text(unit)
        chart_title = f"{y_key} por {x_key}" + (f" ({unit})" if unit else "")
        story.append(Paragraph(_inline(chart_title), subheading))
        story.append(_chart_drawing(chart["kind"], categories, series, numeric_categories, x_key == "MOB"))
        if len(series) > 1:
            for index, name in enumerate(series):
                color = _series_color(index, len(series)).hexval()
                story.append(Paragraph(f'<font color="{color}">---</font> {_inline(name)}', small))
        story.append(Paragraph(
            "Las etiquetas abreviadas y los puntos observados se detallan en la tabla.",
            small,
        ))
        headers = [x_key, *([color_key] if color_key else []), y_key + (f" ({unit})" if unit else "")]
        rows: list[list[Any]] = [[Paragraph(_inline(header), subheading) for header in headers]]
        for category in categories:
            for name, points in series.items():
                if category in points:
                    cells = [category, *([name] if color_key else []), str(points[category])]
                    rows.append([Paragraph(_inline(cell), small) for cell in cells])
        data_table = LongTable(rows, colWidths=[500 / len(headers)] * len(headers), repeatRows=1)
        data_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAF1F4")),
            ("LINEBELOW", (0, 0), (-1, 0), 0.5, NAVY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7FAFB")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
    story.append(Paragraph("Acciones sugeridas", heading))
    if any(line.strip() for line in actions):
        story.extend(_text_flowables(actions, body, subheading))
    else:
        story.append(Paragraph("No se proporcionaron acciones específicas basadas en estos resultados.", body))
    report_warnings = list(warnings or [])
    if chart and isinstance(chart.get("warning"), str) and chart["warning"] not in report_warnings:
        _validate_text(chart["warning"])
        report_warnings.append(chart["warning"])
    story.append(Paragraph("Alcance y limitaciones", heading))
    story.append(Paragraph(
        "La respuesta puede contener interpretaciones del agente; las comprobaciones "
        "disponibles son parciales y no verifican toda la narrativa.", body,
    ))
    for warning in report_warnings:
        story.append(Paragraph(_inline(warning), body, bulletText="-"))
    if data_table is not None:
        story.extend([Paragraph("Datos de la gráfica", heading), data_table])
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, title="ObsAgent - reporte", leftMargin=45, rightMargin=45,
                            topMargin=35, bottomMargin=40)
    doc.build(story, onFirstPage=_page_decoration, onLaterPages=_page_decoration)
    data = buffer.getvalue()
    if not PdfReader(BytesIO(data), strict=True).pages:
        raise ValueError("No se pudo validar el PDF generado.")
    return data
