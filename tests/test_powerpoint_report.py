from io import BytesIO

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from multi_agent_framework.powerpoint_report import (
    build_presentation,
    validate_presentation_plan,
)


def test_presentation_contains_agent_slides_evidence_chart_and_warning():
    plan = {
        "title": "Resumen de cartera",
        "slides": [
            {"title": "Indicadores", "bullets": ["La tasa reportada es 10%."]},
            {"title": "Alcance", "bullets": ["El resultado corresponde a MOB 6."]},
        ],
    }
    chart = {
        "kind": "line",
        "data": [
            {"MOB": 0, "Cosecha": "202401", "Morosidad": 8.0},
            {"MOB": 1, "Cosecha": "202401", "Morosidad": 10.0},
            {"MOB": 0, "Cosecha": "202402", "Morosidad": 7.0},
        ],
        "x": "MOB",
        "y": "Morosidad",
        "color": "Cosecha",
        "alt": "Morosidad por MOB y cosecha",
    }
    data = build_presentation(plan, chart)
    presentation = Presentation(BytesIO(data))

    assert len(presentation.slides) == 4
    slide_text = "\n".join(
        shape.text for slide in presentation.slides
        for shape in slide.shapes if shape.has_text_frame
    )
    assert "La tasa reportada es 10%." in slide_text
    assert "Trazabilidad" not in slide_text
    assert "NO VERIFICADO" not in slide_text
    assert "prueba" not in slide_text.casefold()
    assert all(
        any(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in slide.shapes)
        for slide in presentation.slides
    )
    assert any(shape.has_chart for shape in presentation.slides[3].shapes)


def test_presentation_plan_rejects_missing_content_slides():
    try:
        validate_presentation_plan({"title": "Vacía", "slides": []})
    except ValueError as error:
        assert "entre 2 y 6" in str(error)
    else:
        raise AssertionError("A presentation without content slides must be rejected")


if __name__ == "__main__":
    test_presentation_contains_agent_slides_evidence_chart_and_warning()
    test_presentation_plan_rejects_missing_content_slides()
    print("PowerPoint report tests passed.")
