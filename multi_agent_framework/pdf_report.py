"""Generate local PDF reports from chat responses."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as ReportLabImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .brand_assets import banamex_logo_png


FONT_NAME = "ObsAgentVera"
if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(
        TTFont(FONT_NAME, str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"))
    )


def build_pdf_report(question: str, answer: str) -> bytes:
    sections = [
        ("Pregunta", question),
        ("Respuesta del agente", answer),
    ]
    font = pdfmetrics.getFont(FONT_NAME)
    supported = font.face.charWidths
    for text in [content for _, content in sections]:
        unsupported = sorted({
            char for char in text
            if char not in "\n\r\t" and ord(char) not in supported
        })
        if unsupported:
            raise ValueError(
                "El PDF no admite estos caracteres: "
                + ", ".join(f"U+{ord(char):04X}" for char in unsupported)
            )

    heading = ParagraphStyle(
        "heading", fontName=FONT_NAME, fontSize=13, leading=17,
        textColor=colors.HexColor("#0B2030"), spaceAfter=6,
    )
    body = ParagraphStyle(
        "body", fontName=FONT_NAME, fontSize=9, leading=13,
        alignment=TA_LEFT, wordWrap="CJK",
    )
    logo = ReportLabImage(BytesIO(banamex_logo_png()))
    logo.drawWidth = 55 * mm
    logo.drawHeight = logo.drawWidth * logo.imageHeight / logo.imageWidth
    story = [logo, Spacer(1, 3 * mm), Paragraph("ObsAgent - reporte", heading)]
    for title, text in sections:
        story.append(Paragraph(escape(title), heading))
        for line in text.splitlines() or [""]:
            story.append(Paragraph(escape(line) or "&#160;", body))
        story.append(Spacer(1, 4 * mm))

    buffer = BytesIO()
    SimpleDocTemplate(buffer, title="ObsAgent - reporte").build(story)
    data = buffer.getvalue()
    if not PdfReader(BytesIO(data), strict=True).pages:
        raise ValueError("No se pudo validar el PDF generado.")
    return data
