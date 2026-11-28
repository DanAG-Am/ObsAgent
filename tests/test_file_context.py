from io import BytesIO

from openpyxl import Workbook

from multi_agent_framework.file_context import (
    MAX_FILE_CONTEXT_CHARS,
    MAX_UPLOAD_FILE_BYTES,
    extract_uploaded_file,
)
from multi_agent_framework.pdf_report import build_pdf_report


def test_extracts_csv_rows_and_columns_in_memory():
    context = extract_uploaded_file(
        "portfolio.csv",
        b"vintage,accounts\n202401,10\n202402,20\n",
    )

    assert context.columns == ["vintage", "accounts"]
    assert context.rows == [
        {"vintage": "202401", "accounts": "10"},
        {"vintage": "202402", "accounts": "20"},
    ]
    assert '"columnas": ["vintage", "accounts"]' in context.content
    assert context.digest


def test_extracts_xlsx_rows_and_pdf_text():
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Summary"
    sheet.append(["Metric", "Value"])
    sheet.append(["Accounts", 10])
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()

    excel = extract_uploaded_file("summary.xlsx", buffer.getvalue())
    pdf = extract_uploaded_file(
        "summary.pdf",
        build_pdf_report("Portfolio summary", "Accounts: 10"),
    )

    assert excel.columns == ["Summary.Metric", "Summary.Value"]
    assert excel.rows == [{"Summary.Metric": "Accounts", "Summary.Value": 10}]
    assert "Portfolio summary" in pdf.content
    assert "Accounts: 10" in pdf.content


def test_rejects_unsupported_and_oversized_files_and_bounds_text():
    try:
        extract_uploaded_file("image.png", b"image")
    except ValueError as error:
        assert "Formato no compatible" in str(error)
    else:
        raise AssertionError("Unsupported file formats must be rejected")

    try:
        extract_uploaded_file("large.txt", b"x" * (MAX_UPLOAD_FILE_BYTES + 1))
    except ValueError as error:
        assert "10 MB" in str(error)
    else:
        raise AssertionError("Files above the size limit must be rejected")

    text = extract_uploaded_file("notes.txt", b"x" * (MAX_FILE_CONTEXT_CHARS + 50))
    assert text.truncated is True
    assert len(text.content) <= MAX_FILE_CONTEXT_CHARS
    assert "Se omitió contenido" in text.content


if __name__ == "__main__":
    test_extracts_csv_rows_and_columns_in_memory()
    test_extracts_xlsx_rows_and_pdf_text()
    test_rejects_unsupported_and_oversized_files_and_bounds_text()
    print("Uploaded file context tests passed.")
