from pathlib import Path
import asyncio
import hashlib
from io import BytesIO
import json
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

import pytest
import requests
import streamlit as st
import pandas as pd
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest

from fraud_detection.cohort.preprocessing import FEATURES, TARGET
from multi_agent_framework.query_service import QueryService
from multi_agent_framework.agentlib import ollama
from multi_agent_framework.skill_guides import SKILL_FILES, available_skill_guides


def _request_payload(query_call):
    return json.loads(query_call.args[0])


def test_database_path_is_not_exposed_in_sidebar():
    with (
        patch.dict("os.environ", {"OBSAGENT_CHROMA_PATH": "/private/portfolio"}),
        patch.object(QueryService, "__init__", autospec=True, return_value=None) as init,
        patch.object(QueryService, "available_tools", return_value=[]),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()

    assert not app.exception
    assert not any("ChromaDB" in text_input.label for text_input in app.text_input)
    init.assert_called_once()
    assert init.call_args.args[1] == "/private/portfolio"


def test_database_path_is_not_exposed_in_connection_errors():
    path = "/private/portfolio"
    with (
        patch.dict("os.environ", {"OBSAGENT_CHROMA_PATH": path}),
        patch.object(QueryService, "__init__", side_effect=RuntimeError(f"Error en {path}")),
    ):
        app = AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "streamlit_app.py"),
            default_timeout=30,
        ).run()

    assert not app.exception
    assert len(app.error) == 1
    assert path not in app.error[0].value
    assert "Error en" in app.error[0].value


def test_capabilities_link_to_tool_documentation_and_available_guides():
    tools = [
        {"name": name, "description": "Descripción"}
        for name in (
            "portfolio_kpis", "cohort_curve", "kpis_by_dimension",
            "vintage_comparison", "segment_ranking", "anomaly_candidates",
            "predecir_morosidad", "validar_csv_local", "consultar_diccionario",
            "consultar_skill",
        )
    ]
    root = Path(__file__).resolve().parents[1]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=tools),
    ):
        app = AppTest.from_file(str(root / "streamlit_app.py"), default_timeout=30).run()
        app.button(key="home_capabilities").click().run()

    assert not app.exception
    assert all(expander.label != "Configuración de conexión" for expander in app.expander)
    readme = (root / "README.md").read_text(encoding="utf-8")
    for tool in tools:
        name = tool["name"]
        assert f"`{name}`" in readme
        assert any(
            f"/README.md#agent-responsibilities:~:text={name})" in item.value
            for item in app.markdown
        )
    for guide in available_skill_guides():
        if guide["status"] != "missing":
            path = SKILL_FILES[guide["name"]]
            assert (root / "SKILLS" / path).is_file()
            assert any(f"/SKILLS/{path})" in item.value for item in app.caption)


def test_conversation_history_is_scrollable_with_input_outside_it():
    result = {"final_answer": "Respuesta de prueba.", "research_findings": {"tool_results": []}}
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(st, "container", wraps=st.container) as container,
    ):
        app = AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "streamlit_app.py"),
            default_timeout=30,
        ).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Hola").run()
        app.chat_input[0].set_value("Otra pregunta").run()

    assert not app.exception
    assert any(call.kwargs.get("height") == 400 for call in container.call_args_list)
    assert [message.name for message in app.chat_message] == [
        "user", "assistant", "user", "assistant",
    ]
    assert len(app.chat_input) == 1


def test_dashboard_uses_available_filters_and_reuses_cohort_data():
    rows = [
        {
            "vintage": 202401,
            "mob": 0,
            "measures": {"accounts": 10, "enrolled_amount": 100, "net_chargeoff_amount": 10},
            "metrics": {"delinquency_rate_amount": None, "net_chargeoff_rate": 0.1},
            "row_count": 1,
        },
        {
            "vintage": 202401,
            "mob": 1,
            "measures": {"accounts": 15, "enrolled_amount": 100, "net_chargeoff_amount": 20},
            "metrics": {"delinquency_rate_amount": None, "net_chargeoff_rate": 0.2},
            "row_count": 1,
        },
        {
            "vintage": 202402,
            "mob": 2,
            "measures": {"accounts": 20, "enrolled_amount": 400, "net_chargeoff_amount": 20},
            "metrics": {"delinquency_rate_amount": None, "net_chargeoff_rate": 0.05},
            "row_count": 1,
        },
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(
            QueryService, "get_dashboard_snapshot", new_callable=AsyncMock,
            return_value={
                "cohorts": rows,
                "dimensions": {"product": ["A"], "channel": ["Web"], "strategy": ["S"]},
            },
        ) as load,
        patch.object(st, "altair_chart", wraps=st.altair_chart) as chart,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        assert any('<header class="obs-hero">' in item.value for item in app.markdown)
        assert all("cómo se obtuvo" not in caption.value.casefold() for caption in app.caption)
        app.button(key="home_dashboard").click().run()
        assert not app.exception
        assert not any('<header class="obs-hero">' in item.value for item in app.markdown)
        assert app.selectbox(key="dashboard_vintage").options == ["Todas", "202401", "202402"]
        assert app.selectbox(key="dashboard_mob").options == ["Todos", "0", "1", "2"]
        app.selectbox(key="dashboard_vintage").select(202401).run()
        assert app.selectbox(key="dashboard_mob").options == ["Todos", "0", "1"]
        app.selectbox(key="dashboard_mob").select(0).run()
        assert not app.exception
        assert any(metric.value == "10" for metric in app.metric)
        app.selectbox(key="dashboard_metric").select("net_chargeoff_rate").run()
        assert not app.exception
        assert any(metric.value == "10.00%" for metric in app.metric)
        indicator_chart, accounts_chart = [call.args[0] for call in chart.call_args_list[-2:]]
        expected = [
            {"MOB": 0, "Cosecha": "202401", "Indicador": 10.0, "Cuentas": 10},
            {"MOB": 1, "Cosecha": "202401", "Indicador": 20.0, "Cuentas": 15},
        ]
        assert indicator_chart.data.values == expected
        assert accounts_chart.data.values == expected
        workbook = load_workbook(BytesIO(download.call_args.kwargs["data"]), data_only=False)
        assert workbook.sheetnames == ["Resumen", "Evolución", "Clasificación", "Gráficas"]
        assert workbook.active.title == "Gráficas"
        assert len(workbook["Gráficas"]._charts) == 3
        assert workbook["Resumen"]["B2"].value == 202401
        assert workbook["Resumen"]["B3"].value == 0
        assert workbook["Resumen"]["B4"].value == 0.1
        assert workbook["Evolución"].max_row == 3
        assert workbook["Clasificación"].max_row == 3
        workbook.close()
        load.assert_awaited_once()


def test_chat_navigation_summarizes_tool_errors_without_details():
    result = {
        "final_answer": "No hay resultados válidos.",
        "research_findings": {
            "tool_results": [
                {
                    "tool": "portfolio_kpis",
                    "arguments": {"filters": {"vintage": 2024}},
                    "result": {"error": "Filtro no válido"},
                }
            ]
        },
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result) as query,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        assert not app.exception
        assert app.session_state["obsagent_tabs"] == "Inicio"
        app.button(key="home_chat").click().run()
        assert not app.exception
        assert app.session_state["obsagent_tabs"] == "Conversar con ObsAgent"
        chat_questions = next(
            pill for pill in app.pills
            if pill.key.startswith("suggested_questions_")
        )
        assert len(chat_questions.options) == 5
        app.chat_input[0].set_value("Compare vintage 2024").run()
        assert not app.exception
        payload = _request_payload(query.await_args)
        assert payload["pregunta_actual"] == "Compare vintage 2024"
        assert payload["historial_previo"] == []
        assert any("respuesta podría estar incompleta" in warning.value for warning in app.warning)
        assert not any(error.value == "Filtro no válido" for error in app.error)
        assert all(expander.label != "Cómo se obtuvo esta respuesta" for expander in app.expander)
        assert "trace" not in app.session_state["obsagent_messages"][-1]
        assert not download.call_args_list
        app.run()
        assert not app.exception
        assert all(error.value != "Filtro no válido" for error in app.error)
        assert not download.call_args_list


def test_selecting_a_predefined_question_sends_it_to_the_agent():
    result = {
        "final_answer": "Resumen de los principales indicadores.",
        "needs_clarification": False,
        "artifact_type": None,
        "research_findings": {"tool_results": []},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result) as query,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        question = app.pills[0].options[0]

        app.pills[0].select(question).run()

        assert not app.exception
        assert _request_payload(query.await_args)["pregunta_actual"] == question
        assert app.session_state["obsagent_messages"][0]["content"] == question
        assert not app.pills


def test_clearing_conversation_keeps_chat_available_without_replaying_suggestions():
    result = {
        "final_answer": "Respuesta de prueba.",
        "research_findings": {"tool_results": []},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result) as query,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.pills[0].select(app.pills[0].options[0]).run()
        app.button(key="clear_conversation").click().run()

        assert not app.exception
        assert app.session_state["obsagent_tabs"] == "Conversar con ObsAgent"
        assert app.session_state["obsagent_messages"] == []
        assert len(app.chat_input) == 1
        assert len(app.pills) == 1
        assert query.await_count == 1

        app.chat_input[0].set_value("Nueva consulta").run()
        assert _request_payload(query.await_args)["historial_previo"] == []
        assert app.session_state["obsagent_messages"][0]["content"] == "Nueva consulta"


def test_agent_generates_only_requested_pdf_and_excel_and_keeps_follow_up_history():
    results = [
        {
            "final_answer": "El reporte resume los resultados disponibles.",
            "artifact_type": None,
            "needs_clarification": False,
            "research_findings": {"tool_results": []},
        },
        {
            "final_answer": "El archivo contiene la clasificación solicitada.",
            "artifact_type": None,
            "needs_clarification": False,
            "research_findings": {
                "tool_results": [{
                    "tool": "segment_ranking",
                    "arguments": {},
                    "result": [{
                        "product": "A",
                        "metrics": {"delinquency_rate_amount": 0.1},
                    }],
                }]
            },
        },
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, side_effect=results) as query,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Prepara un reporte PDF").run()
        assert not app.exception
        first_download = download.call_args.kwargs
        assert first_download["mime"] == "application/pdf"
        assert first_download["data"].startswith(b"%PDF-")

        app.chat_input[0].set_value("Ahora prepara un Excel").run()
        assert not app.exception
        payload = _request_payload(query.await_args_list[-1])
        assert payload["historial_previo"] == [
            {"role": "user", "content": "Prepara un reporte PDF"},
            {"role": "assistant", "content": "El reporte resume los resultados disponibles."},
        ]
        downloads = [call.kwargs for call in download.call_args_list]
        xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert {item["mime"] for item in downloads} == {"application/pdf", xlsx_mime}
        excel = next(item for item in downloads if item["mime"] == xlsx_mime)
        workbook = load_workbook(BytesIO(excel["data"]))
        assert workbook["Datos"]["A2"].value == "A"
        assert workbook.active.title == "Hallazgos"
        workbook.close()


def test_excel_follow_up_reuses_previous_chart_and_insights_but_csv_is_not_generated():
    results = [
        {
            "final_answer": "### Hallazgos\nLa morosidad subió a 1.97% en MOB 2.",
            "needs_clarification": False,
            "research_findings": {"tool_results": [{
                "tool": "cohort_curve",
                "arguments": {"filters": {"vintage": 202401}},
                "result": [
                    {"vintage": 202401, "mob": 0, "metrics": {"delinquency_rate_amount": 0.0}},
                    {"vintage": 202401, "mob": 2, "metrics": {"delinquency_rate_amount": 0.0197}},
                ],
            }, {"tool": "portfolio_kpis", "arguments": {}, "result": {"error": "Sin datos"}}]},
        },
        {
            "final_answer": "El archivo contiene los resultados.",
            "artifact_type": "xlsx",
            "needs_clarification": False,
            "research_findings": {"tool_results": []},
        },
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, side_effect=results),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Compara la morosidad de 202401 por MOB").run()
        app.chat_input[0].set_value("Generar un CSV y un Excel con estos datos").run()
        assert not app.exception
        assert len(download.call_args_list) == 1
        artifact = download.call_args.kwargs
        assert artifact["mime"].endswith("spreadsheetml.sheet")
        workbook = load_workbook(BytesIO(artifact["data"]))
        assert len(workbook["Hallazgos"]._charts) == 1
        assert "La morosidad subió a 1.97% en MOB 2." in [
            cell.value for row in workbook["Hallazgos"] for cell in row
        ]
        assert workbook["Datos"]["A2"].value == 202401
        assert any(
            isinstance(cell.value, str) and "No se pudieron obtener todos" in cell.value
            for row in workbook["Hallazgos"] for cell in row
        )
        workbook.close()


def test_excel_does_not_invent_data_or_reuse_previous_chart_for_new_filters():
    results = [
        {"final_answer": "Resultado.", "research_findings": {"tool_results": [{
            "tool": "segment_ranking", "arguments": {},
            "result": [{"product": "A", "metrics": {"delinquency_rate_amount": 0.1}}],
        }]}},
        {"final_answer": "No hay datos.", "artifact_type": "xlsx",
         "research_findings": {"tool_results": []}},
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, side_effect=results),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Morosidad por producto").run()
        app.chat_input[0].set_value("Genera Excel con estos datos solo para producto B").run()
        assert not download.call_args_list
        assert any("No hay datos tabulares disponibles" in item.value for item in app.error)


def test_csv_only_request_is_not_exported():
    result = {
        "final_answer": "Puedo preparar los datos.",
        "artifact_type": "xlsx",
        "research_findings": {"tool_results": [{
            "tool": "segment_ranking", "arguments": {},
            "result": [{"product": "A", "metrics": {"delinquency_rate_amount": 0.1}}],
        }]},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Genera un CSV con los resultados").run()
        assert not download.call_args_list
        assert any("exportación CSV ya no está disponible" in item.value for item in app.markdown)


def test_excel_builds_chart_for_unambiguous_uploaded_table():
    file_bytes = b"segmento,ventas\nA,20\nB,10\n"
    digest = hashlib.sha256(file_bytes).hexdigest()
    result = {
        "final_answer": "### Hallazgos\nEl segmento A vende el doble que B.",
        "artifact_type": "xlsx", "chart_spec": None,
        "research_findings": {"tool_results": []},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run()
        app.button(key="home_chat").click().run()
        app.file_uploader(key="chat_files_0").upload("ventas.csv", file_bytes, "text/csv").run()
        app.checkbox(key=f"file_consent_0_{digest}").check().run()
        app.chat_input[0].set_value("Prepara un Excel con los datos").run()
        assert not app.exception
        workbook = load_workbook(BytesIO(download.call_args.kwargs["data"]))
        assert len(workbook.active._charts) == 1
        assert workbook["Gráfica"]["B2"].value == 20
        workbook.close()


def test_excel_marks_ambiguous_uploaded_chart_as_unavailable():
    file_bytes = b"segmento,ventas,costo\nA,20,5\nB,10,6\n"
    digest = hashlib.sha256(file_bytes).hexdigest()
    result = {
        "final_answer": "### Hallazgos\nEl segmento A vende más.",
        "artifact_type": "xlsx", "chart_spec": None,
        "research_findings": {"tool_results": []},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run()
        app.button(key="home_chat").click().run()
        app.file_uploader(key="chat_files_0").upload("ventas.csv", file_bytes, "text/csv").run()
        app.checkbox(key=f"file_consent_0_{digest}").check().run()
        app.chat_input[0].set_value("Prepara un Excel con los datos").run()
        workbook = load_workbook(BytesIO(download.call_args.kwargs["data"]))
        assert not workbook.active._charts
        assert any(
            isinstance(cell.value, str) and "indica las columnas" in cell.value
            for row in workbook.active for cell in row
        )
        workbook.close()


def test_pdf_download_includes_chart_and_response_warnings():
    result = {
        "final_answer": (
            "### Hallazgos\nLa morosidad subió de **0%** a **1.97%**.\n"
            "### Acciones sugeridas\n- Revisar la cosecha 202401 en MOB 2."
        ),
        "artifact_type": "pdf",
        "needs_clarification": False,
        "research_findings": {
            "tool_results": [{
                "tool": "cohort_curve",
                "arguments": {"filters": {"vintage": 202401}},
                "result": [
                    {"vintage": 202401, "mob": 0, "metrics": {"delinquency_rate_amount": 0.0}},
                    {"vintage": 202401, "mob": 2, "metrics": {"delinquency_rate_amount": 0.0197}},
                ],
            }, {"tool": "portfolio_kpis", "arguments": {}, "result": {"error": "Sin datos"}}],
        },
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Prepara un reporte PDF de morosidad").run()
        assert not app.exception
        pdf = download.call_args.kwargs["data"]
        text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
        assert "Datos de la gráfica" in text
        assert "(%)" in text
        assert "1.97" in text
        assert "Revisar la cosecha 202401 en MOB 2" in text
        assert "No se pudieron obtener todos los resultados" in text


def test_agent_keeps_clarification_context_before_creating_a_requested_report():
    results = [
        {
            "final_answer": "¿Qué periodo debo incluir en el reporte?",
            "needs_clarification": True,
            "research_findings": {
                "tool_results": [{
                    "tool": "portfolio_kpis",
                    "arguments": {},
                    "result": {"metrics": {"delinquency_rate_amount": 0.1}},
                }]
            },
        },
        {
            "final_answer": "El reporte compara las dos cosechas.",
            "artifact_type": None,
            "needs_clarification": False,
            "research_findings": {"tool_results": []},
        },
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, side_effect=results) as query,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Prepara un reporte PDF").run()
        assert not app.exception
        assert not download.call_args_list

        app.chat_input[0].set_value("Incluye 202401 y 202402").run()
        assert not app.exception
        payload = _request_payload(query.await_args_list[-1])
        assert payload["historial_previo"] == [
            {"role": "user", "content": "Prepara un reporte PDF"},
            {"role": "assistant", "content": "¿Qué periodo debo incluir en el reporte?"},
        ]
        pdf = download.call_args.kwargs["data"]
        pdf_text = "\n".join(
            page.extract_text() for page in PdfReader(BytesIO(pdf)).pages
        )
        assert "Prepara un reporte PDF" in pdf_text
        assert "Incluye 202401 y 202402" in pdf_text


def test_follow_up_artifact_request_overrides_the_pending_format():
    results = [
        {
            "final_answer": "¿Qué formato prefieres para el resultado?",
            "needs_clarification": True,
            "research_findings": {"tool_results": []},
        },
        {
            "final_answer": "La comparación está lista.",
            "artifact_type": None,
            "needs_clarification": False,
            "research_findings": {"tool_results": []},
        },
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(
            QueryService, "query", new_callable=AsyncMock, side_effect=results
        ) as query,
        patch.object(
            QueryService, "create_presentation", new_callable=AsyncMock
        ) as create_presentation,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value(
            "Crea una presentación PowerPoint de cuatro diapositivas"
        ).run()
        assert not app.exception
        assert not download.call_args_list
        assert not app.success

        app.chat_input[0].set_value("Genera un PDF con esos resultados").run()
        assert not app.exception
        assert query.await_count == 2
        assert create_presentation.await_count == 0
        assert len(download.call_args_list) == 1
        assert download.call_args.kwargs["mime"] == "application/pdf"
        assert download.call_args.kwargs["file_name"].endswith(".pdf")
        pdf_text = "\n".join(
            page.extract_text()
            for page in PdfReader(BytesIO(download.call_args.kwargs["data"])).pages
        )
        assert "Genera un PDF con esos resultados" in pdf_text
        assert "presentación PowerPoint" not in pdf_text
        assert any(
            "archivo solicitado está listo" in item.value.casefold()
            for item in app.success
        )


def test_uploaded_file_is_sent_only_after_explicit_consent_and_cleared_with_chat():
    file_bytes = b"month,revenue\nJan,10\nFeb,20\n"
    digest = hashlib.sha256(file_bytes).hexdigest()
    result = {
        "final_answer": "El ingreso aumentó.",
        "research_findings": {"tool_results": []},
    }
    chart_result = {
        "final_answer": "El ingreso aumenta de enero a febrero.",
        "artifact_type": "xlsx",
        "chart_spec": {
            "kind": "line",
            "x": "month",
            "y": "revenue",
            "series": None,
        },
        "research_findings": {"tool_results": []},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(
            QueryService, "query", new_callable=AsyncMock, side_effect=[result, chart_result]
        ) as query,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.file_uploader(key="chat_files_0").upload(
            "revenue.csv", file_bytes, "text/csv"
        ).run()
        consent_key = f"file_consent_0_{digest}"
        assert app.checkbox(key=consent_key).value is False

        app.chat_input[0].set_value("Resume el archivo").run()
        unauthorised_request = _request_payload(query.await_args_list[-1])
        assert unauthorised_request["archivos_adjuntos_autorizados"] == []

        app.checkbox(key=consent_key).check().run()
        app.chat_input[0].set_value("¿Qué tendencia muestra?").run()
        authorised_request = _request_payload(query.await_args_list[-1])
        assert len(authorised_request["archivos_adjuntos_autorizados"]) == 1
        assert '"revenue"' in authorised_request["archivos_adjuntos_autorizados"][0]["contenido"]
        assert authorised_request["historial_previo"] == []
        assert authorised_request["historial_anterior_omitido"] is True
        assert "context_notice" not in app.session_state["obsagent_messages"][-1]
        assert any(
            "Para evitar mezclar datos" in item.value for item in app.info
        )
        xlsx = download.call_args.kwargs
        workbook = load_workbook(BytesIO(xlsx["data"]))
        assert xlsx["mime"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert workbook["Datos"]["B2"].value == "10"
        assert len(workbook["Gráfica"]._charts) == 1
        workbook.close()

        app.button(key="clear_conversation").click().run()
        assert app.session_state["obsagent_messages"] == []
        assert app.session_state["obsagent_messages_pending_requests"] == {}
        assert app.file_uploader(key="chat_files_1").value == []
        assert len(app.chat_input) == 1
        assert not any(key.startswith("file_consent_") for key in app.session_state)


def test_dashboard_chat_uses_current_view_and_resets_follow_up_context_on_filter_change():
    rows = [
        {
            "vintage": 202401, "mob": 0,
            "measures": {"accounts": 10, "enrolled_amount": 100, "net_chargeoff_amount": 10},
            "metrics": {"delinquency_rate_amount": None, "net_chargeoff_rate": 0.1}, "row_count": 1,
        },
        {
            "vintage": 202402, "mob": 1,
            "measures": {"accounts": 20, "enrolled_amount": 100, "net_chargeoff_amount": 20},
            "metrics": {"delinquency_rate_amount": None, "net_chargeoff_rate": 0.2}, "row_count": 1,
        },
    ]
    result = {
        "final_answer": "Respuesta del panel.",
        "research_findings": {"tool_results": []},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(
            QueryService, "get_dashboard_snapshot", new_callable=AsyncMock,
            return_value={
                "cohorts": rows,
                "dimensions": {"product": ["A"], "channel": ["Web"], "strategy": ["S"]},
            },
        ),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result) as query,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_dashboard").click().run()
        headings = [item.value for item in app.markdown]
        assert headings.index("#### Evolución por mes en libros") < headings.index(
            "#### Pregúntale a ObsAgent sobre esta vista"
        )
        assert headings.index("#### Comparar cosechas") < headings.index(
            "#### Pregúntale a ObsAgent sobre esta vista"
        )
        assert headings.index("#### Clasificación de cosechas") < headings.index(
            "#### Pregúntale a ObsAgent sobre esta vista"
        )
        assert all("Alertas de cartera por segmento" not in heading for heading in headings)
        assert all(widget.key != "dashboard_alerts_enabled" for widget in app.checkbox)
        assert app.file_uploader[0].label == "Adjunta archivos para analizar y contextualizar"
        app.selectbox(key="dashboard_metric").select("net_chargeoff_rate").run()
        app.selectbox(key="dashboard_vintage").select(202401).run()
        app.selectbox(key="dashboard_mob").select(0).run()
        app.chat_input(key="dashboard_chat_input").set_value("Explica esta vista").run()
        assert not app.exception
        payload = _request_payload(query.await_args_list[-1])
        context = payload["contexto_del_panel"]
        assert context["resumen"]["cosecha"] == 202401
        assert context["resumen"]["mes_en_libros"] == 0
        assert context["resumen"]["valor"] == 0.1
        assert context["clasificacion"]["resultados"][0]["cosecha"] == 202401
        assert "sin aplicar los filtros seleccionados" in context["clasificacion"]["alcance"]
        assert payload["pregunta_actual"] == "Explica esta vista"
        app.chat_input(key="dashboard_chat_input").set_value("¿Y antes?").run()
        payload = _request_payload(query.await_args_list[-1])
        assert payload["historial_previo"] == [
            {"role": "user", "content": "Explica esta vista"},
            {"role": "assistant", "content": "Respuesta del panel."},
        ]
        app.selectbox(key="dashboard_mob").select(None).run()
        app.chat_input(key="dashboard_chat_input").set_value("¿Qué veo ahora?").run()
        payload = _request_payload(query.await_args_list[-1])
        context = payload["contexto_del_panel"]
        assert context["resumen"]["mes_en_libros"] is None
        assert payload["historial_previo"] == []
        assert payload["historial_anterior_omitido"] is True
        assert len(app.session_state["dashboard_messages"]) == 6
        assert not app.exception
        app.button(key="dashboard_cohort_prediction").click().run()
        assert app.session_state["obsagent_tabs"] == "Predicción de morosidad"
        assert any(
            item.value == "Predicción de morosidad a MOB 6"
            for item in app.subheader
        )


def test_guide_status_uses_concise_available_label():
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_capabilities").click().run()
        captions = [item.value for item in app.caption]
        assert any("guía disponible" in value for value in captions)
        assert all("Obtener datos del almacenamiento" not in value for value in captions)
        assert all("ejecución no garantizada" not in value for value in captions)


def test_chat_does_not_render_numeric_source_details():
    result = {
        "final_answer": "La tasa es 10.00% y hay 999 cuentas.",
        "research_findings": {"tool_results": [{
            "tool": "portfolio_kpis", "arguments": {},
            "result": {"metrics": {"delinquency_rate_amount": 0.1}, "measures": {"accounts": 20}},
        }]},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
    ):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py"), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Dame la tasa y cuentas").run()
        assert not app.exception
        assert all("sin coincidencia identificada" not in warning.value for warning in app.warning)
        assert all(item.label != "Posibles fuentes de las cifras" for item in app.expander)
        assert "trace" not in app.session_state["obsagent_messages"][-1]
        app.run()
        assert all("sin coincidencia identificada" not in warning.value for warning in app.warning)


def test_navigation_tabs_and_home_shortcuts_follow_requested_order():
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        assert not app.exception
        assert [tab.label for tab in app.tabs] == [
            "Inicio",
            "Cómo funciona",
            "Conversar con ObsAgent",
            "Panel de cartera",
            "Predicción de morosidad",
        ]
        shortcuts = (
            ("home_capabilities", "Cómo funciona"),
            ("home_chat", "Conversar con ObsAgent"),
            ("home_dashboard", "Panel de cartera"),
            ("home_cohort_prediction", "Predicción de morosidad"),
        )
        shortcut_keys = {key for key, _ in shortcuts}
        assert [
            button.key for button in app.button if button.key in shortcut_keys
        ] == [key for key, _ in shortcuts]
        for key, tab_name in shortcuts:
            app.button(key=key).click().run()
            assert app.session_state["obsagent_tabs"] == tab_name


def test_dashboard_segments_comparison_and_population_warning():
    st.cache_data.clear()
    all_rows = [
        {"vintage": 202401, "mob": 0, "metrics": {"delinquency_rate_amount": 0.1},
         "measures": {"accounts": 5, "enrolled_amount": 100, "over30_amount": 10}, "row_count": 1},
        {"vintage": 202401, "mob": 2, "metrics": {"delinquency_rate_amount": 0.15},
         "measures": {"accounts": 6, "enrolled_amount": 100, "over30_amount": 15}, "row_count": 1},
        {"vintage": 202402, "mob": 2, "metrics": {"delinquency_rate_amount": 0.25},
         "measures": {"accounts": 7, "enrolled_amount": 100, "over30_amount": 25}, "row_count": 1},
    ]
    result = {"final_answer": "Respuesta.", "research_findings": {"tool_results": []}}
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(
            QueryService, "get_dashboard_snapshot", new_callable=AsyncMock,
            return_value={
                "cohorts": all_rows,
                "dimensions": {"product": ["A"], "channel": ["Web"], "strategy": ["S"]},
            },
        ) as snapshot,
        patch.object(
            QueryService, "get_dashboard_cohorts", new_callable=AsyncMock,
            return_value=all_rows,
        ) as cohorts,
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result) as query,
        patch.object(st, "dataframe", wraps=st.dataframe) as dataframes,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_dashboard").click().run()
        assert not app.exception
        dashboard_questions = next(
            pill for pill in app.pills
            if pill.key.startswith("dashboard_suggested_questions_")
        )
        assert len(dashboard_questions.options) == 5
        assert all(app.selectbox(key=f"dashboard_segment_{name}").value is None
                   for name in ("product", "channel", "strategy"))
        assert not any(box.key == "dashboard_segments_enabled" for box in app.checkbox)
        snapshot.assert_awaited_once_with()
        cohorts.assert_not_awaited()
        app.selectbox(key="dashboard_segment_product").select("A").run()
        assert cohorts.await_args_list[-1].args == ({"product": "A"},)
        app.multiselect(key="dashboard_comparison_vintages").set_value([202401, 202402]).run()
        assert not app.exception
        comparison = next(call.args[0] for call in reversed(dataframes.call_args_list)
                          if call.kwargs.get("alt") == "Comparación de cosechas en el mismo mes en libros")
        assert comparison[1]["Diferencia respecto a referencia (puntos porcentuales)"] == "+10.00"
        assert app.selectbox(key="dashboard_comparison_mob").value == 2
        app.selectbox(key="dashboard_mob").select(2).run()
        app.checkbox(key="dashboard_minimum_enabled").check().run()
        app.number_input(key="dashboard_minimum").set_value(20).run()
        assert any("por debajo del mínimo" in warning.value for warning in app.warning)
        assert any("meses intermedios faltantes" in warning.value for warning in app.warning)
        app.chat_input(key="dashboard_chat_input").set_value("Explica la comparación").run()
        payload = _request_payload(query.await_args_list[-1])
        context = payload["contexto_del_panel"]
        assert context["segmentos"] == {"product": "A"}
        assert context["comparacion"]
        assert context["calidad"]["minimo_de_cuentas"] == 20
        assert context["calidad"]["total_cosechas_bajo_minimo"] == 2
        assert not app.exception
        app.selectbox(key="dashboard_segment_product").select(None).run()
        assert app.selectbox(key="dashboard_segment_product").value is None
        assert not app.exception
    st.cache_data.clear()


def test_vintage_comparison_requires_common_mob():
    rows = [
        {"vintage": 202401, "mob": 0, "metrics": {"delinquency_rate_amount": 0.1},
         "measures": {"accounts": 5, "enrolled_amount": 100, "over30_amount": 10}, "row_count": 1},
        {"vintage": 202402, "mob": 2, "metrics": {"delinquency_rate_amount": 0.25},
         "measures": {"accounts": 7, "enrolled_amount": 100, "over30_amount": 25}, "row_count": 1},
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(
            QueryService, "get_dashboard_snapshot", new_callable=AsyncMock,
            return_value={
                "cohorts": rows,
                "dimensions": {"product": ["A"], "channel": ["Web"], "strategy": ["S"]},
            },
        ),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_dashboard").click().run()
        app.multiselect(key="dashboard_comparison_vintages").set_value([202401, 202402]).run()
        assert not app.exception
        assert any("no tienen meses en libros en común" in warning.value for warning in app.warning)


def test_guide_only_response_is_not_presented_as_portfolio_evidence():
    result = {
        "final_answer": "Se consultó la guía.",
        "research_findings": {
            "tool_results": [{
                "tool": "consultar_skill",
                "arguments": {"nombre": "Compare_Periods"},
                "result": {"status": "guide_only"},
            }]
        },
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Compara periodos").run()
        assert not app.exception
        assert any("no se obtuvieron datos de cartera" in item.value for item in app.info)


def test_requested_pdf_failure_is_visible_without_an_unrequested_fallback():
    result = {
        "final_answer": "Se requiere revisión.",
        "artifact_type": "pdf",
        "research_findings": {
            "tool_results": [{
                "tool": "validar_csv_local",
                "arguments": {},
                "result": {"status": "checks_completed"},
            }]
        },
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch(
            "multi_agent_framework.pdf_report.build_pdf_report",
            side_effect=ValueError("PDF inválido"),
        ),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Valida los datos").run()
        assert not app.exception
        assert any("PDF inválido" in error.value for error in app.error)
        assert not download.call_args_list


def test_agent_can_create_and_download_powerpoint_from_chat():
    result = {
        "final_answer": "La tasa reportada es 10%.",
        "artifact_type": None,
        "needs_clarification": False,
        "research_findings": {"tool_results": []},
    }
    plan = {
        "title": "Resumen de cartera",
        "slides": [
            {"title": "Resultado", "bullets": ["La tasa reportada es 10%."]},
            {"title": "Alcance", "bullets": ["El resultado corresponde a la vista consultada."]},
        ],
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(
            QueryService, "create_presentation", new_callable=AsyncMock, return_value=plan
        ) as create_presentation,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        question = "Crea una presentación PowerPoint de la tasa"
        app.chat_input[0].set_value(question).run()
        assert not app.exception
        assert not any(button.key.startswith("create_presentation") for button in app.button)
        create_presentation.assert_awaited_once_with(question, result["final_answer"])
        presentation_download = next(
            call.kwargs for call in download.call_args_list
            if call.kwargs["file_name"].endswith(".pptx")
        )
        presentation = Presentation(BytesIO(presentation_download["data"]))
        assert len(presentation.slides) > 0


def test_chat_does_not_render_tool_arguments_or_results():
    result = {
        "final_answer": "Resultado.",
        "research_findings": {
            "tool_results": [{
                "tool": "segment_ranking",
                "arguments": {
                    "group_by": "product",
                    "metric": "delinquency_rate_amount",
                    "filters": {"channel": "Branch"},
                },
                "result": [{"product": "Affinity", "metrics": {"delinquency_rate_amount": 0.1}}],
            }]
        },
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(st, "json", wraps=st.json) as render_json,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Clasifica productos").run()
        assert not app.exception
        render_json.assert_not_called()
        assert all(item.label != "Cómo se obtuvo esta respuesta" for item in app.expander)
        assert "trace" not in app.session_state["obsagent_messages"][-1]


def test_missing_dictionary_warning_is_visible_in_chat():
    result = {
        "final_answer": "Respuesta sin diccionario.",
        "research_findings": {
            "tool_results": [],
            "dictionary_warning": "No se pudo leer el diccionario de variables.",
        },
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Hola").run()
        assert not app.exception
        assert any("diccionario de variables" in warning.value for warning in app.warning)


def test_comparison_chart_and_spanish_response_are_shown_and_survive_rerun():
    answer = (
        "Cosecha 202401 (baseline): 9.58%. Cosecha 202402 (comparison): 9.41%. "
        "Monto inscrito (enrolled_amount). Herramienta `vintage_comparison`; "
        "diferencia `metric_delta`. Producto (Affinity), mes (MOB)."
    )
    result = {
        "final_answer": answer,
        "research_findings": {
            "tool_results": [{
                "tool": "vintage_comparison",
                "arguments": {"baseline_vintage": 202401, "comparison_vintage": 202402, "mob": 6},
                "result": {
                    "baseline_vintage": 202401,
                    "comparison_vintage": 202402,
                    "baseline": {"metrics": {"delinquency_rate_amount": 0.0958}},
                    "comparison": {"metrics": {"delinquency_rate_amount": 0.0941}},
                    "metric_delta": {"delinquency_rate_amount": -0.0017},
                },
            }]
        },
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(st, "bar_chart", wraps=st.bar_chart) as bar_chart,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value(
            "Utiliza una gráfica de barras que compare la tasa de morosidad por monto "
            "entre las cosechas 202401 y 202402 en el MOB 6."
        ).run()
        assert not app.exception
        shown = app.session_state["obsagent_messages"][-1]["content"]
        assert "(referencia)" in shown and "(comparación)" in shown
        assert all(name not in shown for name in (
            "baseline", "comparison", "enrolled_amount", "vintage_comparison", "metric_delta"
        ))
        assert "9.58%" in shown and "9.41%" in shown and "(Affinity)" in shown and "(MOB)" in shown
        assert bar_chart.call_args.args[0] == [
            {"Cosecha": "202401", "Tasa de morosidad (monto)": 9.58},
            {"Cosecha": "202402", "Tasa de morosidad (monto)": 9.41},
        ]
        assert "MOB 6" in app.session_state["obsagent_messages"][-1]["chart"]["alt"]
        assert any("porcentaje" in caption.value for caption in app.caption)
        app.run()
        assert not app.exception
        assert bar_chart.call_count == 2
        assert any("Gráfica generada" in caption.value for caption in app.caption)


def test_chart_follow_up_reuses_previous_comparison_without_inventing_values():
    results = [
        {
            "final_answer": "La tasa fue 9.58% y 9.41%.",
            "research_findings": {"tool_results": [{
                "tool": "vintage_comparison",
                "arguments": {"baseline_vintage": 202401, "comparison_vintage": 202402, "mob": 6},
                "result": {
                    "baseline_vintage": 202401, "comparison_vintage": 202402, "mob": 6,
                    "baseline": {"metrics": {"delinquency_rate_amount": 0.0958}},
                    "comparison": {"metrics": {"delinquency_rate_amount": 0.0941}},
                    "metric_delta": {"delinquency_rate_amount": -0.0017},
                },
            }]},
        },
        {
            "final_answer": "Las tasas comparadas son 9.58% y 8.88%.",
            "research_findings": {"tool_results": []},
        },
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, side_effect=results),
        patch.object(st, "bar_chart", wraps=st.bar_chart) as bar_chart,
    ):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value(
            "Compara la morosidad por monto de cosechas 202401 y 202402 en MOB 6"
        ).run()
        app.chat_input[0].set_value("Haz una gráfica de barras con esos resultados").run()
        message = app.session_state["obsagent_messages"][-1]
        assert message["chart"]["data"] == [
            {"Cosecha": "202401", "Tasa de morosidad (monto)": 9.58},
            {"Cosecha": "202402", "Tasa de morosidad (monto)": 9.41},
        ]
        assert not any("No pude crear la gráfica" in item.value for item in app.markdown)
        assert bar_chart.call_args.args[0] == message["chart"]["data"]
        assert any("consulta anterior" in caption.value for caption in app.caption)
        assert any("8.88%" in warning.value for warning in app.warning)


def test_chart_follow_up_does_not_reuse_evidence_for_a_new_filter():
    results = [
        {
            "final_answer": "La tasa fue 9.58% y 9.41%.",
            "research_findings": {"tool_results": [{
                "tool": "vintage_comparison",
                "arguments": {"baseline_vintage": 202401, "comparison_vintage": 202402, "mob": 6},
                "result": {
                    "baseline_vintage": 202401, "comparison_vintage": 202402, "mob": 6,
                    "baseline": {"metrics": {"delinquency_rate_amount": 0.0958}},
                    "comparison": {"metrics": {"delinquency_rate_amount": 0.0941}},
                    "metric_delta": {"delinquency_rate_amount": -0.0017},
                },
            }]},
        },
        {"final_answer": "No hay datos del segmento.", "research_findings": {"tool_results": []}},
    ]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, side_effect=results),
    ):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Compara morosidad de cosechas 202401 y 202402 en MOB 6").run()
        app.chat_input[0].set_value("Haz una gráfica de barras solo para producto Oro").run()
        message = app.session_state["obsagent_messages"][-1]
        assert message["chart"] is None
        assert any("Vuelve a solicitar el indicador" in item.value for item in app.markdown)
        assert not any("columna usar" in item.value for item in app.markdown)


def test_cohort_chart_and_validation_warnings_survive_rerun():
    calls = [
        {
            "tool": "cohort_curve",
            "arguments": {"filters": {"vintage": 202401, "mob": mob}},
            "result": [{"vintage": 202401, "mob": mob, "metrics": {"delinquency_rate_amount": rate}}],
        }
        for mob, rate in ((0, 0), (1, 0.0062), (2, 0.0197))
    ]
    result = {
        "final_answer": "MOB 0: 0%. MOB 1: 1.97%. MOB 2: 0.62%.",
        "research_findings": {"tool_results": calls},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Morosidad por monto de cosecha 202401 en MOB 0, 1 y 2").run()
        assert not app.exception
        message = app.session_state["obsagent_messages"][-1]
        assert [row["MOB"] for row in message["chart"]["data"]] == [0, 1, 2]
        assert any("MOB 1" in warning.value for warning in app.warning)
        assert any("MOB 2" in warning.value for warning in app.warning)
        app.run()
        assert not app.exception
        assert any("MOB 1" in warning.value for warning in app.warning)
        assert any("MOB 2" in warning.value for warning in app.warning)


def test_invalid_optional_chart_spec_does_not_block_pptx_with_available_data_chart():
    result = {
        "final_answer": "La tasa disminuyó de 9.58% a 9.41% en MOB 6.",
        "artifact_type": None,
        "needs_clarification": False,
        "chart_spec": {"kind": "scatter", "x": "Cosecha", "y": "Tasa"},
        "research_findings": {
            "tool_results": [{
                "tool": "vintage_comparison",
                "arguments": {
                    "baseline_vintage": 202401,
                    "comparison_vintage": 202402,
                    "mob": 6,
                },
                "result": {
                    "baseline_vintage": 202401,
                    "comparison_vintage": 202402,
                    "baseline": {"metrics": {"delinquency_rate_amount": 0.0958}},
                    "comparison": {"metrics": {"delinquency_rate_amount": 0.0941}},
                    "metric_delta": {"delinquency_rate_amount": -0.0017},
                },
            }]
        },
    }
    plan = {
        "title": "Morosidad por cosecha",
        "slides": [
            {"title": "Resultados", "bullets": ["La tasa disminuyó de 9.58% a 9.41%."]},
            {"title": "Alcance", "bullets": ["Cosechas 202401 y 202402; MOB 6."]},
        ],
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(
            QueryService, "create_presentation", new_callable=AsyncMock, return_value=plan
        ),
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value(
            "Compara la tasa de morosidad por monto de las cosechas 202401 y "
            "202402 en MOB 6 y crea una presentación PowerPoint de cuatro "
            "diapositivas con la gráfica disponible."
        ).run()

        assert not app.exception
        presentation_download = next(
            call.kwargs for call in download.call_args_list
            if call.kwargs["file_name"].endswith(".pptx")
        )
        presentation = Presentation(BytesIO(presentation_download["data"]))
        assert len(presentation.slides) == 4
        assert sum(
            shape.has_chart
            for slide in presentation.slides
            for shape in slide.shapes
        ) == 1


def test_explicit_pptx_request_overrides_export_refusal_when_results_are_available():
    answer = (
        "La investigación confirma la comparación: la tasa por monto bajó "
        "de 9.58% a 9.41%.\n\n"
        "Sin embargo, no se ha descargado ni generado ningún archivo adjunto "
        "(PPTX) y las herramientas disponibles no permiten crear un archivo "
        "PowerPoint localmente.\n\n"
        "Por lo tanto, no puedo cumplir con la solicitud de entregar un PPTX. "
        "La evidencia es suficiente para describir los hallazgos, pero "
        "incompleta para generar el artefacto de presentación.\n\n"
        "¿Deseas que prepare el archivo en formato CSV o PDF?\n\n"
        "No es necesario invocar herramientas externas; simplemente accede a "
        "la opción de generar reportes locales en la interfaz, selecciona el "
        "formato PDF y confirma la exportación con los datos analizados.\n\n"
        "El archivo se descargará automáticamente desde la aplicación.\n\n"
        "Los datos para las diapositivas están disponibles en el resumen anterior. "
        "Para obtener el archivo final, debes utilizar Publish_Report y seleccionar "
        "el formato PowerPoint."
    )
    result = {
        "final_answer": answer,
        "artifact_type": None,
        "needs_clarification": True,
        "chart_spec": None,
        "research_findings": {
            "tool_results": [{
                "tool": "vintage_comparison",
                "arguments": {
                    "baseline_vintage": 202401,
                    "comparison_vintage": 202402,
                    "mob": 6,
                },
                "result": {
                    "baseline_vintage": 202401,
                    "comparison_vintage": 202402,
                    "baseline": {"metrics": {"delinquency_rate_amount": 0.0958}},
                    "comparison": {"metrics": {"delinquency_rate_amount": 0.0941}},
                    "metric_delta": {"delinquency_rate_amount": -0.0017},
                },
            }]
        },
    }
    plan = {
        "title": "Morosidad por cosecha",
        "slides": [
            {"title": "Resultados", "bullets": ["La tasa bajó de 9.58% a 9.41%."]},
            {"title": "Alcance", "bullets": ["Cosechas 202401 y 202402; MOB 6."]},
        ],
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
        patch.object(
            QueryService, "create_presentation", new_callable=AsyncMock, return_value=plan
        ) as create_presentation,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value(
            "Compara la tasa de morosidad por monto de las cosechas 202401 y "
            "202402 en MOB 6 y crea una presentación PowerPoint de cuatro "
            "diapositivas con los resultados. Incluye el alcance de los filtros "
            "y una gráfica disponible."
        ).run()

        assert not app.exception
        presentation_download = next(
            call.kwargs for call in download.call_args_list
            if call.kwargs["file_name"].endswith(".pptx")
        )
        presentation = Presentation(BytesIO(presentation_download["data"]))
        assert len(presentation.slides) == 4
        assert sum(
            shape.has_chart
            for slide in presentation.slides
            for shape in slide.shapes
        ) == 1
        rendered_answer = app.session_state["obsagent_messages"][-1]["content"].casefold()
        assert "9.58%" in rendered_answer and "9.41%" in rendered_answer
        assert "no puedo cumplir" not in rendered_answer
        assert "herramientas disponibles" not in rendered_answer
        assert "deseas" not in rendered_answer
        assert "publish_report" not in rendered_answer
        assert "formato pdf" not in rendered_answer
        assert "automáticamente" not in rendered_answer
        assert "resumen anterior" not in rendered_answer
        create_presentation.assert_awaited_once()
        assert "no puedo cumplir" not in create_presentation.await_args.args[1].casefold()
        assert any("archivo solicitado está listo" in item.value.casefold() for item in app.success)


def _cohort_prediction_result(total=2, predicted=1):
    rows = []
    for index in range(min(total, 20)):
        row = {
            "cohort_number": index + 1,
            **{
                feature: (
                    202401 + index
                    if feature == "VINTAGE"
                    else index + 1
                    if feature == "ACCOUNTS"
                    else f"category-{index}"
                )
                for feature in FEATURES
            },
        }
        row["predicted_delinquency_at_mob6"] = int(index < predicted)
        row["probability_delinquency_at_mob6"] = 0.99 - index * 0.01
        rows.append(row)
    return {
        "tipo": "prediccion_morosidad_cohortes",
        "modelo": "Árbol de decisión ajustado",
        "objetivo": TARGET,
        "aviso": "Las predicciones estiman morosidad a MOB 6.",
        "cohortes_analizadas": total,
        "resumen": {
            "morosidad_predicha": predicted,
            "sin_morosidad_predicha": total - predicted,
        },
        "resultados": rows,
    }


def test_cohort_prediction_view_uses_tuned_model_and_reports_missing_artifact():
    with (
        TemporaryDirectory() as temp_dir,
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch(
            "fraud_detection.cohort.predict.DEFAULT_MODEL_PATH",
            Path(temp_dir) / "missing.joblib",
        ),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.session_state["obsagent_tabs"] = "Predicción de morosidad"
        app.run()
        assert not app.exception
        assert any(
            item.value == "Predicción de morosidad a MOB 6"
            for item in app.subheader
        )
        assert any("árbol ajustado requerido" in warning.value for warning in app.warning)
        assert not any("datos inventados" in item.value.lower() for item in app.markdown)
        app.session_state["cohort_prediction_result"] = _cohort_prediction_result()
        app.run()
        assert any(
            "Cohortes analizadas: 2" in item.value
            and "Con morosidad predicha: 1" in item.value
            for item in app.markdown
        )
        cohort_questions = next(
            pill for pill in app.pills
            if pill.key.startswith("cohort_suggested_questions_")
        )
        assert len(cohort_questions.options) == 5
        app.session_state["obsagent_tabs"] = "Conversar con ObsAgent"
        app.run()
        assert not app.exception
        assert app.session_state["obsagent_messages"] == []


def test_cohort_chat_offers_five_contextual_questions_after_prediction():
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.session_state["cohort_prediction_result"] = _cohort_prediction_result()
        app.session_state["obsagent_tabs"] = "Predicción de morosidad"
        app.run()

        cohort_questions = next(
            pill for pill in app.pills
            if pill.key.startswith("cohort_suggested_questions_")
        )
        assert len(cohort_questions.options) == 5


def test_cohort_prediction_view_renders_tuned_model_results():
    result = _cohort_prediction_result()
    decision = {
        "steps": [{
            "feature": "ACCOUNTS",
            "value": 2.0,
            "operator": "<=",
            "threshold": 8.5,
            "branch": "izquierda",
        }],
        "leaf_node": 42,
        "predicted_delinquency_at_mob6": 1,
        "probability_delinquency_at_mob6": 0.99,
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(st, "dataframe", wraps=st.dataframe) as dataframes,
        patch.object(st, "code", wraps=st.code) as code_block,
        patch.object(st, "write", wraps=st.write) as writes,
        patch(
            "fraud_detection.cohort.predict.explain_cohort_prediction",
            return_value=decision,
        ) as explain,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.session_state["obsagent_tabs"] = "Predicción de morosidad"
        app.session_state["cohort_prediction_result"] = result
        app.run()

        assert not app.exception
        rendered = next(
            call.args[0]
            for call in dataframes.call_args_list
            if call.kwargs.get("alt")
            == "Predicciones de morosidad a MOB 6 por cohorte"
        )
        assert rendered[0]["predicted_delinquency_at_mob6"] == 1
        assert rendered[0]["probability_delinquency_at_mob6"] == 0.99
        app.selectbox(key="cohort_path_selection").select(1).run()
        assert explain.call_args.args[0]["VINTAGE"] == 202402
        assert "ACCOUNTS: 2 <= 8.5 -> rama izquierda" in code_block.call_args.args[0]
        assert any(
            "Resultado: morosidad predicha" in str(call.args[0])
            for call in writes.call_args_list
        )


def test_cohort_upload_is_predicted_only_on_submit_and_reused_on_rerun():
    uploaded = BytesIO(b"example")
    uploaded.file_id = "upload-1"
    predictions = pd.DataFrame([
        {
            **{
                feature: index + 1 if feature == "ACCOUNTS" else f"category-{index}"
                for feature in FEATURES
            },
            TARGET: index,
            "predicted_delinquency_at_mob6": index,
            "probability_delinquency_at_mob6": 0.8 - index * 0.2,
        }
        for index in range(2)
    ])
    original_uploader = st.file_uploader

    def uploader(*args, **kwargs):
        if kwargs.get("key") == "cohort_prediction_csv":
            return uploaded
        return original_uploader(*args, **kwargs)

    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(st, "file_uploader", side_effect=uploader),
        patch(
            "fraud_detection.cohort.predict.predict_cohorts",
            return_value=predictions,
        ) as analyze,
        patch.object(st, "download_button", wraps=st.download_button) as download,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.session_state["obsagent_tabs"] = "Predicción de morosidad"
        app.run()
        analyze.assert_not_called()
        app.button(key="run_cohort_prediction").click().run()
        assert not app.exception
        assert any(
            "Cohortes analizadas: 2" in item.value
            and "Con morosidad predicha: 1" in item.value
            for item in app.markdown
        )
        assert any(
            call.kwargs.get("file_name") == "predicciones_morosidad_mob6.csv"
            for call in download.call_args_list
        )
        app.run()
        analyze.assert_called_once()
        uploaded.file_id = "upload-2"
        app.run()
        assert app.session_state.get("cohort_prediction_result") is None


def test_cohort_chat_receives_ranked_predictions():
    result = _cohort_prediction_result(total=100, predicted=35)
    answer = {
        "final_answer": "Las cohortes con mayor puntuación están priorizadas.",
        "research_findings": {"tool_results": []},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=answer) as query,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.session_state["cohort_prediction_result"] = result
        app.session_state["obsagent_tabs"] = "Predicción de morosidad"
        app.run()
        app.chat_input(key="cohort_chat_input").set_value(
            "¿Qué cohortes tienen mayor probabilidad predicha?"
        ).run()

        assert not app.exception
        payload = _request_payload(query.await_args)
        context = payload["contexto_del_panel"]
        assert payload["contexto_del_panel_recortado"] is False
        assert context["resumen"] == result["resumen"]
        assert context["priorizadas"] == [
            {
                "vintage": row["VINTAGE"],
                "predicted_mob6": row["predicted_delinquency_at_mob6"],
                "probability_mob6": row["probability_delinquency_at_mob6"],
            }
            for row in result["resultados"]
        ]
        assert "ordenadas de forma estable" in context["alcance"]
        assert any("mayor puntuación" in item.value for item in app.markdown)


@pytest.mark.parametrize("view", ["chat", "dashboard", "cohort"])
def test_call_metrics_are_shown_and_retained_in_each_chat(view):
    st.cache_data.clear()
    async def query(_service, _request):
        await asyncio.to_thread(ollama.chat, [], modelo="orchestrator")
        await asyncio.to_thread(ollama.chat, [], modelo="builder")
        return {
            "final_answer": "Respuesta.",
            "research_findings": {"tool_results": [{
                "tool": "portfolio_kpis",
                "arguments": {"filters": {"vintage": 202401}},
                "result": {},
            }]},
        }

    async def presentation(_service, _question, _answer):
        await asyncio.to_thread(ollama.chat, [], modelo="presentation")
        return {
            "title": "Resumen",
            "slides": [
                {"title": "Resultado", "bullets": ["Respuesta."]},
                {"title": "Alcance", "bullets": ["Consulta."]},
            ],
        }

    response = Mock()
    response.json.return_value = {
        "message": {"content": "ok"}, "prompt_eval_count": 10, "eval_count": 5,
        "load_duration": 250000000,
    }
    tags = Mock()
    tags.json.return_value = {"models": [
        {"name": f"{model}:latest", "size": 2 * 1024**3}
        for model in ("orchestrator", "builder", "presentation")
    ]}
    rows = [{
        "vintage": 202401, "mob": 0,
        "metrics": {"delinquency_rate_amount": 0.1},
        "measures": {"accounts": 5, "enrolled_amount": 100, "over30_amount": 10},
        "row_count": 1,
    }]
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", query),
        patch.object(QueryService, "create_presentation", presentation),
        patch.object(QueryService, "get_dashboard_snapshot", new_callable=AsyncMock,
                     return_value={
                         "cohorts": rows,
                         "dimensions": {"product": [], "channel": [], "strategy": []},
                     }),
        patch.object(ollama, "_config", return_value={"OLLAMA_MODEL": "default"}),
        patch.object(ollama, "base_url", return_value="http://localhost:11434"),
        patch.object(ollama.requests, "post", return_value=response),
        patch.object(ollama.requests, "get", return_value=tags),
        patch.object(st, "dataframe", wraps=st.dataframe) as dataframes,
        patch.object(st, "json", wraps=st.json) as render_json,
        patch.dict("os.environ", {"OBSAGENT_CHROMA_PATH": "/private/portfolio"}),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        if view == "chat":
            app.button(key="home_chat").click().run()
            state_key, input_key = "obsagent_messages", "chat_input"
            question = "Crea una presentación PowerPoint"
        elif view == "dashboard":
            app.button(key="home_dashboard").click().run()
            state_key, input_key = "dashboard_messages", "dashboard_chat_input"
            question = "Explica el indicador"
        else:
            app.session_state["cohort_prediction_result"] = _cohort_prediction_result()
            app.session_state["obsagent_tabs"] = "Predicción de morosidad"
            app.run()
            state_key, input_key = "cohort_messages", "cohort_chat_input"
            question = "Explica las predicciones"
        app.chat_input(key=input_key).set_value(question).run()
        assert not app.exception
        message = app.session_state[state_key][-1]
        assert len(message["ollama_calls"]) == (3 if view == "chat" else 2)
        assert message["processing_scope"]["consultas_herramientas"][0][
            "filtros_y_periodos"
        ] == {"filters": {"vintage": 202401}}
        assert "fuente_de_la_conversacion" not in message["processing_scope"]
        assert "cartera_disponible" not in message["processing_scope"]
        if view == "cohort":
            assert message["processing_scope"]["contexto_del_panel"]["tipo"] == (
                "prediccion_morosidad_cohortes"
            )
        elif view == "dashboard":
            assert message["processing_scope"]["contexto_del_panel"]["resumen"]["cosecha"] is None
        assert any(expander.label == "Métricas de llamadas a Ollama" for expander in app.expander)
        metric_rows = next(
            call.args[0] for call in reversed(dataframes.call_args_list)
            if isinstance(call.args[0], list) and call.args[0]
            and "Tokens totales" in call.args[0][0]
        )
        assert metric_rows[0]["Tokens totales"] == "15"
        assert metric_rows[0]["Tamaño del modelo (GiB)"] == "2.00"
        assert metric_rows[0]["Carga del modelo (s)"] == "0.25"
        message["processing_scope"].update({
            "fuente_de_la_conversacion": "/private/portfolio",
            "cartera_disponible": "/private/portfolio",
        })
        render_json.reset_mock()
        app.run()
        assert not app.exception
        assert render_json.call_args_list
        for call in render_json.call_args_list:
            rendered = json.dumps(call.args[0], ensure_ascii=False)
            assert "/private/portfolio" not in rendered
            assert "fuente_de_la_conversacion" not in rendered
            assert "cartera_disponible" not in rendered
        assert any(expander.label == "Métricas de llamadas a Ollama" for expander in app.expander)
        assert len(app.session_state[state_key][-1]["ollama_calls"]) == (3 if view == "chat" else 2)
    st.cache_data.clear()


def test_failed_ollama_call_displays_unavailable_metrics():
    async def query(_service, _request):
        await asyncio.to_thread(ollama.chat, [])

    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", query),
        patch.object(ollama, "_config", return_value={"OLLAMA_MODEL": "default"}),
        patch.object(ollama, "base_url", return_value="http://localhost:11434"),
        patch.object(ollama.requests, "post", side_effect=requests.exceptions.Timeout("timeout")),
        patch.object(ollama.requests, "get") as get,
        patch.object(st, "dataframe", wraps=st.dataframe) as dataframes,
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input(key="chat_input").set_value("Hola").run()
        assert not app.exception
        assert any("timeout" in error.value for error in app.error)
        rows = dataframes.call_args.args[0]
        assert rows[0]["Estado"] == "Fallida"
        assert rows[0]["Tokens totales"] == "No disponible"
        assert rows[0]["Tamaño del modelo (GiB)"] == "No disponible"
        assert rows[0]["Carga del modelo (s)"] == "No disponible"
        get.assert_not_called()


def test_cohort_tool_result_in_general_chat_keeps_delinquency_warning():
    result = {
        "final_answer": "El modelo predijo morosidad para una cohorte.",
        "research_findings": {"tool_results": [{
            "tool": "predecir_morosidad",
            "arguments": {"cohorts": [{"ACCOUNTS": 12}]},
            "result": {"tipo": "prediccion_morosidad_cohortes"},
        }]},
    }
    with (
        patch.object(QueryService, "__init__", return_value=None),
        patch.object(QueryService, "available_tools", return_value=[]),
        patch.object(QueryService, "query", new_callable=AsyncMock, return_value=result),
    ):
        app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
        app = AppTest.from_file(str(app_path), default_timeout=30).run()
        app.button(key="home_chat").click().run()
        app.chat_input[0].set_value("Predice la morosidad de esta cohorte").run()
        assert not app.exception
        assert "no son detecciones de fraude" in app.session_state["obsagent_messages"][-1]["content"]


if __name__ == "__main__":
    test_chat_does_not_render_numeric_source_details()
    test_dashboard_uses_available_filters_and_reuses_cohort_data()
    test_chat_navigation_summarizes_tool_errors_without_details()
    test_agent_generates_only_requested_pdf_and_csv_and_keeps_follow_up_history()
    test_agent_keeps_clarification_context_before_creating_a_requested_report()
    test_uploaded_file_is_sent_only_after_explicit_consent_and_cleared_with_chat()
    test_dashboard_chat_uses_current_view_and_resets_follow_up_context_on_filter_change()
    test_guide_status_uses_concise_available_label()
    test_navigation_tabs_and_home_shortcuts_follow_requested_order()
    test_dashboard_segments_comparison_and_population_warning()
    test_vintage_comparison_requires_common_mob()
    test_guide_only_response_is_not_presented_as_portfolio_evidence()
    test_requested_pdf_failure_is_visible_without_an_unrequested_fallback()
    test_chat_does_not_render_tool_arguments_or_results()
    test_missing_dictionary_warning_is_visible_in_chat()
    test_comparison_chart_and_spanish_response_are_shown_and_survive_rerun()
    test_fraud_view_uses_real_detector_and_reports_missing_training_data()
    test_fraud_tool_result_in_general_chat_keeps_model_warning()
    print("Streamlit workspace test passed.")
