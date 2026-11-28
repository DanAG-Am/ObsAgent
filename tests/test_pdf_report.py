from io import BytesIO

from pypdf import PdfReader

from multi_agent_framework.pdf_report import build_pdf_report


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


if __name__ == "__main__":
    test_pdf_contains_question_and_answer_without_tool_trace()
    test_unsupported_character_is_reported()
    print("Draft PDF tests passed.")
