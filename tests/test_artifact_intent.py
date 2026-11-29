from multi_agent_framework.artifact_intent import requested_artifact_type, requests_csv_export


def test_explicit_artifact_requests_map_to_supported_formats():
    assert requested_artifact_type("Elabora una presentación PowerPoint de cuatro diapositivas") == "pptx"
    assert requested_artifact_type("Prepara un reporte de morosidad") == "pdf"
    assert requested_artifact_type("Crea un archivo con gráficos") == "xlsx"
    assert requested_artifact_type("Exporta los resultados a CSV") is None
    assert requested_artifact_type("Create a PDF report") == "pdf"


def test_artifact_request_ignores_negated_or_informational_mentions():
    assert requested_artifact_type("No generes un PPTX; solo responde con cifras") is None
    assert requested_artifact_type("¿Qué es una presentación PowerPoint?") is None


def test_csv_export_is_not_an_artifact_option():
    assert requests_csv_export("Exporta los resultados a CSV")
    assert not requests_csv_export("Genera Excel, no CSV")
    assert requested_artifact_type("Generar un CSV y un Excel con estos datos") == "xlsx"
