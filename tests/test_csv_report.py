import csv
from io import StringIO

from multi_agent_framework.csv_report import build_csv_report, rows_for_export
from multi_agent_framework.file_context import UploadedFileContext


def test_csv_exports_flattened_rows_and_prevents_formula_execution():
    rows = [{
        "product": "A",
        "metrics": {"rate": 0.1},
        "untrusted": " =HYPERLINK(\"https://example.invalid\",\"click\")",
        "numeric_text": "-10",
        "tabbed_formula": "\t@SUM(1,1)",
    }]
    data = build_csv_report(rows)
    exported = list(csv.DictReader(StringIO(data.decode("utf-8-sig"))))

    assert exported == [{
        "product": "A",
        "metrics": '{"rate": 0.1}',
        "untrusted": "' =HYPERLINK(\"https://example.invalid\",\"click\")",
        "numeric_text": "-10",
        "tabbed_formula": "'\t@SUM(1,1)",
    }]


def test_csv_export_uses_available_tabular_data_and_rejects_empty_data():
    uploaded = UploadedFileContext(
        "data.csv",
        "digest",
        '{"columnas":["name"],"filas":[{"name":"A"}]}',
        ["name"],
        [{"name": "A"}],
        False,
    )
    rows = rows_for_export([], [uploaded], None)
    data = build_csv_report(rows)
    assert b"name\r\nA" in data

    try:
        build_csv_report([])
    except ValueError as error:
        assert "No hay filas" in str(error)
    else:
        raise AssertionError("An empty dataset must not create an empty report")


if __name__ == "__main__":
    test_csv_exports_flattened_rows_and_prevents_formula_execution()
    test_csv_export_uses_available_tabular_data_and_rejects_empty_data()
    print("CSV report tests passed.")
