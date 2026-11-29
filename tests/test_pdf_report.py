from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.graphics.shapes import Circle, Line

from multi_agent_framework.pdf_report import _chart_drawing, build_pdf_report


def test_pdf_contains_question_and_answer_without_tool_trace():
    pdf = build_pdf_report(
        "¿Cuentas de la cosecha 202401?",
        "No hay resultados <verificados>.",
    )
    reader = PdfReader(BytesIO(pdf), strict=True)
    text = "\n".join(page.extract_text() for page in reader.pages)

    assert "¿Cuentas de la cosecha 202401?" in text
    assert "No hay resultados <verificados>." in text
    assert "Trazabilidad" not in text
    assert "NO VERIFICADO" not in text
    assert "prueba" not in text.casefold()
    xobjects = reader.pages[0]["/Resources"].get("/XObject")
    assert xobjects and any(
        reference.get_object().get("/Subtype") == "/Image"
        for reference in xobjects.values()
    )


def test_unsupported_character_is_reported():
    try:
        build_pdf_report("📊", "Respuesta")
    except ValueError as error:
        assert "U+1F4CA" in str(error)
    else:
        raise AssertionError("Unsupported characters must not disappear silently")


def test_report_includes_sections_chart_and_evidence_based_actions():
    chart = {
        "kind": "line",
        "x": "MOB",
        "y": "Tasa de morosidad (monto)",
        "color": "Cosecha",
        "data": [
            {"MOB": 0, "Cosecha": "202401", "Tasa de morosidad (monto)": 0.0},
            {"MOB": 1, "Cosecha": "202401", "Tasa de morosidad (monto)": 0.62},
            {"MOB": 2, "Cosecha": "202401", "Tasa de morosidad (monto)": 1.97},
        ],
    }
    pdf = build_pdf_report(
        "Evolución de la cosecha 202401 en MOB 0, 1 y 2",
        "### Hallazgos\nLa tasa pasó de **0%** a **1.97%**.\n"
        "### Acciones sugeridas\n- Revisar la evolución en MOB 2.",
        chart=chart,
        warnings=["La validación es parcial."],
    )
    reader = PdfReader(BytesIO(pdf), strict=True)
    text = "\n".join(page.extract_text() for page in reader.pages)
    for expected in (
        "Alcance de la consulta", "Hallazgos", "Acciones sugeridas",
        "Revisar la evolución en MOB 2.", "Visualización", "Tasa de morosidad (monto)",
        "202401", "0.62", "1.97", "La validación es parcial.",
    ):
        assert expected in text
    assert "**" not in text
    assert "###" not in text
    assert any(b" c" in page.get_contents().get_data() for page in reader.pages)


def test_report_discloses_missing_chart_and_actions_without_inventing_them():
    pdf = build_pdf_report("Tasa de morosidad", "La tasa fue 10%.")
    text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    assert "No hay datos compatibles para una gráfica." in text
    assert "No se proporcionaron acciones específicas" in text


def test_line_chart_respects_numeric_spacing_and_does_not_connect_missing_mobs():
    drawing = _chart_drawing(
        "line", ["0", "1", "3"], {"202401": {"0": 0.0, "1": 1.0, "3": 3.0}},
        {"0": 0.0, "1": 1.0, "3": 3.0}, True,
    )
    points = [shape for shape in drawing.contents if isinstance(shape, Circle)]
    assert len(points) == 3
    assert points[1].cx - points[0].cx == pytest.approx((points[2].cx - points[0].cx) / 3)
    series_lines = [
        shape for shape in drawing.contents
        if isinstance(shape, Line) and shape.strokeWidth == 1.5
    ]
    assert len(series_lines) == 1


def test_pdf_keeps_chart_warning_and_rejects_nonfinite_values():
    chart = {
        "kind": "bar", "x": "Producto", "y": "Tasa", "warning": "Filtros incompatibles.",
        "data": [{"Producto": "A", "Tasa": 1.5}],
    }
    pdf = build_pdf_report("Compara productos", "Resultado.", chart=chart)
    text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    assert "Filtros incompatibles." in text
    chart["data"][0]["Tasa"] = float("nan")
    with pytest.raises(ValueError, match="numérico"):
        build_pdf_report("Compara productos", "Resultado.", chart=chart)


if __name__ == "__main__":
    test_pdf_contains_question_and_answer_without_tool_trace()
    test_unsupported_character_is_reported()
    print("Draft PDF tests passed.")
