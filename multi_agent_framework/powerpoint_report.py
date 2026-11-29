"""Generate PowerPoint presentations from agent-authored slide plans."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.presentation import Presentation as PresentationDocument
from pptx.util import Inches, Pt

from .brand_assets import banamex_logo_png


NAVY = RGBColor(11, 32, 48)
RED = RGBColor(230, 0, 60)
WHITE = RGBColor(255, 255, 255)
MAX_CONTENT_SLIDES = 6
MAX_BULLETS = 5
MAX_TEXT_CHARS = 240


def validate_presentation_plan(plan: Any) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise ValueError("El agente no devolvió un plan de presentación válido.")
    title = plan.get("title")
    slides = plan.get("slides")
    if not isinstance(title, str) or not title.strip() or len(title) > 120:
        raise ValueError("El título de la presentación no es válido.")
    if not isinstance(slides, list) or not 2 <= len(slides) <= MAX_CONTENT_SLIDES:
        raise ValueError("El plan debe contener entre 2 y 6 diapositivas de contenido.")

    validated_slides = []
    for slide in slides:
        if not isinstance(slide, dict):
            raise ValueError("Una diapositiva del plan no tiene el formato esperado.")
        slide_title = slide.get("title")
        bullets = slide.get("bullets")
        if not isinstance(slide_title, str) or not slide_title.strip() or len(slide_title) > 100:
            raise ValueError("El título de una diapositiva no es válido.")
        if not isinstance(bullets, list) or not 1 <= len(bullets) <= MAX_BULLETS:
            raise ValueError("Cada diapositiva debe tener entre 1 y 5 puntos.")
        if any(
            not isinstance(bullet, str) or not bullet.strip() or len(bullet) > MAX_TEXT_CHARS
            for bullet in bullets
        ):
            raise ValueError("Un punto de la presentación está vacío o es demasiado largo.")
        validated_slides.append({
            "title": slide_title.strip(),
            "bullets": [bullet.strip() for bullet in bullets],
        })
    return {"title": title.strip(), "slides": validated_slides}


def _add_text(slide, text: str, left, top, width, height, *, size: int, color, bold=False):
    shape = slide.shapes.add_textbox(left, top, width, height)
    paragraph = shape.text_frame.paragraphs[0]
    paragraph.text = text
    paragraph.font.name = "Arial"
    paragraph.font.size = Pt(size)
    paragraph.font.bold = bold
    paragraph.font.color.rgb = color
    return shape


def _add_title_slide(presentation: PresentationDocument, title: str) -> None:
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = NAVY
    bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.16), Inches(7.5)
    )
    bar.fill.solid()
    bar.fill.fore_color.rgb = RED
    logo_plate = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.75), Inches(0.65), Inches(3.25), Inches(0.9)
    )
    logo_plate.fill.solid()
    logo_plate.fill.fore_color.rgb = WHITE
    logo_plate.line.fill.background()
    slide.shapes.add_picture(
        BytesIO(banamex_logo_png()),
        Inches(0.88),
        Inches(0.82),
        width=Inches(2.99),
    )
    _add_text(
        slide, "ObsAgent",
        Inches(0.9), Inches(1.7), Inches(10.8), Inches(0.4),
        size=18, color=WHITE, bold=True,
    )
    _add_text(
        slide, title, Inches(0.9), Inches(2.25), Inches(11.4), Inches(2.0),
        size=34, color=WHITE, bold=True,
    )


def _add_slide_logo(slide) -> None:
    slide.shapes.add_picture(
        BytesIO(banamex_logo_png()),
        Inches(11.55),
        Inches(7.0),
        width=Inches(1.5),
    )


def _add_content_slide(presentation: PresentationDocument, title: str, bullets: list[str]) -> None:
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = WHITE
    bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.12)
    )
    bar.fill.solid()
    bar.fill.fore_color.rgb = RED
    _add_text(
        slide, title, Inches(0.65), Inches(0.5), Inches(12), Inches(0.8),
        size=26, color=NAVY, bold=True,
    )
    box = slide.shapes.add_textbox(Inches(0.8), Inches(1.65), Inches(11.8), Inches(4.9))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = Inches(0.15)
    frame.margin_right = Inches(0.15)
    for index, bullet in enumerate(bullets):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = f"- {bullet}"
        paragraph.level = 0
        paragraph.font.name = "Arial"
        paragraph.font.size = Pt(22)
        paragraph.font.color.rgb = NAVY
        paragraph.space_after = Pt(18)
    _add_slide_logo(slide)


def _add_chart_slide(presentation: PresentationDocument, chart_spec: dict[str, Any]) -> None:
    kind = chart_spec.get("kind")
    rows = chart_spec.get("data")
    x_key = chart_spec.get("x")
    y_key = chart_spec.get("y")
    color_key = chart_spec.get("color")
    if (
        kind not in {"line", "bar"}
        or not isinstance(rows, list)
        or not rows
        or not isinstance(x_key, str)
        or not isinstance(y_key, str)
    ):
        raise ValueError("La gráfica disponible no tiene un formato compatible con PowerPoint.")

    categories: list[str] = []
    series_values: dict[str, dict[str, float]] = {}
    for row in rows:
        if not isinstance(row, dict) or x_key not in row:
            raise ValueError("Los datos de la gráfica están incompletos.")
        category = str(row[x_key])
        if category not in categories:
            categories.append(category)
        series_name = str(row.get(color_key, y_key)) if isinstance(color_key, str) else y_key
        value = row.get(y_key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("La gráfica contiene un valor que no es numérico.")
        series_values.setdefault(series_name, {})[category] = float(value)

    chart_data = CategoryChartData()
    chart_data.categories = categories
    for name, values in series_values.items():
        chart_data.add_series(name, [values.get(category) for category in categories])

    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = WHITE
    _add_text(
        slide, y_key, Inches(0.65), Inches(0.45), Inches(12), Inches(0.7),
        size=24, color=NAVY, bold=True,
    )
    chart_type = XL_CHART_TYPE.LINE_MARKERS if kind == "line" else XL_CHART_TYPE.COLUMN_CLUSTERED
    graphic = slide.shapes.add_chart(
        chart_type, Inches(0.8), Inches(1.35), Inches(11.8), Inches(5.3), chart_data
    )
    chart = graphic.chart
    chart.has_legend = len(series_values) > 1
    chart.category_axis.has_title = True
    chart.category_axis.axis_title.text_frame.text = x_key
    chart.value_axis.has_title = True
    chart.value_axis.axis_title.text_frame.text = y_key
    if "%" in y_key or "tasa" in y_key.casefold():
        chart.value_axis.tick_labels.number_format = '0.00"%"'
    _add_slide_logo(slide)


def build_presentation(
    plan: Any,
    chart: dict[str, Any] | None = None,
) -> bytes:
    """Render a PPTX from an agent plan and an available evidence chart."""
    validated = validate_presentation_plan(plan)
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)
    _add_title_slide(presentation, validated["title"])
    for slide in validated["slides"]:
        _add_content_slide(presentation, slide["title"], slide["bullets"])
    if chart is not None:
        _add_chart_slide(presentation, chart)

    buffer = BytesIO()
    presentation.save(buffer)
    data = buffer.getvalue()
    checked = Presentation(BytesIO(data))
    expected_slides = len(validated["slides"]) + 1 + (chart is not None)
    if len(checked.slides) != expected_slides:
        raise ValueError("No se pudo validar la presentación generada.")
    return data
