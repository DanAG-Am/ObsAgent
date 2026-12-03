"""Streamlit chat and portfolio dashboard for ObsAgent."""

from __future__ import annotations

import asyncio
import json
import os
import re
from io import BytesIO
from typing import Any
from urllib.parse import quote

import altair as alt
import pandas as pd
import requests
import streamlit as st

from ChromaDB.precomputed_queries import combine_cohort_summaries
from fraud_detection.cohort.predict import (
    DEFAULT_MODEL_PATH,
    explain_cohort_prediction,
    predict_cohorts,
)
from fraud_detection.cohort.preprocessing import FEATURES, TARGET
from multi_agent_framework.agent_manager import DEFAULT_CHROMA_PATH
from multi_agent_framework.agentlib.ollama import collect_call_metrics
from multi_agent_framework.artifact_intent import requested_artifact_type, requests_csv_export
from multi_agent_framework.brand_assets import banamex_logo_png
from multi_agent_framework.conversation_context import (
    build_agent_request,
    conversation_source_id,
)
from multi_agent_framework.tabular_export import rows_for_export
from multi_agent_framework.pdf_report import build_pdf_report
from multi_agent_framework.excel_report import build_chat_excel, build_dashboard_excel
from multi_agent_framework.file_context import (
    MAX_UPLOAD_FILES,
    UploadedFileContext,
    extract_uploaded_file,
)
from multi_agent_framework.local_validation import validate_local_csv
from multi_agent_framework.powerpoint_report import build_presentation
from multi_agent_framework.display_labels import (
    SKILL_LABELS,
    TOOL_LABELS,
    display_answer,
    display_value,
)
from multi_agent_framework.query_service import KPIType, QueryService
from multi_agent_framework.response_charts import (
    build_response_chart,
    build_uploaded_file_chart,
    infer_uploaded_file_chart,
    requests_bar_chart,
    vintage_bar_chart,
)
from multi_agent_framework.response_validation import ANALYTICAL_TOOLS, validate_portfolio_response
from multi_agent_framework.skill_guides import SKILL_FILES, available_skill_guides


REPOSITORY_URL = "https://github.com/DanAG-Am/ObsAgent/blob/main"
DOCUMENTED_TOOLS = {
    "portfolio_kpis", "cohort_curve", "kpis_by_dimension", "vintage_comparison",
    "segment_ranking", "anomaly_candidates", "predecir_morosidad",
    "validar_csv_local", "consultar_diccionario", "consultar_skill",
}

KPI_LABELS = {
    KPIType.DELINQUENCY_RATE.value: "Tasa de morosidad (monto)",
    KPIType.DELINQUENCY_RATE_ACCOUNTS.value: "Tasa de morosidad (cuentas)",
    KPIType.GROSS_CHARGEOFF_RATE.value: "Tasa de castigo bruto",
    KPIType.NET_CHARGEOFF_RATE.value: "Tasa de castigo neto",
    KPIType.RECOVERY_RATE.value: "Tasa de recuperación",
    KPIType.UTILIZATION_RATE.value: "Tasa de utilización",
    KPIType.OPERATING_MARGIN.value: "Margen operativo",
    KPIType.OPERATING_MARGIN_RATE.value: "Tasa de margen operativo",
    KPIType.EFFICIENCY_RATIO.value: "Índice de eficiencia",
    KPIType.ACQUISITION_COST_PER_ACCOUNT.value: "Costo de adquisición por cuenta",
}
NON_PERCENTAGE_METRICS = {
    KPIType.OPERATING_MARGIN.value,
    KPIType.ACQUISITION_COST_PER_ACCOUNT.value,
}

KPI_GUIDANCE = {
    KPIType.DELINQUENCY_RATE.value: (
        "Proporción del monto colocado con atrasos superiores a 30 días.",
        "Un aumento puede indicar deterioro en la calidad de la cartera."
    ),
    KPIType.DELINQUENCY_RATE_ACCOUNTS.value: (
        "Proporción de cuentas con atrasos superiores a 30 días.",
        "Permite identificar si la morosidad afecta a más clientes."
    ),
    KPIType.GROSS_CHARGEOFF_RATE.value: (
        "Monto de castigos brutos respecto al monto colocado.",
        "Un aumento representa mayores pérdidas por castigos."
    ),
    KPIType.NET_CHARGEOFF_RATE.value: (
        "Monto de castigos netos respecto al monto colocado.",
        "Permite evaluar las pérdidas después de las recuperaciones."
    ),
    KPIType.RECOVERY_RATE.value: (
        "Monto recuperado respecto al monto de castigos brutos.",
        "Un aumento indica una mayor proporción de recuperación."
    ),
    KPIType.UTILIZATION_RATE.value: (
        "Monto colocado respecto al total de líneas de crédito.",
        "Ayuda a evaluar el aprovechamiento de la capacidad crediticia."
    ),
    KPIType.OPERATING_MARGIN.value: (
        "Diferencia entre ingresos y gastos totales.",
        "Un margen positivo indica que los ingresos superan los gastos."
    ),
    KPIType.OPERATING_MARGIN_RATE.value: (
        "Margen operativo expresado como proporción de los ingresos.",
        "Permite evaluar qué parte de los ingresos permanece como margen."
    ),
    KPIType.EFFICIENCY_RATIO.value: (
        "Proporción de los ingresos destinada a cubrir gastos.",
        "Un valor menor generalmente representa mayor eficiencia."
    ),
    KPIType.ACQUISITION_COST_PER_ACCOUNT.value: (
        "Gasto de adquisición dividido entre el número de cuentas.",
        "Permite evaluar cuánto cuesta adquirir cada cuenta."
    ),
}

@st.cache_resource(show_spinner=False)
def get_service(chroma_path: str) -> QueryService:
    return QueryService(chroma_path)


@st.cache_data(ttl="5m", max_entries=4, show_spinner="Cargando datos de cartera...")
def load_dashboard_snapshot(chroma_path: str) -> dict[str, Any]:
    return asyncio.run(get_service(chroma_path).get_dashboard_snapshot())


@st.cache_data(ttl="5m", max_entries=4, show_spinner="Cargando datos de cartera...")
def load_dashboard_cohorts(
    chroma_path: str, segment_filters: tuple[tuple[str, str], ...] = (),
) -> list[dict[str, Any]]:
    service = get_service(chroma_path)
    if not segment_filters:
        return asyncio.run(service.get_dashboard_cohorts())
    return asyncio.run(service.get_dashboard_cohorts(dict(segment_filters)))


def display_metric(value: float | int | None, metric: str) -> str:
    if value is None:
        return "No disponible"
    if metric in NON_PERCENTAGE_METRICS:
        return f"{value:,.2f}"
    return f"{value:.2%}"


def render_response_chart(chart: dict[str, Any]) -> None:
    caption = f"Gráfica generada a partir de los resultados de la consulta: {chart['alt']}."
    if chart.get("unit") == "%":
        caption += " Valores expresados en porcentaje."
    if chart.get("source_notice"):
        caption += f" {chart['source_notice']}"
    st.caption(caption)
    if chart["kind"] == "line":
        data = pd.DataFrame(chart["data"])
        line = alt.Chart(data, mark=alt.MarkDef(type="line", point=True)).encode(
            x=chart["x"], y=chart["y"],
        )
        if chart.get("color"):
            line = line.encode(color=chart["color"])
        st.altair_chart(line, width="stretch", alt=chart["alt"])
    else:
        st.bar_chart(
            chart["data"],
            x=chart["x"],
            y=chart["y"],
            alt=chart["alt"],
        )


def render_research_notices(findings: dict[str, Any]) -> None:
    if warning := findings.get("dictionary_warning"):
        st.warning(warning)
    calls = findings.get("tool_results", [])
    if any(
        isinstance(call.get("result"), dict) and "error" in call["result"]
        for call in calls if isinstance(call, dict)
    ):
        st.warning("No se pudieron obtener todos los resultados; la respuesta podría estar incompleta.")
    elif calls and all(
        call.get("tool") in {"consultar_skill", "consultar_diccionario"}
        for call in calls if isinstance(call, dict)
    ):
        st.info("La consulta usó guías o definiciones; no se obtuvieron datos de cartera.")


ARTIFACT_DOWNLOADS = {
    "pdf": ("Descargar reporte PDF", "obsagent-reporte.pdf", "application/pdf"),
    "pptx": (
        "Descargar presentación PPTX",
        "obsagent-presentacion.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ),
    "xlsx": (
        "Descargar archivo Excel",
        "obsagent-datos.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
}

SUGGESTED_QUESTIONS = {
    "portfolio": (
        "Resume los principales indicadores de cartera.",
        "Compara la morosidad por monto de las cosechas 202401 y 202402 en MOB 6.",
        "¿Qué productos tienen la mayor tasa de morosidad por monto?",
        "¿Qué cosechas tienen la tasa de castigo neto más alta?",
        "Prepara un reporte PDF con los indicadores principales de cartera.",
    ),
    "dashboard": (
        "Resume el indicador y los filtros seleccionados en esta vista.",
        "Explica la evolución disponible para el indicador seleccionado.",
        "¿Qué cosecha tiene el valor más alto en esta vista?",
        "Resume la clasificación por cosecha y explica su alcance.",
        "¿Cuántas cuentas y qué valor muestra la selección actual?",
    ),
    "cohort": (
        "Resume las predicciones de morosidad a MOB 6.",
        "¿Qué cohortes tienen mayor probabilidad predicha de morosidad?",
        "¿Cuántas cohortes fueron clasificadas con morosidad?",
        "¿Qué significa la puntuación del modelo?",
        "Explica las limitaciones de estas predicciones.",
    ),
}


def _clear_conversation(state_key: str, prefix: str) -> None:
    st.session_state[state_key] = []
    st.session_state[f"{state_key}_pending_requests"] = {}
    version_key = f"{prefix}upload_version"
    version = st.session_state.get(version_key, 0)
    st.session_state[version_key] = version + 1
    reset_prefixes = (f"{prefix}file_consent_", f"{prefix}suggested_questions_")
    for key in list(st.session_state):
        if key.startswith(reset_prefixes):
            st.session_state.pop(key, None)


def _render_file_uploads(prefix: str) -> list[UploadedFileContext]:
    version_key = f"{prefix}upload_version"
    version = st.session_state.setdefault(version_key, 0)
    uploaded_files = st.file_uploader(
        "Adjunta archivos para analizar y contextualizar",
        type=["csv", "xlsx", "pdf", "txt"],
        accept_multiple_files=True,
        max_upload_size=10,
        key=f"{prefix}chat_files_{version}",
        help="Se admiten hasta 3 archivos de 10 MB cada uno.",
    )
    if not uploaded_files:
        return []
    if len(uploaded_files) > MAX_UPLOAD_FILES:
        st.error(f"Adjunta como máximo {MAX_UPLOAD_FILES} archivos por consulta.")
        return []

    st.caption(
        "Los archivos se procesan en memoria y no se guardan en la base de datos. "
        "Al autorizar cada uno, su texto extraído se envía al endpoint de Ollama "
        "configurado, que podría ser remoto."
    )
    authorized: list[UploadedFileContext] = []
    for index, uploaded in enumerate(uploaded_files):
        try:
            context = extract_uploaded_file(uploaded.name, uploaded.getvalue())
        except ValueError as error:
            st.error(f"No se pudo analizar «{uploaded.name}»: {error}")
            continue
        if context.truncated:
            st.warning(
                f"El contenido de «{uploaded.name}» se recortó para ajustarse "
                "al límite de contexto."
            )
        consent = st.checkbox(
            f"Autorizo enviar «{uploaded.name}» al modelo configurado",
            key=f"{prefix}file_consent_{index}_{context.digest}",
        )
        if consent:
            authorized.append(context)
        else:
            st.caption(f"«{uploaded.name}» no se incluirá sin autorización.")
    return authorized


def _make_artifact(
    service: QueryService,
    artifact_type: str,
    question: str,
    answer: str,
    chart: dict[str, Any] | None,
    chart_spec: dict[str, Any] | None,
    tool_results: list[dict[str, Any]],
    files: list[UploadedFileContext],
    warnings: list[str],
    previous_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if artifact_type == "pdf":
        pdf_chart = chart
        if chart and chart_spec is None and chart.get("y") in {
            label for metric, label in KPI_LABELS.items()
            if metric not in NON_PERCENTAGE_METRICS
        }:
            pdf_chart = {**chart, "unit": "%"}
        data = build_pdf_report(question, answer, chart=pdf_chart, warnings=warnings)
    elif artifact_type == "pptx":
        plan = asyncio.run(service.create_presentation(question, answer))
        data = build_presentation(plan, chart)
    elif artifact_type == "xlsx":
        rows = previous_rows if previous_rows is not None and not tool_results and not files else (
            rows_for_export([], files, chart)
            if chart_spec is not None and files
            else rows_for_export(tool_results, files, chart)
        )
        if chart_spec is not None and files and chart is None:
            chart = build_uploaded_file_chart(files, chart_spec)
        if not rows and chart is None:
            raise ValueError(
                "No hay datos tabulares disponibles para el Excel. "
                "Adjunta una tabla o vuelve a consultar los datos que deseas exportar."
            )
        excel_chart = chart
        if chart and chart_spec is None and chart.get("y") in {
            label for metric, label in KPI_LABELS.items()
            if metric not in NON_PERCENTAGE_METRICS
        }:
            excel_chart = {**chart, "unit": "%"}
        data = build_chat_excel(question, answer, chart=excel_chart, rows=rows, warnings=warnings)
    else:
        raise ValueError(f"Formato de archivo no compatible: {artifact_type}")
    label, file_name, mime = ARTIFACT_DOWNLOADS[artifact_type]
    return {
        "type": artifact_type,
        "label": label,
        "file_name": file_name,
        "mime": mime,
        "data": data,
    }


def _render_artifact_download(
    message: dict[str, Any], index: int, prefix: str, source_id: str
) -> None:
    artifact = message.get("artifact")
    if not isinstance(artifact, dict) or artifact.get("type") not in ARTIFACT_DOWNLOADS:
        return
    st.download_button(
        artifact["label"],
        data=artifact["data"],
        file_name=artifact["file_name"],
        mime=artifact["mime"],
        key=f"{prefix}download_{source_id[:8]}_{artifact['type']}_{index}",
        on_click="ignore",
    )


def _requests_chart(question: str) -> bool:
    normalized = question.casefold()
    return any(term in normalized for term in ("gráfic", "grafic", "chart", "visualiza"))


def _references_previous_results(question: str) -> bool:
    words = re.findall(r"[a-záéíóúüñ0-9]+", question.casefold())
    allowed = {
        "genera", "generar", "crea", "crear", "prepara", "preparar", "haz",
        "elabora", "elaborar", "dame", "quiero", "necesito", "exporta", "exportar",
        "un", "una", "el", "la", "los", "las", "archivo", "con", "de", "y",
        "en", "a", "excel", "xlsx", "csv", "estos", "esos", "esta", "esa",
        "datos", "resultados", "análisis", "analisis", "gráfica", "grafica",
        "anteriores", "anterior", "del",
    }
    return bool(
        words and set(words) <= allowed
        and any(word in words for word in ("estos", "esos", "esta", "esa", "anterior", "anteriores"))
        and any(word in words for word in ("datos", "resultados", "análisis", "analisis", "gráfica", "grafica"))
    )


def _is_chart_reformat_request(question: str) -> bool:
    words = re.findall(r"[a-záéíóúüñ0-9]+", question.casefold())
    allowed = {
        "haz", "hazme", "hacer", "genera", "generar", "crea", "crear", "prepara",
        "preparar", "muestra", "mostrar", "pon", "cambia", "convertir", "convierte",
        "utiliza", "usar", "usa", "visualiza", "un", "una", "el", "la", "los", "las",
        "de", "en", "con", "a", "por",
        "gráfico", "gráfica", "grafico", "grafica", "chart", "tipo", "bar", "barras",
        "barra", "estos", "esos", "esta", "esa", "datos", "resultados", "análisis",
        "analisis", "anterior", "anteriores", "mismo", "misma", "mismos", "mismas",
        "excel", "xlsx", "archivo",
    }
    return bool(
        words and set(words) <= allowed and _requests_chart(question)
        and requests_bar_chart(question)
    )


def _is_artifact_choice_question(sentence: str) -> bool:
    normalized = sentence.casefold()
    return (
        ("?" in sentence or "¿" in sentence)
        and any(
            term in normalized
            for term in ("formato", "prefieres", "prefiere", "deseas", "desea", "quieres", "quiere")
        )
        and any(
            term in normalized
            for term in ("pptx", "powerpoint", "pdf", "xlsx", "excel", "csv")
        )
    )


def _answer_requests_clarification(answer: str) -> bool:
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÜ¿])|\n+", answer)
    return any(
        ("?" in sentence or "¿" in sentence)
        and not _is_artifact_choice_question(sentence)
        for sentence in sentences
    )


def _remove_unavailable_artifact_claims(answer: str) -> str:
    denial_phrases = (
        "no se ha descargado",
        "no se ha generado",
        "no se ha creado",
        "no permiten crear",
        "no permite crear",
        "no puedo cumplir",
        "no puedo generar",
        "no puedo crear",
        "no puedo entregar",
        "no es posible generar",
        "no está disponible",
        "no esta disponible",
        "incompleta para generar",
        "incompleto para generar",
    )
    workflow_phrases = (
        "publish_report",
        "herramienta",
        "interfaz",
        "opción de generar",
        "opcion de generar",
        "reportes locales",
        "selecciona el formato",
        "seleccionar el formato",
        "confirma la exportación",
        "confirma la exportacion",
        "no es necesario invocar",
        "se descargará",
        "se descargara",
        "descargará automáticamente",
        "descargara automaticamente",
        "desde la aplicación",
        "desde la aplicacion",
        "resumen anterior",
    )
    artifact_terms = (
        "archivo",
        "pptx",
        "powerpoint",
        "presentación",
        "presentacion",
        "exportación",
        "exportacion",
        "descarga",
        "herramientas disponibles",
    )
    remaining = []
    for line in answer.splitlines():
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÜ¿])", line)
        kept = [
            sentence.strip()
            for sentence in sentences
            if sentence.strip()
            and not _is_artifact_choice_question(sentence)
            and not any(phrase in sentence.casefold() for phrase in workflow_phrases)
            and not (
                any(phrase in sentence.casefold() for phrase in denial_phrases)
                and any(term in sentence.casefold() for term in artifact_terms)
            )
        ]
        if kept or not line.strip():
            remaining.append(" ".join(kept))
    return "\n".join(remaining).strip() or "El archivo solicitado se generó con la evidencia disponible."


def select_view(view: str) -> None:
    st.session_state.obsagent_tabs = view


def show_error(error: Exception) -> None:
    message = str(error)
    if chroma_path:
        message = message.replace(chroma_path, "[ubicación de datos]")
    st.error(message)
    if isinstance(error, requests.exceptions.RequestException):
        st.caption(
            "Verifica que Ollama esté disponible y que la URL y el modelo "
            "configurados sean correctos."
        )
    elif isinstance(error, RuntimeError) and "collection" in str(error).lower():
        st.caption(
            "Prepara las colecciones de origen y agregados siguiendo "
            "ChromaDB/README.md."
        )


def processing_scope(request: str) -> dict[str, Any]:
    payload = json.loads(request)
    panel = payload.get("contexto_del_panel")
    return {
        "archivos_autorizados_incluidos": [
            item["nombre"] for item in payload["archivos_adjuntos_autorizados"]
        ],
        "contexto_del_panel": panel,
        "contexto_del_panel_recortado": payload["contexto_del_panel_recortado"],
        "contenido_de_archivos_omitido": payload["contenido_de_archivos_omitido"],
    }


def render_call_metrics(calls: list[dict[str, Any]], scope: dict[str, Any]) -> None:
    if not calls:
        return
    with st.expander("Métricas de llamadas a Ollama"):
        st.caption(
            "Tokens reportados por Ollama; tiempo transcurrido de cada solicitud HTTP. "
            "El tamaño del modelo es el reportado por el servidor Ollama, no el disco "
            "consumido por la llamada. El tiempo de carga lo reporta Ollama para cada llamada."
        )
        rows = []
        for index, call in enumerate(calls, start=1):
            prompt_tokens = call["prompt_tokens"]
            response_tokens = call["response_tokens"]
            model_size = call.get("model_size_bytes")
            load_seconds = call.get("load_seconds")
            rows.append({
                "Llamada": index,
                "Modelo": call["model"],
                "Estado": "Completada" if call["completed"] else "Fallida",
                "Tokens de entrada": str(prompt_tokens) if prompt_tokens is not None else "No disponible",
                "Tokens de salida": str(response_tokens) if response_tokens is not None else "No disponible",
                "Tokens totales": (
                    str(prompt_tokens + response_tokens)
                    if prompt_tokens is not None and response_tokens is not None
                    else "No disponible"
                ),
                "Tamaño del modelo (GiB)": (
                    f"{model_size / 1024**3:.2f}" if model_size is not None else "No disponible"
                ),
                "Carga del modelo (s)": (
                    f"{load_seconds:.2f}" if load_seconds is not None else "No disponible"
                ),
                "Tiempo (s)": f'{call["seconds"]:.2f}',
            })
        st.dataframe(rows, hide_index=True)
        st.caption(
            "Alcance de la solicitud completa; no implica que cada llamada haya "
            "procesado todas las fuentes o filtros."
        )
        st.json({
            key: value for key, value in scope.items()
            if key not in {"fuente_de_la_conversacion", "cartera_disponible"}
        })


def render_conversation(
    service: QueryService, state_key: str, *, dashboard_context: dict[str, Any] | None = None,
    source_path: str | None = None, widget_prefix: str | None = None,
) -> None:
    all_messages = st.session_state.setdefault(state_key, [])
    cohort_chat = state_key == "cohort_messages"
    dashboard = dashboard_context is not None and not cohort_chat
    prefix = widget_prefix if widget_prefix is not None else ("dashboard_" if dashboard else "")
    pending_requests = st.session_state.setdefault(f"{state_key}_pending_requests", {})
    for message in all_messages:
        message.pop("trace", None)
        message.pop("presentation", None)

    st.button(
        "Borrar conversación",
        key=f"{prefix}clear_conversation",
        on_click=_clear_conversation,
        args=(state_key, prefix),
    )

    st.caption(
        "El historial y los archivos cargados se conservan solo durante esta "
        "sesión; «Borrar conversación» los elimina."
    )
    files = _render_file_uploads(prefix)
    source_id = conversation_source_id(source_path, dashboard_context, files)
    messages = [
        message for message in all_messages
        if message.get("source_id") == source_id
    ]
    source_changed = any(
        message.get("source_id") != source_id for message in all_messages
    )
    if source_changed:
        st.info(
            "Cambió la fuente o el contexto. Para evitar mezclar datos, el "
            "historial anterior no se usará en esta conversación."
        )
    suggestions_slot = st.empty()
    suggested_question = None
    if not messages:
        st.info(
            "Escribe una pregunta sobre la vista actual."
            if dashboard or cohort_chat else
            "Empieza con una pregunta, por ejemplo: «¿Qué cosechas tienen la mayor tasa de morosidad?»"
        )
        suggestion_group = (
            "cohort" if cohort_chat else "dashboard" if dashboard else "portfolio"
        )
        with suggestions_slot.container():
            suggested_question = st.pills(
                "Preguntas sugeridas",
                SUGGESTED_QUESTIONS[suggestion_group],
                key=f"{prefix}suggested_questions_{source_id[:8]}",
                selection_mode="single",
                width="stretch",
                wrap=True,
            )

    history = st.container(height=400)
    for index, message in enumerate(messages):
        with history.chat_message(message["role"]):
            content = message["content"]
            if message["role"] == "assistant":
                content = display_answer(content)
            st.markdown(content)
            if chart := message.get("chart"):
                render_response_chart(chart)
            if message["role"] == "assistant":
                for warning in message.get("validation_warnings", []):
                    st.warning(warning)
                if message.get("validation_notice"):
                    st.caption(message["validation_notice"])
                if message.get("context_notice"):
                    st.info(message["context_notice"])
                if message.get("artifact"):
                    st.success("El archivo solicitado está listo para descargar.")
                _render_artifact_download(
                    message, index, prefix, source_id
                )
                render_call_metrics(
                    message.get("ollama_calls", []), message.get("processing_scope", {})
                )

    prompt = st.chat_input(
        "Pregunta sobre estas predicciones de morosidad" if cohort_chat else
        "Pregunta sobre los datos del panel" if dashboard else
        "Por ejemplo: Compara cosechas recientes por tasa de morosidad",
        key=f"{prefix}chat_input",
    )
    prompt = prompt or suggested_question
    if not prompt:
        return
    suggestions_slot.empty()
    try:
        request, context_omitted = build_agent_request(
            prompt, all_messages, source_id, files, dashboard_context
        )
    except ValueError as error:
        st.error(str(error))
        return

    pending_task = pending_requests.get(source_id)
    if pending_task:
        artifact_question = "\n".join(
            [pending_task["question"], *pending_task.get("clarifications", []), prompt]
        )
    else:
        artifact_question = prompt
    all_messages.append({
        "role": "user",
        "content": prompt,
        "source_id": source_id,
        "attachment_names": [file.name for file in files],
    })
    scope = processing_scope(request)
    with history.chat_message("user"):
        st.markdown(prompt)
    with history.chat_message("assistant"), collect_call_metrics() as call_metrics:
        with st.spinner("Analizando tu consulta y preparando la respuesta..."):
            try:
                result = asyncio.run(service.query(request))
                answer = display_answer(result["final_answer"])
                if not answer:
                    st.warning("El agente no generó una respuesta.")
                    return
                findings = result.get("research_findings")
                if not isinstance(findings, dict):
                    raise ValueError("El agente devolvió resultados de investigación no válidos.")
                tool_results = findings.get("tool_results")
                if not isinstance(tool_results, list) or any(
                    not isinstance(call, dict) for call in tool_results
                ):
                    raise ValueError("El agente devolvió resultados de herramientas no válidos.")
                scope["consultas_herramientas"] = [
                    {
                        "herramienta": call.get("tool"),
                        "filtros_y_periodos": {
                            key: value for key, value in call.get("arguments", {}).items()
                            if key in {
                                "filters", "baseline_vintage", "comparison_vintage", "mob",
                                "group_by", "metric", "limit", "minimum_accounts",
                            }
                        },
                        "estado": (
                            "error" if isinstance(call.get("result"), dict)
                            and "error" in call["result"] else "resultado"
                        ),
                    }
                    for call in tool_results
                    if isinstance(call.get("arguments"), dict)
                ]
                if (
                    dashboard_context
                    and dashboard_context.get("tipo") == "prediccion_morosidad_cohortes"
                ) or any(
                    call.get("tool") == "predecir_morosidad"
                    for call in tool_results
                ):
                    answer = (
                        "**Estas predicciones estiman morosidad a MOB 6; no son "
                        "detecciones de fraude ni decisiones operativas.**\n\n" + answer
                    )
                elif (dashboard_context and dashboard_context.get("tipo") == "deteccion_fraude_c45") or any(
                    call.get("tool") == "detectar_fraude" for call in tool_results
                ):
                    answer = (
                        "**Las clasificaciones son resultados del modelo C4.5; no "
                        "confirman fraude ni sustituyen una revisión operativa.**\n\n" + answer
                    )
                chart = build_response_chart(
                    tool_results,
                    prompt, KPI_LABELS, NON_PERCENTAGE_METRICS,
                )
                if chart and chart.get("y") in {
                    label for metric, label in KPI_LABELS.items()
                    if metric not in NON_PERCENTAGE_METRICS
                }:
                    chart = {**chart, "unit": "%"}
                chart_spec = result.get("chart_spec")
                needs_clarification = result.get("needs_clarification", False)
                artifact_type = result.get("artifact_type")
                explicit_artifact_type = (
                    requested_artifact_type(prompt)
                    or requested_artifact_type(artifact_question)
                )
                csv_only = requests_csv_export(prompt) and requested_artifact_type(prompt) is None
                previous_evidence = None
                if (
                    explicit_artifact_type == "xlsx" and not tool_results
                    and _references_previous_results(prompt) and messages
                    and messages[-1].get("role") == "assistant"
                    and not messages[-1].get("needs_clarification")
                ):
                    previous_evidence = messages[-1]
                    if chart is None and isinstance(previous_evidence.get("chart"), dict):
                        chart = previous_evidence["chart"]
                        if previous_evidence.get("chart_from_file"):
                            chart_spec = previous_evidence.get("chart_spec")
                chart_source = None
                if (
                    chart is None and not tool_results and _is_chart_reformat_request(prompt)
                    and messages and messages[-1].get("role") == "assistant"
                    and not messages[-1].get("needs_clarification")
                    and isinstance(messages[-1].get("chart"), dict)
                ):
                    chart = vintage_bar_chart(messages[-1]["chart"])
                    if chart is not None:
                        chart = {
                            **chart,
                            "source_notice": "Se reutilizaron los resultados de la consulta anterior.",
                        }
                        chart_source = messages[-1]
                        if explicit_artifact_type == "xlsx":
                            previous_evidence = chart_source
                        needs_clarification = False
                        if _answer_requests_clarification(answer):
                            answer = "La gráfica utiliza los resultados de la consulta anterior."
                chart_error = None
                if chart_spec is not None and files:
                    try:
                        chart = build_uploaded_file_chart(files, chart_spec)
                    except ValueError as error:
                        chart_error = error
                if chart is None and chart_error is None and files and (
                    explicit_artifact_type == "xlsx" or artifact_type == "xlsx"
                ):
                    chart = infer_uploaded_file_chart(files)
                    if chart:
                        chart_spec = {"kind": chart["kind"], "x": chart["x"], "y": chart["y"]}
                validation_warnings = validate_portfolio_response(
                    prompt, answer,
                    chart_source.get("chart_evidence", []) if chart_source else tool_results,
                    chart if chart_spec is None or not files else None,
                )
                if chart and chart.get("warning"):
                    validation_warnings.append(chart["warning"])
                if chart_source:
                    for warning in (
                        *chart_source.get("validation_warnings", []),
                        *chart_source.get("evidence_warnings", []),
                    ):
                        if isinstance(warning, str) and warning not in validation_warnings:
                            validation_warnings.append(warning)
                if chart_error or (_requests_chart(prompt) and chart is None):
                    needs_clarification = True
                    artifact_type = None
                    chart_spec = None
                    answer += (
                        "\n\nNo pude crear la gráfica con los datos disponibles. "
                        + (
                            "Indica qué columna usar como categoría y cuál como valor."
                            if files else
                            "Vuelve a solicitar el indicador, las cosechas y el MOB "
                            "para consultar los resultados necesarios."
                        )
                    )
                    st.warning(
                        str(chart_error)
                        if chart_error
                        else "La consulta no produjo datos compatibles con una gráfica."
                    )
                has_research_evidence = any(
                    call.get("result")
                    and not (
                        isinstance(call.get("result"), dict)
                        and call["result"].get("error")
                    )
                    for call in tool_results
                )
                has_available_evidence = (
                    chart is not None or bool(files) or has_research_evidence
                    or bool(previous_evidence and previous_evidence.get("export_rows"))
                )
                if (
                    needs_clarification
                    and explicit_artifact_type
                    and has_available_evidence
                    and chart_error is None
                    and not (_requests_chart(prompt) and chart is None)
                    and not _answer_requests_clarification(answer)
                ):
                    needs_clarification = False
                if csv_only:
                    needs_clarification = False
                if needs_clarification:
                    artifact_type = None
                    if pending_task:
                        clarifications = [
                            *pending_task.get("clarifications", []), prompt
                        ]
                        original_question = pending_task["question"]
                    else:
                        clarifications = []
                        original_question = prompt
                    pending_requests[source_id] = {
                        "question": original_question,
                        "clarifications": clarifications,
                    }
                else:
                    pending_requests.pop(source_id, None)
                    if explicit_artifact_type:
                        artifact_type = explicit_artifact_type
                        if requested_artifact_type(prompt):
                            artifact_question = prompt
                    else:
                        artifact_type = (
                            requested_artifact_type(artifact_question) or artifact_type
                        )
                if csv_only:
                    artifact_type = None
                    answer += (
                        "\n\nLa exportación CSV ya no está disponible en este chat. "
                        "Solicita un Excel para incluir datos, gráfica y hallazgos."
                    )

                message = {
                    "role": "assistant",
                    "content": answer,
                    "question": prompt,
                    "chart": chart,
                    "source_id": source_id,
                    "needs_clarification": needs_clarification,
                    "validation_warnings": validation_warnings,
                    "export_rows": rows_for_export(tool_results, [], chart),
                    "chart_from_file": chart_spec is not None and bool(files),
                    "chart_spec": chart_spec if files else None,
                    "chart_evidence": (
                        chart_source.get("chart_evidence", []) if chart_source else [
                            call for call in tool_results if call.get("tool") in ANALYTICAL_TOOLS
                        ]
                    ),
                    "ollama_calls": call_metrics,
                    "processing_scope": scope,
                }
                if any(call.get("tool") in ANALYTICAL_TOOLS for call in tool_results):
                    message["validation_notice"] = (
                        "Comprobación parcial de indicadores, porcentajes y períodos; "
                        "no verifica todas las cifras ni la interpretación del texto."
                    )
                elif chart_source and isinstance(chart_source.get("validation_notice"), str):
                    message["validation_notice"] = chart_source["validation_notice"]
                if context_omitted:
                    message["context_notice"] = (
                        "Parte del historial, del contexto del panel o de los "
                        "archivos adjuntos se recortó para respetar el límite de "
                        "contexto. Si falta un dato necesario, vuelve a compartirlo."
                    )
                elif chart_source and isinstance(chart_source.get("context_notice"), str):
                    message["context_notice"] = chart_source["context_notice"]
                evidence_warnings = []
                if findings.get("dictionary_warning"):
                    evidence_warnings.append(str(findings["dictionary_warning"]))
                if any(
                    isinstance(call.get("result"), dict) and "error" in call["result"]
                    for call in tool_results
                ):
                    evidence_warnings.append(
                        "No se pudieron obtener todos los resultados; la respuesta podría estar incompleta."
                    )
                for file in files:
                    if file.truncated:
                        evidence_warnings.append(
                            f"El contenido o las filas de «{file.name}» se recortaron por límites de procesamiento."
                        )
                message["evidence_warnings"] = evidence_warnings
                all_messages.append(message)
                if artifact_type:
                    try:
                        artifact_label = ARTIFACT_DOWNLOADS[artifact_type][0]
                        generation_label = artifact_label.removeprefix("Descargar ")
                        artifact_answer = _remove_unavailable_artifact_claims(answer)
                        if previous_evidence and artifact_type == "xlsx":
                            previous_answer = previous_evidence.get("content")
                            if isinstance(previous_answer, str) and previous_answer.strip():
                                artifact_answer = _remove_unavailable_artifact_claims(previous_answer)
                        artifact_warnings = list(validation_warnings)
                        artifact_warnings.extend(evidence_warnings)
                        if previous_evidence:
                            artifact_warnings.extend(
                                warning for warning in previous_evidence.get("validation_warnings", [])
                                if isinstance(warning, str) and warning not in artifact_warnings
                            )
                            for notice_key in ("validation_notice", "context_notice"):
                                notice = previous_evidence.get(notice_key)
                                if isinstance(notice, str) and notice not in artifact_warnings:
                                    artifact_warnings.append(notice)
                            artifact_warnings.extend(
                                warning for warning in previous_evidence.get("evidence_warnings", [])
                                if isinstance(warning, str) and warning not in artifact_warnings
                            )
                        for notice_key in ("validation_notice", "context_notice"):
                            notice = message.get(notice_key)
                            if isinstance(notice, str):
                                artifact_warnings.append(notice)
                        with st.spinner(f"Generando {generation_label}..."):
                            message["artifact"] = _make_artifact(
                                service,
                                artifact_type,
                                artifact_question,
                                artifact_answer,
                                chart,
                                chart_spec,
                                tool_results,
                                files,
                                artifact_warnings,
                                previous_evidence.get("export_rows") if previous_evidence else None,
                            )
                        if not previous_evidence:
                            answer = artifact_answer
                        message["content"] = answer
                    except (
                        RuntimeError,
                        ValueError,
                        KeyError,
                        OSError,
                        requests.exceptions.RequestException,
                    ) as error:
                        st.error(f"No se pudo generar el archivo: {error}")
                st.markdown(answer)
                render_research_notices(findings)
                for warning in validation_warnings:
                    st.warning(warning)
                if message.get("validation_notice"):
                    st.caption(message["validation_notice"])
                if chart:
                    render_response_chart(chart)
                if message.get("context_notice"):
                    st.info(message["context_notice"])
                if message.get("artifact"):
                    st.success("El archivo solicitado está listo para descargar.")
                _render_artifact_download(
                    message, len(messages), prefix, source_id
                )
            except (RuntimeError, ValueError, KeyError, requests.exceptions.RequestException) as error:
                show_error(error)
            finally:
                render_call_metrics(call_metrics, scope)


st.set_page_config(
    page_title="ObsAgent | Análisis de cartera",
    page_icon=":material/monitoring:",
    layout="wide",
)
st.logo(BytesIO(banamex_logo_png()), size="large")
hero_style, hero_markup = (
    """
    <style>
    .obs-hero {
        background:
            radial-gradient(ellipse at 92% 10%, rgba(230, 0, 60, 0.22), transparent 34%),
            linear-gradient(120deg, #071522, #0B2030);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 26px;
        color: #FFFFFF;
        padding: 2rem;
        margin-bottom: 1.5rem;
        box-shadow: 0 18px 48px rgba(7, 21, 34, 0.14);
    }
    .obs-hero__brand {
        align-items: center;
        display: flex;
        margin-bottom: 1.35rem;
    }
    .obs-hero__product {
        color: #DDE6E4;
        font-size: 0.8rem;
        font-weight: 600;
    }
    .obs-hero__label {
        color: #80F4DC;
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
    }
    .obs-hero h1 {
        color: #FFFFFF;
        font-size: clamp(2rem, 4vw, 3.2rem);
        letter-spacing: -0.035em;
        line-height: 1.1;
        margin: 0.5rem 0;
        padding: 0;
    }
    .obs-hero p {
        color: #DDE6E4;
        margin: 0;
        max-width: 42rem;
    }
    @media (prefers-reduced-motion: no-preference) {
        .obs-hero {
            animation: obs-hero-enter 220ms ease-out;
        }
        @keyframes obs-hero-enter {
            from { opacity: 0.85; transform: translateY(4px); }
            to { opacity: 1; transform: translateY(0); }
        }
    }
    </style>
    <header class="obs-hero">
        <div class="obs-hero__brand">
            <span class="obs-hero__product">ObsAgent · Inteligencia de cartera</span>
        </div>
        <div class="obs-hero__label">Claridad en la complejidad</div>
        <h1>Claridad para decidir. Inteligencia para actuar.</h1>
        <p>Explora tu cartera y convierte los datos en respuestas basadas en evidencia.</p>
    </header>
    """
).split("</style>", 1)
st.markdown(f"{hero_style}</style>", unsafe_allow_html=True)
hero_slot = st.empty()
hero_slot.markdown(hero_markup, unsafe_allow_html=True)

default_path = os.getenv("OBSAGENT_CHROMA_PATH", str(DEFAULT_CHROMA_PATH))
chroma_path = default_path

try:
    service = get_service(chroma_path)
except (RuntimeError, ValueError, requests.exceptions.RequestException) as error:
    show_error(error)
    st.stop()

home_tab, capabilities_tab, chat_tab, dashboard_tab, cohort_tab = st.tabs(
    ["Inicio", "Cómo funciona", "Conversar con ObsAgent", "Panel de cartera", "Predicción de morosidad"],
    on_change="rerun",
    key="obsagent_tabs",
)
if not home_tab.open:
    hero_slot.empty()

with home_tab:
    st.badge("Inteligencia de cartera", icon=":material/analytics:", color="blue")
    st.subheader("Tu espacio de inteligencia de cartera")
    st.caption(
        "Explora indicadores, plantea preguntas y genera informes de cartera."
    )
    explain, ask, explore, detect = st.columns(4)
    with explain:
        with st.container(border=True, height="stretch"):
            st.markdown("### :material/fact_check: Entiende el proceso")
            st.caption(
                "Conoce las herramientas disponibles y los límites del flujo actual."
            )
            st.button(
                "Ver capacidades",
                key="home_capabilities",
                on_click=select_view,
                args=("Cómo funciona",),
                icon=":material/arrow_forward:",
                width="stretch",
            )
    with ask:
        with st.container(border=True, height="stretch"):
            st.markdown("### :material/forum: Pregunta al agente")
            st.caption(
                "Analiza segmentos y cosechas con herramientas de cálculo validadas."
            )
            st.button(
                "Iniciar análisis",
                key="home_chat",
                on_click=select_view,
                args=("Conversar con ObsAgent",),
                icon=":material/arrow_forward:",
                width="stretch",
            )
    with explore:
        with st.container(border=True, height="stretch"):
            st.markdown("### :material/monitoring: Explora la cartera")
            st.caption(
                "Consulta indicadores, compara cosechas y visualiza su distribución."
            )
            st.button(
                "Abrir panel",
                key="home_dashboard",
                on_click=select_view,
                args=("Panel de cartera",),
                type="primary",
                icon=":material/arrow_forward:",
                width="stretch",
            )
    with detect:
        with st.container(border=True, height="stretch"):
            st.markdown("### :material/monitoring: Predice morosidad")
            st.caption(
                "Predice morosidad a MOB 6 con el árbol de decisión ajustado."
            )
            st.button(
                "Analizar cohortes",
                key="home_cohort_prediction",
                on_click=select_view,
                args=("Predicción de morosidad",),
                icon=":material/arrow_forward:",
                width="stretch",
            )
    st.caption(
        "El panel consulta agregados locales. El chat requiere Ollama; "
        "los tiempos dependen del modelo y del volumen consultado."
    )

with chat_tab:
    st.subheader("Analiza tu cartera", icon=":material/forum:")
    st.caption(
        "Consulta indicadores, compara cosechas o explora segmentos. "
        "ObsAgent te ayuda a analizar tu cartera."
    )
    if chat_tab.open:
        render_conversation(service, "obsagent_messages", source_path=chroma_path)

with capabilities_tab:
    st.subheader("Capacidades del agente")
    st.caption(
        "La disponibilidad de una herramienta no garantiza que el modelo la use "
        "en cada consulta."
    )
    left, right = st.columns(2)
    with left:
                with st.container(border=True):
                    st.markdown("### :material/build: Herramientas disponibles")
                    st.caption(
                        "El modelo selecciona herramientas; Python valida los argumentos "
                        "y calcula los indicadores con los agregados de ChromaDB."
                    )
                    for tool in service.available_tools():
                        name = tool["name"]
                        label = TOOL_LABELS.get(name, name)
                        if name in DOCUMENTED_TOOLS:
                            url = f"{REPOSITORY_URL}/README.md#agent-responsibilities:~:text={quote(name)}"
                            st.markdown(f"**[{label}]({url})**")
                        else:
                            st.markdown(f"**{label}**")
                        st.caption(tool["description"])
    with right:
                with st.container(border=True):
                    st.markdown("### :material/route: Flujo multiagente")
                    st.write(
                        "El orquestador coordina al investigador y al redactor. "
                        "El redactor añade una llamada al modelo."
                    )
                    st.markdown("### :material/menu_book: Diccionario de variables")
                    st.write(
                        "El agente recibe definiciones breves y puede consultar otras "
                        "del diccionario local. Son contexto, no una validación de datos. "
                        "Las definiciones se envían al servidor Ollama configurado."
                    )
                    st.markdown("### :material/menu_book: Guías del repositorio")
                    st.write(
                        "El agente puede consultar estas guías durante una respuesta. "
                        "Consultar una guía no implementa ni ejecuta sus acciones. "
                        "El contenido consultado se envía al servidor Ollama configurado."
                    )
                    if capabilities_tab.open:
                        for skill in available_skill_guides():
                            state = {
                                "guide_only": "guía disponible",
                                "empty": "guía vacía",
                                "missing": "guía ausente",
                            }[skill["status"]]
                            name = skill["name"]
                            label = SKILL_LABELS.get(name, name)
                            if skill["status"] != "missing":
                                url = f"{REPOSITORY_URL}/SKILLS/{quote(SKILL_FILES[name])}"
                                label = f"[{label}]({url})"
                            st.caption(f"{label}: {state}")
                    st.markdown("### :material/shield: Límites")
                    st.write(
                        "El modelo puede equivocarse, elegir una herramienta incorrecta "
                        "o responder sin usar ninguna. Contrasta la respuesta con el "
                        "indicador, periodo y filtros solicitados."
                    )

with cohort_tab:
    if cohort_tab.open:
        st.subheader("Predicción de morosidad a MOB 6", icon=":material/monitoring:")
        st.caption(
            "Carga un CSV con las variables de cohorte del árbol ajustado. "
            "Si incluye `delinquency_at_mob6`, esa columna se conserva en la "
            "descarga, pero no se usa para predecir."
        )
        if not DEFAULT_MODEL_PATH.is_file():
            st.warning(
                "No se encontró el árbol ajustado requerido en "
                f"`{DEFAULT_MODEL_PATH}`."
            )
        uploaded_file = st.file_uploader(
            "CSV de cohortes",
            type=["csv"],
            key="cohort_prediction_csv",
        )
        upload_id = uploaded_file.file_id if uploaded_file is not None else None
        if st.session_state.get("cohort_upload_id") != upload_id:
            st.session_state["cohort_upload_id"] = upload_id
            st.session_state.pop("cohort_prediction_result", None)
            st.session_state.pop("cohort_prediction_csv_result", None)
            st.session_state.pop("cohort_path_selection", None)
        if uploaded_file is not None and st.button(
            "Predecir morosidad", key="run_cohort_prediction"
        ):
            st.session_state.pop("cohort_prediction_result", None)
            st.session_state.pop("cohort_prediction_csv_result", None)
            st.session_state.pop("cohort_path_selection", None)
            try:
                with st.spinner("Calculando predicciones de morosidad..."):
                    predictions = predict_cohorts(uploaded_file)
                    total = len(predictions)
                    predictions.insert(0, "cohort_number", range(1, total + 1))
                    predicted_delinquency = int(
                        predictions["predicted_delinquency_at_mob6"].eq(1).sum()
                    )
                    preview_columns = [
                        "cohort_number",
                        *FEATURES,
                        "predicted_delinquency_at_mob6",
                        "probability_delinquency_at_mob6",
                    ]
                    preview = predictions.sort_values(
                        "probability_delinquency_at_mob6",
                        ascending=False,
                        kind="stable",
                    ).head(20)[preview_columns]
                    result = {
                        "tipo": "prediccion_morosidad_cohortes",
                        "modelo": "Árbol de decisión ajustado",
                        "objetivo": TARGET,
                        "aviso": (
                            "Las predicciones estiman morosidad a MOB 6; no son "
                            "detecciones de fraude ni decisiones operativas."
                        ),
                        "cohortes_analizadas": total,
                        "resumen": {
                            "morosidad_predicha": predicted_delinquency,
                            "sin_morosidad_predicha": total - predicted_delinquency,
                        },
                        "resultados": [
                            {
                                key: value.item() if hasattr(value, "item") else value
                                for key, value in row.items()
                            }
                            for row in preview.to_dict(orient="records")
                        ],
                    }
                    report = predictions.to_csv(index=False).encode("utf-8-sig")
                    st.session_state["cohort_prediction_result"] = result
                    st.session_state["cohort_prediction_csv_result"] = report
            except (OSError, RuntimeError, ValueError) as error:
                st.error(f"No se pudo predecir la morosidad: {error}")

        cohort_result = st.session_state.get("cohort_prediction_result")
        if cohort_result:
            st.warning(cohort_result["aviso"])
            summary = cohort_result["resumen"]
            st.write(
                f'Cohortes analizadas: {cohort_result["cohortes_analizadas"]:,}. '
                f'Con morosidad predicha: {summary["morosidad_predicha"]:,}; '
                f'sin morosidad predicha: {summary["sin_morosidad_predicha"]:,}.'
            )
            st.caption(
                "Se muestran hasta 20 cohortes, ordenadas por probabilidad "
                "predicha descendente; los empates conservan el orden del archivo. "
                "La puntuación no necesariamente está calibrada."
            )
            report = st.session_state.get("cohort_prediction_csv_result")
            if report is not None:
                st.download_button(
                    "Descargar todas las predicciones",
                    data=report,
                    file_name="predicciones_morosidad_mob6.csv",
                    mime="text/csv",
                    key="download_cohort_predictions",
                )
            st.dataframe(
                cohort_result["resultados"],
                hide_index=True,
                alt="Predicciones de morosidad a MOB 6 por cohorte",
            )
            result_rows = cohort_result["resultados"]
            selected_index = st.selectbox(
                "Selecciona una cohorte para ver su ruta",
                options=range(len(result_rows)),
                format_func=lambda index: (
                    f"Cohorte {result_rows[index]['cohort_number']} | "
                    f"Vintage {result_rows[index]['VINTAGE']} | "
                    f"{result_rows[index]['PRODUCT']}"
                ),
                key="cohort_path_selection",
            )
            selected_cohort = result_rows[selected_index]
            st.subheader(
                f"Ruta de decisión: cohorte {selected_cohort['cohort_number']}"
            )
            st.caption(
                "En condiciones categóricas, 1/0 indica si la categoría "
                "seleccionada coincide."
            )
            try:
                decision = explain_cohort_prediction({
                    feature: selected_cohort[feature] for feature in FEATURES
                })
                path_text = "\n".join(
                    (
                        f"{index}. {step['feature']}: {step['value']:g} "
                        f"{step['operator']} {step['threshold']:g} "
                        f"-> rama {step['branch']}"
                    )
                    for index, step in enumerate(decision["steps"], start=1)
                )
                st.code(path_text or "El árbol llegó directamente a una hoja.")
                prediction_label = (
                    "morosidad predicha"
                    if decision["predicted_delinquency_at_mob6"] == 1
                    else "sin morosidad predicha"
                )
                st.write(
                    f"Resultado: {prediction_label}; probabilidad predicha de "
                    f"morosidad a MOB 6: "
                    f"{decision['probability_delinquency_at_mob6']:.1%}."
                )
            except (OSError, RuntimeError, ValueError) as error:
                st.error(f"No se pudo obtener la ruta de decisión: {error}")
            chat_context = {
                "tipo": cohort_result["tipo"],
                "modelo": cohort_result["modelo"],
                "objetivo": cohort_result["objetivo"],
                "cohortes_analizadas": cohort_result["cohortes_analizadas"],
                "resumen": summary,
                "alcance": (
                    "Hasta 20 cohortes con mayor probabilidad predicha, ordenadas "
                    "de forma estable. La columna objetivo de entrada, si existía, "
                    "no se usó como predictor."
                ),
                "priorizadas": [
                    {
                        "vintage": row["VINTAGE"],
                        "predicted_mob6": row["predicted_delinquency_at_mob6"],
                        "probability_mob6": row["probability_delinquency_at_mob6"],
                    }
                    for row in cohort_result["resultados"]
                ],
            }
            render_conversation(
                service,
                "cohort_messages",
                dashboard_context=chat_context,
                source_path=f"prediccion_morosidad:{upload_id}",
                widget_prefix="cohort_",
            )

with dashboard_tab:
    st.subheader("Resumen de cartera", icon=":material/monitoring:")
    st.caption("Selecciona un indicador y explora su distribución por cosecha.")
    if dashboard_tab.open:
        st.button(
            "Abrir predictor de morosidad",
            key="dashboard_cohort_prediction",
            on_click=select_view,
            args=("Predicción de morosidad",),
            help="Predecir morosidad a MOB 6 para cohortes.",
        )
        try:
            dashboard_snapshot = load_dashboard_snapshot(chroma_path)
            cohorts = dashboard_snapshot["cohorts"]
            if not cohorts:
                st.info("No hay datos agregados disponibles para el panel.")
                st.stop()

            segment_filters: dict[str, str] = {}
            dimensions = dashboard_snapshot["dimensions"]
            with st.container(border=True):
                st.markdown("#### :material/tune: Segmentos")
                st.caption("Elige producto, canal o estrategia para acotar la vista.")
                segment_columns = st.columns(3)
                for column, (name, label) in zip(segment_columns, (
                    ("product", "Producto"), ("channel", "Canal"), ("strategy", "Estrategia"),
                )):
                    with column:
                        selected = st.selectbox(
                            label, options=[None, *dimensions[name]],
                            format_func=lambda value: "Todos" if value is None else value,
                            key=f"dashboard_segment_{name}",
                        )
                    if selected is not None:
                        segment_filters[name] = selected
            if segment_filters:
                cohorts = load_dashboard_cohorts(chroma_path, tuple(sorted(segment_filters.items())))
                if not cohorts:
                    st.warning("No hay datos para la combinación de segmentos seleccionada.")
                    st.stop()

            with st.container(border=True):
                st.markdown("#### :material/filter_alt: Ajusta la vista")
                left, right = st.columns(2)
                with left:
                    selected_metric = st.selectbox(
                        "Indicador",
                        options=list(KPI_LABELS),
                        format_func=lambda metric: KPI_LABELS[metric],
                        key="dashboard_metric",
                    )
                    vintage = st.selectbox(
                        "Cosecha",
                        options=[None, *sorted({row["vintage"] for row in cohorts})],
                        format_func=lambda value: "Todas" if value is None else str(value),
                        key="dashboard_vintage",
                    )
                with right:
                    mob = st.selectbox(
                        "Mes en libros (MOB)",
                        options=[
                            None,
                            *sorted({
                                row["mob"] for row in cohorts
                                if vintage is None or row["vintage"] == vintage
                            }),
                        ],
                        format_func=lambda value: "Todos" if value is None else str(value),
                        key="dashboard_mob",
                    )
                    descending = st.selectbox(
                        "Orden de cosechas",
                        options=[True, False],
                        format_func=lambda highest_first: (
                            "Mayor a menor" if highest_first else "Menor a mayor"
                        ),
                        key="dashboard_order",
                    )

            selected_rows = [
                row for row in cohorts
                if (vintage is None or row["vintage"] == vintage)
                and (mob is None or row["mob"] == mob)
            ]
            kpi_result = combine_cohort_summaries(selected_rows)
            value = kpi_result["metrics"][selected_metric]
            accounts = kpi_result["measures"]["accounts"]
            st.markdown("#### Cartera seleccionada")
            st.caption(
                f"Cosecha: {vintage if vintage is not None else 'todas'} "
                f"| Mes en libros (MOB): {mob if mob is not None else 'todos'}"
            )
            kpi_column, account_column = st.columns(2)
            with kpi_column:
                with st.container(border=True, height="stretch"):
                    st.metric(
                        KPI_LABELS[selected_metric],
                        display_metric(value, selected_metric),
                    )
            with account_column:
                with st.container(border=True, height="stretch"):
                    st.metric("Cuentas analizadas", f"{accounts:,.0f}")
            if mob is None:
                st.caption(
                    "Las cuentas se suman entre meses en libros; no representan "
                    "necesariamente cuentas únicas."
                )

            coverage_gaps = []
            for cohort_vintage in sorted({row["vintage"] for row in cohorts}):
                observed = sorted({row["mob"] for row in cohorts if row["vintage"] == cohort_vintage})
                if any(right - left > 1 for left, right in zip(observed, observed[1:])):
                    coverage_gaps.append(cohort_vintage)
            if coverage_gaps:
                st.warning(f"Cosechas con meses intermedios faltantes: {', '.join(map(str, coverage_gaps[:10]))}.")
            minimum = None
            with st.expander("Calidad y cobertura de datos"):
                st.caption(
                    "La cobertura compara los meses intermedios observados por cosecha "
                    "dentro del segmento seleccionado; no identifica periodos faltantes fuera de ese rango."
                )
                if not coverage_gaps:
                    st.caption("No se encontraron huecos intermedios en los meses observados.")
                if st.checkbox("Definir mínimo de cuentas por cosecha", key="dashboard_minimum_enabled"):
                    minimum = st.number_input("Mínimo de cuentas por cosecha", min_value=1, value=1, step=1, key="dashboard_minimum")
                    if mob is None:
                        st.info("Selecciona un MOB para evaluar el mínimo: sumar meses no representa cuentas únicas.")
                st.caption(
                    "La revisión del CSV es manual y puede tardar. No verifica que el archivo coincida con los agregados."
                )
                if st.button("Revisar calidad del CSV local", key="dashboard_validate_csv"):
                    with st.spinner("Revisando el CSV local..."):
                        try:
                            st.session_state["dashboard_csv_quality"] = validate_local_csv()
                        except ValueError as error:
                            st.session_state.pop("dashboard_csv_quality", None)
                            st.error(str(error))
                if quality := st.session_state.get("dashboard_csv_quality"):
                    st.caption(
                        f"CSV: {quality['filas']:,} filas; {quality['filas_rechazadas']:,} rechazadas; "
                        f"{quality['duplicados_exactos']:,} duplicados exactos; "
                        f"{quality['cosechas_con_huecos_internos']:,} cosechas con huecos."
                    )
                    if quality["status"] != "checks_completed":
                        st.warning("La revisión del CSV encontró incidencias; consulta el detalle.")
                    st.json(display_value(quality))
            small_cohorts = []
            if minimum is not None and mob is not None:
                small_cohorts = [
                    row for row in selected_rows if row["measures"]["accounts"] < minimum
                ]
                if small_cohorts:
                    details = ", ".join(
                        f'{row["vintage"]}: {row["measures"]["accounts"]:,.0f}'
                        for row in small_cohorts[:10]
                    )
                    st.warning(
                        f"Cosechas por debajo del mínimo configurado ({minimum:,} cuentas) "
                        f"en MOB {mob}: {details}. Se muestran hasta 10."
                    )

            st.markdown("#### Evolución por mes en libros")
            st.caption(
                "Se muestran todos los meses disponibles para la cosecha seleccionada; "
                "el filtro MOB solo afecta a los indicadores de arriba. Si seleccionas "
                "todas las cosechas, cada línea representa una cosecha."
            )
            evolution_rows = [
                row for row in cohorts
                if vintage is None or row["vintage"] == vintage
            ]
            chart_data = [
                {
                    "MOB": row["mob"],
                    "Cosecha": str(row["vintage"]),
                    "Indicador": (
                        None if row["metrics"][selected_metric] is None
                        else row["metrics"][selected_metric]
                        * (1 if selected_metric in NON_PERCENTAGE_METRICS else 100)
                    ),
                    "Cuentas": row["measures"]["accounts"],
                }
                for row in evolution_rows
            ]
            data = alt.InlineData(values=chart_data)
            x = alt.X("MOB:Q", title="Mes en libros (MOB)", axis=alt.Axis(format="d"))
            color = alt.Color("Cosecha:N", title="Cosecha")
            left_chart, right_chart = st.columns(2)
            with left_chart:
                st.markdown(f"##### {KPI_LABELS[selected_metric]} por MOB")
                if any(row["Indicador"] is not None for row in chart_data):
                    unit = (
                        KPI_LABELS[selected_metric]
                        if selected_metric in NON_PERCENTAGE_METRICS
                        else f"{KPI_LABELS[selected_metric]} (puntos porcentuales)"
                    )
                    chart = alt.Chart(data, mark=alt.MarkDef(type="line", point=True)).encode(
                        x=x,
                        y=alt.Y("Indicador:Q", title=unit),
                        color=color,
                        tooltip=["Cosecha:N", "MOB:Q", "Indicador:Q"],
                    )
                    st.altair_chart(
                        chart,
                        width="stretch",
                        alt=f"{KPI_LABELS[selected_metric]} por mes en libros y cosecha",
                    )
                else:
                    st.info("Este indicador no tiene valores para las cosechas seleccionadas.")
            with right_chart:
                st.markdown("##### Cuentas por MOB")
                chart = alt.Chart(data, mark=alt.MarkDef(type="line", point=True)).encode(
                    x=x,
                    y=alt.Y("Cuentas:Q", title="Cuentas"),
                    color=color,
                    tooltip=["Cosecha:N", "MOB:Q", "Cuentas:Q"],
                )
                st.altair_chart(
                    chart,
                    width="stretch",
                    alt="Cuentas por mes en libros y cosecha",
                )
                st.caption("Las cuentas son observaciones por mes, no cuentas únicas acumuladas.")

            st.markdown("#### Comparar cosechas")
            comparison_vintages = st.multiselect(
                "Cosechas a comparar",
                options=sorted({row["vintage"] for row in cohorts}),
                key="dashboard_comparison_vintages",
                help="Selecciona al menos dos cosechas; la primera es la referencia.",
            )
            comparison_context: dict[str, Any] | None = None
            if len(comparison_vintages) >= 2:
                mobs_by_vintage = [
                    {row["mob"] for row in cohorts if row["vintage"] == cohort_vintage}
                    for cohort_vintage in comparison_vintages
                ]
                common_mobs = sorted(set.intersection(*mobs_by_vintage))
                if not common_mobs:
                    st.warning("Las cosechas seleccionadas no tienen meses en libros en común.")
                else:
                    default_mob = mob if mob in common_mobs else common_mobs[-1]
                    comparison_mob = st.selectbox(
                        "Mes en libros común",
                        common_mobs, index=common_mobs.index(default_mob),
                        key="dashboard_comparison_mob",
                    )
                    comparison_rows = [
                        next(row for row in cohorts if row["vintage"] == cohort_vintage and row["mob"] == comparison_mob)
                        for cohort_vintage in comparison_vintages
                    ]
                    reference = comparison_rows[0]["metrics"][selected_metric]
                    comparisons = []
                    for row in comparison_rows:
                        metric_value = row["metrics"][selected_metric]
                        delta = None if metric_value is None or reference is None else metric_value - reference
                        comparisons.append({
                            "cosecha": row["vintage"], "valor": metric_value,
                            "diferencia": delta, "cuentas": row["measures"]["accounts"],
                        })
                    delta_label = (
                        "Diferencia respecto a referencia"
                        if selected_metric in NON_PERCENTAGE_METRICS
                        else "Diferencia respecto a referencia (puntos porcentuales)"
                    )
                    st.caption(
                        f"Referencia: cosecha {comparison_vintages[0]}. Todas las filas usan "
                        f"el MOB {comparison_mob} y los filtros de segmento seleccionados."
                    )
                    st.dataframe(
                        [{
                            "Cosecha": row["cosecha"],
                            KPI_LABELS[selected_metric]: display_metric(row["valor"], selected_metric),
                            delta_label: (
                                "No disponible" if row["diferencia"] is None
                                else f'{row["diferencia"] * (1 if selected_metric in NON_PERCENTAGE_METRICS else 100):+.2f}'
                            ),
                            "Cuentas": row["cuentas"],
                        } for row in comparisons],
                        hide_index=True,
                        alt="Comparación de cosechas en el mismo mes en libros",
                    )
                    comparison_curve = [
                        {
                            "Mes en libros": row["mob"], "Cosecha": str(row["vintage"]),
                            "Indicador": (
                                None if row["metrics"][selected_metric] is None
                                else row["metrics"][selected_metric] * (
                                    1 if selected_metric in NON_PERCENTAGE_METRICS else 100
                                )
                            ),
                        }
                        for row in cohorts
                        if row["vintage"] in comparison_vintages
                    ]
                    if any(row["Indicador"] is not None for row in comparison_curve):
                        st.line_chart(
                            comparison_curve, x="Mes en libros", y="Indicador", color="Cosecha",
                            alt="Evolución del indicador para las cosechas seleccionadas",
                        )
                    comparison_context = {
                        "mes_en_libros": comparison_mob, "referencia": comparison_vintages[0],
                        "resultados": comparisons,
                        "alcance": "Mismo MOB y segmentos seleccionados; la gráfica usa todos los MOB disponibles.",
                    }

            rankings = [
                {
                    "vintage": cohort_vintage,
                    **combine_cohort_summaries([
                        row for row in cohorts if row["vintage"] == cohort_vintage
                    ]),
                }
                for cohort_vintage in sorted({row["vintage"] for row in cohorts})
            ]
            rankings = sorted(
                (row for row in rankings if row["metrics"][selected_metric] is not None),
                key=lambda row: row["metrics"][selected_metric],
                reverse=descending,
            )[:10]
            try:
                dashboard_excel = build_dashboard_excel(
                    KPI_LABELS[selected_metric], value, accounts, vintage, mob,
                    evolution_rows, rankings, selected_metric,
                    selected_metric not in NON_PERCENTAGE_METRICS, segment_filters,
                )
                st.download_button(
                    "Descargar Excel del panel",
                    data=dashboard_excel,
                    file_name="obsagent-panel.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dashboard_excel",
                    on_click="ignore",
                    help="No incluye la comparación interactiva de cosechas.",
                )
            except ValueError as error:
                st.error(f"No se pudo preparar el Excel del panel: {error}")
            st.markdown("#### Clasificación de cosechas")
            st.caption(
                "Las 10 principales cosechas en todos los meses en libros. Los filtros "
                "de cosecha y MOB no afectan a esta clasificación; los de segmento sí."
            )
            if not rankings:
                st.info("No hay resultados de cosechas para este indicador.")
            else:
                table_rows = [
                    {
                        "Cosecha": row["vintage"],
                        KPI_LABELS[selected_metric]: display_metric(
                            row["metrics"][selected_metric], selected_metric
                        ),
                        "Cuentas": f'{row["measures"]["accounts"]:,.0f}',
                    }
                    for row in rankings
                ]
                st.dataframe(table_rows, width="stretch", hide_index=True)

                chart_values = [
                    {
                        "Cosecha": str(row["vintage"]),
                        KPI_LABELS[selected_metric]: (
                            row["metrics"][selected_metric]
                            if selected_metric in NON_PERCENTAGE_METRICS
                            else row["metrics"][selected_metric] * 100
                        ),
                    }
                    for row in rankings
                    if row["metrics"][selected_metric] is not None
                ]
                if chart_values:
                    st.markdown(f"##### {KPI_LABELS[selected_metric]} por cosecha")
                    st.bar_chart(
                        chart_values,
                        x="Cosecha",
                        y=KPI_LABELS[selected_metric],
                        color="#005A9C",
                        alt=f'{KPI_LABELS[selected_metric]} por cosecha',
                    )
                    st.caption(
                        "Los indicadores porcentuales se muestran en puntos porcentuales; "
                        "los monetarios conservan sus unidades originales."
                    )
            dashboard_context = {
                "indicador": KPI_LABELS[selected_metric],
                "metric": selected_metric,
                "segmentos": segment_filters,
                "comparacion": comparison_context,
                "calidad": {
                    "cosechas_con_huecos_internos": coverage_gaps[:10],
                    "total_cosechas_con_huecos": len(coverage_gaps),
                    "minimo_de_cuentas": minimum,
                    "mes_en_libros": mob,
                    "cosechas_bajo_minimo": [
                        {"cosecha": row["vintage"], "cuentas": row["measures"]["accounts"]}
                        for row in small_cohorts[:10]
                    ],
                    "total_cosechas_bajo_minimo": len(small_cohorts),
                    "alcance": "Huecos dentro de los meses observados del segmento; mínimo solo con MOB seleccionado.",
                    "revision_csv": (
                        {
                            "estado": quality["status"], "filas": quality["filas"],
                            "filas_rechazadas": quality["filas_rechazadas"],
                            "duplicados_exactos": quality["duplicados_exactos"],
                            "cosechas_con_huecos_internos": quality["cosechas_con_huecos_internos"],
                            "alcance": "CSV local completo, sin validar correspondencia con los agregados.",
                        }
                        if quality else None
                    ),
                },
                "unidad": "valor monetario" if selected_metric in NON_PERCENTAGE_METRICS else "proporción (1 = 100%)",
                "resumen": {
                    "cosecha": vintage,
                    "mes_en_libros": mob,
                    "valor": value,
                    "cuentas": accounts,
                    "alcance": "Cosecha y MOB seleccionados; null significa todos. Las cuentas entre meses no son necesariamente únicas.",
                },
                "evolucion": {
                    "cosecha": vintage,
                    "alcance": "Todos los MOB de la cosecha seleccionada, o de todas si es null; el filtro MOB no aplica. Consultar los puntos mediante herramientas.",
                },
                "clasificacion": {
                    "orden": "mayor a menor" if descending else "menor a mayor",
                    "alcance": "Hasta 10 cosechas; todos los MOB y cosechas, sin aplicar los filtros seleccionados de cosecha y MOB; sí aplican los filtros de segmento.",
                    "resultados": [
                        {"cosecha": row["vintage"], "valor": row["metrics"][selected_metric],
                         "cuentas": row["measures"]["accounts"]}
                        for row in rankings
                    ],
                },
            }
            st.markdown("#### Pregúntale a ObsAgent sobre esta vista")
            st.caption(
                "Se envían al servidor Ollama configurado los filtros, el indicador, "
                "la comparación, la clasificación y los avisos visibles. La evolución completa se consulta con "
                "herramientas cuando sea necesaria."
            )
            render_conversation(
                service, "dashboard_messages", dashboard_context=dashboard_context, source_path=chroma_path
            )
        except (
            RuntimeError,
            ValueError,
            KeyError,
            requests.exceptions.RequestException,
        ) as error:
            show_error(error)
