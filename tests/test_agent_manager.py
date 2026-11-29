import asyncio
import csv
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest

from multi_agent_framework.agent_manager import (
    Agent,
    AgentRole,
    BuilderAgent,
    FraudDetectionAgent,
    MultiAgentSystem,
    OrchestratorAgent,
    ResearcherAgent,
)
from multi_agent_framework.agentlib.ollama import modelo_agente
from multi_agent_framework.fraud_detection import fraud_feature_names
from multi_agent_framework.skill_guides import available_skill_guides, read_skill_guide
from multi_agent_framework.variable_dictionary import (
    SOURCE_FIELDS,
    describe_variable,
    dictionary_context,
    load_variable_dictionary,
)


class FakeResearcher(Agent):
    def __init__(self):
        super().__init__("FakeResearcher", AgentRole.RESEARCHER)

    async def execute(self, request: str) -> dict[str, object]:
        return {
            "response": f"Respuesta con evidencia para: {request}",
            "tool_results": [],
        }


class FakeOrchestrator(Agent):
    def __init__(self, needs_research: bool = True):
        super().__init__("FakeOrchestrator", AgentRole.ORCHESTRATOR)
        self.needs_research = needs_research

    async def execute(self, request: str) -> bool:
        return self.needs_research


class FakeBuilder(Agent):
    def __init__(self):
        super().__init__("FakeBuilder", AgentRole.BUILDER)

    async def execute(self, request: str) -> str:
        return f"Respuesta personalizada: {request}"


def test_default_pipeline_runs_researcher_and_builder():
    system = MultiAgentSystem.__new__(MultiAgentSystem)
    agents: dict[AgentRole, Agent] = {
        AgentRole.ORCHESTRATOR: FakeOrchestrator(),
        AgentRole.RESEARCHER: FakeResearcher(),
        AgentRole.BUILDER: BuilderAgent(),
    }
    system._agents = agents

    with patch.object(
        BuilderAgent,
        "execute_with_decision",
        new_callable=AsyncMock,
        return_value={
            "answer": "Respuesta redactada",
            "artifact_type": None,
            "needs_clarification": False,
            "chart_spec": None,
        },
    ) as build:
        result = asyncio.run(system.execute("Compara la morosidad"))

    build.assert_awaited_once()
    assert "Respuesta con evidencia para: Compara la morosidad" in build.await_args_list[0].args[0]
    assert result["final_answer"] == "Respuesta redactada"
    assert result["artifact_type"] is None
    assert result["needs_clarification"] is False
    assert set(result["timings_ms"]) == {
        "orchestrator", "researcher", "builder", "total"
    }
    assert all(value >= 0 for value in result["timings_ms"].values())


def test_builder_receives_research_summary_without_raw_tool_payloads():
    system = MultiAgentSystem.__new__(MultiAgentSystem)
    researcher = Mock()
    researcher.execute = AsyncMock(return_value={
        "response": "La tasa es 10%.",
        "tool_results": [{
            "tool": "segment_ranking",
            "arguments": {"limit": 100},
            "result": [{"large": "raw tool payload"}],
        }],
    })
    system._agents = {
        AgentRole.ORCHESTRATOR: FakeOrchestrator(),
        AgentRole.RESEARCHER: researcher,
        AgentRole.BUILDER: BuilderAgent(),
    }

    with patch.object(
        BuilderAgent,
        "execute_with_decision",
        new_callable=AsyncMock,
        return_value={
            "answer": "Respuesta redactada",
            "artifact_type": None,
            "needs_clarification": False,
            "chart_spec": None,
        },
    ) as build:
        result = asyncio.run(system.execute("Crea una presentación PPTX"))

    builder_request = build.await_args.args[0]
    assert "La tasa es 10%." in builder_request
    assert "raw tool payload" not in builder_request
    assert "resultados_de_herramientas" not in builder_request
    assert result["research_findings"]["tool_results"][0]["tool"] == "segment_ranking"


def test_custom_builder_receives_research():
    system = MultiAgentSystem.__new__(MultiAgentSystem)
    agents: dict[AgentRole, Agent] = {
        AgentRole.ORCHESTRATOR: FakeOrchestrator(),
        AgentRole.RESEARCHER: FakeResearcher(),
        AgentRole.BUILDER: FakeBuilder(),
    }
    system._agents = agents

    result = asyncio.run(system.execute("Compare delinquency"))

    assert result["final_answer"].startswith("Respuesta personalizada:")
    assert "Respuesta con evidencia para: Compare delinquency" in result["final_answer"]


def test_empty_builder_response_fails_explicitly():
    system = MultiAgentSystem.__new__(MultiAgentSystem)
    system._agents = {
        AgentRole.ORCHESTRATOR: FakeOrchestrator(),
        AgentRole.RESEARCHER: FakeResearcher(),
        AgentRole.BUILDER: BuilderAgent(),
    }
    with patch.object(
        BuilderAgent,
        "execute_with_decision",
        new_callable=AsyncMock,
        return_value={
            "answer": "",
            "artifact_type": None,
            "needs_clarification": False,
            "chart_spec": None,
        },
    ):
        try:
            asyncio.run(system.execute("Consulta"))
        except RuntimeError as error:
            assert "redactor" in str(error)
        else:
            raise AssertionError("An empty builder response must raise an error")


def test_system_skips_research_when_orchestrator_says_it_is_not_needed():
    system = MultiAgentSystem.__new__(MultiAgentSystem)
    researcher = Mock()
    researcher.execute = AsyncMock(side_effect=AssertionError("research should be skipped"))
    system._agents = {
        AgentRole.ORCHESTRATOR: FakeOrchestrator(needs_research=False),
        AgentRole.RESEARCHER: researcher,
        AgentRole.BUILDER: BuilderAgent(),
    }

    with patch.object(
        BuilderAgent,
        "execute_with_decision",
        new_callable=AsyncMock,
        return_value={
            "answer": "Respuesta sin consulta de cartera.",
            "artifact_type": None,
            "needs_clarification": False,
            "chart_spec": None,
        },
    ):
        result = asyncio.run(system.execute("¿Cómo funciona la aplicación?"))

    assert result["research_findings"]["research_skipped"] is True
    assert result["timings_ms"]["researcher"] == 0


def test_orchestrator_uses_its_configured_model_and_validates_route():
    with (
        patch(
            "multi_agent_framework.agent_manager.modelo_agente",
            return_value="qwen3.5:0.8b",
        ),
        patch(
            "multi_agent_framework.agent_manager.chat",
            return_value={"content": '{"needs_research": false}'},
        ) as generate,
    ):
        needs_research = asyncio.run(OrchestratorAgent().execute("Hola"))

    assert needs_research is False
    assert generate.call_args.kwargs["modelo"] == "qwen3.5:0.8b"
    assert generate.call_args.kwargs["formato"] == "json"


def test_agent_models_override_global_model_and_fall_back_when_unset():
    with patch(
        "multi_agent_framework.agentlib.ollama._config",
        return_value={
            "OLLAMA_MODEL": "qwen3.5:9b",
            "OLLAMA_MODEL_RESEARCHER": "qwen3.5:4b",
        },
    ):
        assert modelo_agente("researcher") == "qwen3.5:4b"
        assert modelo_agente("builder") == "qwen3.5:9b"


def test_builder_creates_validated_presentation_plan():
    content = (
        '{"title":"Análisis de cartera","slides":['
        '{"title":"Hallazgo","bullets":["La tasa es 10%."]},'
        '{"title":"Alcance","bullets":["Corresponde a MOB 6."]}]}'
    )
    with patch(
        "multi_agent_framework.agent_manager.chat", return_value={"content": content}
    ) as generate:
        plan = asyncio.run(
            BuilderAgent().create_presentation(
                "Consulta", "La tasa es 10%."
            )
        )

    assert plan["title"] == "Análisis de cartera"
    assert len(plan["slides"]) == 2
    generate.assert_called_once()
    assert generate.call_args.kwargs["modelo"] == modelo_agente("builder")


def test_builder_decides_artifact_and_clarification_from_structured_response():
    content = (
        '{"answer":"¿Qué periodo debo incluir?","needs_clarification":true,'
        '"artifact_type":"pdf","chart_spec":null}'
    )
    with patch(
        "multi_agent_framework.agent_manager.chat", return_value={"content": content}
    ) as generate:
        decision = asyncio.run(
            BuilderAgent().execute_with_decision(
                '{"consulta_actual":"Prepara un reporte"}'
            )
        )

    assert decision == {
        "answer": "¿Qué periodo debo incluir?",
        "artifact_type": None,
        "needs_clarification": True,
        "chart_spec": None,
    }
    assert generate.call_args.kwargs["formato"] == "json"
    assert generate.call_args.kwargs["modelo"] == modelo_agente("builder")


def test_builder_discards_invalid_optional_chart_spec_without_losing_the_answer():
    content = (
        '{"answer":"La comparación está lista.","needs_clarification":false,'
        '"artifact_type":"pptx","chart_spec":{"kind":"scatter","x":"Cosecha",'
        '"y":"Tasa","series":null}}'
    )
    with patch(
        "multi_agent_framework.agent_manager.chat", return_value={"content": content}
    ) as generate:
        decision = asyncio.run(
            BuilderAgent().execute_with_decision(
                '{"pregunta_actual":"Compara cosechas y crea una presentación"}'
            )
        )

    assert decision == {
        "answer": "La comparación está lista.",
        "artifact_type": "pptx",
        "needs_clarification": False,
        "chart_spec": None,
    }
    assert generate.call_args.kwargs["formato"] == "json"


def test_builder_rejects_removed_csv_export():
    content = (
        '{"answer":"Resultado.","needs_clarification":false,'
        '"artifact_type":"csv","chart_spec":null}'
    )
    with patch("multi_agent_framework.agent_manager.chat", return_value={"content": content}):
        with pytest.raises(ValueError, match="CSV del chat ya no está disponible"):
            asyncio.run(BuilderAgent().execute_with_decision("Exporta los resultados"))


def test_builder_prompt_keeps_context_notices_and_export_generation_with_the_app():
    content = (
        '{"answer":"Se generará la presentación solicitada.",'
        '"needs_clarification":false,"artifact_type":"pptx","chart_spec":null}'
    )
    with patch(
        "multi_agent_framework.agent_manager.chat", return_value={"content": content}
    ) as generate:
        asyncio.run(
            BuilderAgent().execute_with_decision(
                '{"pregunta_actual":"Crea una presentación PowerPoint"}'
            )
        )

    system_prompt = generate.call_args.args[0][0]["content"]
    assert "no los repitas en la respuesta" in system_prompt
    assert "elige artifact_type=pptx" in system_prompt
    assert "resultados de las herramientas proporcionados" not in system_prompt
    assert "Publish_Report" not in system_prompt
    assert "no preguntes si desea otro formato" in system_prompt
    assert "la interfaz confirmará el estado del archivo" in system_prompt
    assert "chart_spec en null" in system_prompt


def test_system_registers_fraud_detector_and_exposes_its_tool():
    source = Mock()
    aggregates = Mock()
    aggregates.count.return_value = 1
    client = Mock()
    client.get_collection.side_effect = [source, aggregates]

    with patch(
        "multi_agent_framework.agent_manager.chromadb.PersistentClient",
        return_value=client,
    ):
        system = MultiAgentSystem(chroma_path="unused")

    detector = system._agents[AgentRole.FRAUD_DETECTOR]
    assert isinstance(detector, FraudDetectionAgent)
    assert "detectar_fraude" in {tool.name for tool in system.researcher_tools()}
    assert [tool.name for tool in system.fraud_detector_tools()] == ["detectar_fraude"]


def test_researcher_reports_actual_tool_arguments_and_failures():
    researcher = ResearcherAgent(aggregates=object())
    with patch(
        "multi_agent_framework.agent_manager.chat",
        side_effect=[
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "function": {
                            "name": "segment_ranking",
                            "arguments": {
                                "group_by": "invalid",
                                "metric": "delinquency_rate_amount",
                            },
                        }
                    }
                ],
            },
            {"role": "assistant", "content": "No hay resultados válidos."},
        ],
    ) as model:
        result = asyncio.run(researcher.execute("Ranking"))

    call = result["tool_results"][0]
    assert call["arguments"]["group_by"] == "invalid"
    assert "error" in call["result"]
    assert modelo_agente("researcher") in {
        request.kwargs["modelo"] for request in model.call_args_list
    }


def test_researcher_accepts_string_vintage_without_retry():
    aggregates = Mock()
    aggregates.get.return_value = {"metadatas": []}
    researcher = ResearcherAgent(aggregates=aggregates)
    with patch("multi_agent_framework.agent_manager.chat", side_effect=[
        {"role": "assistant", "tool_calls": [{"function": {
            "name": "portfolio_kpis", "arguments": {"filters": {"vintage": "202401", "mob": 6}},
        }}]},
        {"role": "assistant", "content": "No hay datos."},
    ]):
        result = asyncio.run(researcher.execute("Consulta cosecha 202401 en MOB 6"))
    assert len(result["tool_results"]) == 1
    assert "error" not in result["tool_results"][0]["result"]
    assert result["tool_results"][0]["arguments"]["filters"]["vintage"] == "202401"
    assert aggregates.get.call_args.kwargs["where"] == {"$and": [{"vintage": 202401}, {"mob": 6}]}
    assert result["tool_results"][0]["duration_ms"] >= 0


def test_skill_guides_are_allowlisted_and_read_by_section():
    guides = {guide["name"]: guide["status"] for guide in available_skill_guides()}
    assert guides["Detect_Fraud"] == "guide_only"
    assert guides["Compare_Periods"] == "guide_only"
    assert "Fetch_From_Storage" not in guides
    assert "Human_Review_Flag" not in guides
    researcher = ResearcherAgent(aggregates=object())
    guide_tool = next(tool for tool in researcher.tools if tool.name == "consultar_skill")
    assert "Fetch_From_Storage" not in guide_tool.parameters["properties"]["nombre"]["enum"]
    assert "Detect_Fraud" in guide_tool.parameters["properties"]["nombre"]["enum"]
    overview = read_skill_guide("Compare_Periods")
    overview_content = overview["content"]
    assert isinstance(overview_content, dict)
    assert "Required inputs" in overview_content
    section = read_skill_guide("Compare_Periods", "Calculation rules")
    section_content = section["content"]
    assert isinstance(section_content, dict)
    assert list(section_content) == ["Calculation rules"]
    assert "baseline" in section_content["Calculation rules"]
    for name, section_name in [
        ("../README", None),
        ("Human_Review_Flag", None),
        ("Fetch_From_Storage", None),
        ("Compare_Periods", "Missing section"),
    ]:
        try:
            read_skill_guide(name, section_name)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid guide request accepted: {name}, {section_name}")


def test_researcher_consults_guide_and_records_following_analytics():
    researcher = ResearcherAgent(aggregates=object())
    with (
        patch(
            "multi_agent_framework.agent_manager.portfolio_kpis",
            return_value={"metrics": {"net_chargeoff_rate": 0.1}},
        ),
        patch(
            "multi_agent_framework.agent_manager.chat",
            side_effect=[
                {"role": "assistant", "tool_calls": [{"function": {
                    "name": "consultar_skill",
                    "arguments": {"nombre": "Compare_Periods"},
                }}]},
                {"role": "assistant", "tool_calls": [{"function": {
                    "name": "portfolio_kpis", "arguments": {"filters": {"mob": 0}},
                }}]},
                {"role": "assistant", "content": "Resultado."},
            ],
        ) as chat_mock,
    ):
        result = asyncio.run(researcher.execute("Compara periodos"))

    calls = result["tool_results"]
    assert [call["tool"] for call in calls] == ["consultar_skill", "portfolio_kpis"]
    assert calls[0]["result"]["status"] == "guide_only"
    assert calls[1]["result"]["metrics"]["net_chargeoff_rate"] == 0.1
    assert "Compare_Periods" in chat_mock.call_args_list[1].args[0][3]["content"]


def test_dictionary_reads_multiline_definitions_and_rejects_missing_variables():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "dictionary.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["Variable", "Descripción"])
            for name in SOURCE_FIELDS.values():
                writer.writerow([name, f"Definición {name}.\nDetalle para {name}."])
        definitions = load_variable_dictionary(path)
        assert "Definición MOB." in dictionary_context(definitions)
        assert "Detalle para MOB" not in dictionary_context(definitions)
        with patch("multi_agent_framework.variable_dictionary.DICTIONARY_PATH", path):
            assert describe_variable("mob")["descripcion"] == "Definición MOB.\nDetalle para MOB."
            assert describe_variable("MOB")["variable_fuente"] == "MOB"
        path.write_text("Variable,Descripción\nMOB,Mes\n", encoding="utf-8")
        try:
            load_variable_dictionary(path)
        except ValueError as error:
            assert "Faltan variables" in str(error)
        else:
            raise AssertionError("Incomplete dictionary must fail")


def test_researcher_includes_dictionary_and_reports_if_unavailable():
    researcher = ResearcherAgent(aggregates=object())
    definitions = {name: f"Definición de {name}." for name in SOURCE_FIELDS.values()}
    with (
        patch("multi_agent_framework.agent_manager.load_variable_dictionary", return_value=definitions),
        patch("multi_agent_framework.agent_manager.chat", return_value={"content": "Respuesta"}) as model,
    ):
        result = asyncio.run(researcher.execute("¿Qué es MOB?"))
    assert "Definición de MOB." in model.call_args.args[0][0]["content"]
    assert result["dictionary_warning"] is None
    instructions = model.call_args.args[0][0]["content"]
    assert "gráficas interactivas" in instructions
    assert "no necesita PDF ni Excel" in instructions
    with (
        patch("multi_agent_framework.agent_manager.load_variable_dictionary", side_effect=ValueError("No disponible")),
        patch("multi_agent_framework.agent_manager.chat", return_value={"content": "Respuesta"}),
    ):
        result = asyncio.run(researcher.execute("Hola"))
    assert result["dictionary_warning"] == "No disponible"


def test_researcher_can_request_a_full_dictionary_definition():
    researcher = ResearcherAgent(aggregates=object())
    definitions = {name: f"Definición de {name}." for name in SOURCE_FIELDS.values()}
    with (
        patch("multi_agent_framework.agent_manager.load_variable_dictionary", return_value=definitions),
        patch("multi_agent_framework.variable_dictionary.load_variable_dictionary", return_value=definitions),
        patch(
            "multi_agent_framework.agent_manager.chat",
            side_effect=[
                {"role": "assistant", "tool_calls": [{"function": {
                    "name": "consultar_diccionario", "arguments": {"variable": "revenue"},
                }}]},
                {"role": "assistant", "content": "Definición de ingresos."},
            ],
        ),
    ):
        result = asyncio.run(researcher.execute("Define ingresos"))
    assert result["tool_results"][0]["result"]["variable_fuente"] == "REVENUE"
    assert result["tool_results"][0]["result"]["descripcion"] == "Definición de REVENUE."


def test_researcher_validates_local_csv_without_accepting_arbitrary_paths():
    researcher = ResearcherAgent(aggregates=object())
    with (
        patch("multi_agent_framework.agent_manager.validate_local_csv", return_value={"status": "checks_completed"}) as validate,
        patch("multi_agent_framework.agent_manager.chat", side_effect=[
            {"role": "assistant", "tool_calls": [{"function": {
                "name": "validar_csv_local", "arguments": {},
            }}]},
            {"role": "assistant", "content": "Requiere revisión."},
        ]),
    ):
        result = asyncio.run(researcher.execute("Valida el archivo local"))
    validate.assert_called_once_with()
    assert result["tool_results"][0]["result"]["status"] == "checks_completed"
    tool = next(tool for tool in researcher.tools if tool.name == "validar_csv_local")
    try:
        assert tool.execute is not None
        tool.execute(path="/tmp/other.csv")
    except TypeError:
        pass
    else:
        raise AssertionError("El modelo no debe poder seleccionar archivos arbitrarios")


def test_fraud_agent_tool_uses_c45_and_is_available_to_researcher():
    detector = FraudDetectionAgent()
    researcher = ResearcherAgent(aggregates=object(), fraud_detector=detector)
    tool = next(tool for tool in researcher.tools if tool.name == "detectar_fraude")
    feature_names = tool.parameters["properties"]["transactions"]["items"]["required"]
    transaction = {feature: 1.0 for feature in feature_names}
    expected = {"tipo": "deteccion_fraude_c45", "resultados": []}

    with (
        patch(
            "multi_agent_framework.agent_manager.detect_fraud_transactions",
            return_value=expected,
        ) as detect,
        patch("multi_agent_framework.agent_manager.chat", side_effect=[
            {"role": "assistant", "tool_calls": [{"function": {
                "name": "detectar_fraude",
                "arguments": {"transactions": [transaction]},
            }}]},
            {"content": '{"interpretation":"Las predicciones son señales."}'},
            {"role": "assistant", "content": "Clasificación del modelo."},
        ]) as model,
    ):
        result = asyncio.run(researcher.execute("Clasifica esta transacción"))

    assert tool.parameters["additionalProperties"] is False
    assert tool.parameters["properties"]["transactions"]["maxItems"] == 20
    assert result["tool_results"][0]["result"] == {
        **expected,
        "interpretation": "Las predicciones son señales.",
    }
    detect.assert_called_once_with([transaction])
    assert "detectar_fraude" in {
        schema["function"]["name"] for schema in model.call_args_list[0].args[1]
    }
    assert "predicciones del modelo" in model.call_args_list[0].args[0][0]["content"]
    assert model.call_args_list[1].kwargs["modelo"] == modelo_agente("fraud")
    assert "analizar_fraude_simulado" not in {
        schema["function"]["name"] for schema in model.call_args_list[0].args[1]
    }


def test_fraud_tool_reports_missing_training_data():
    detector = FraudDetectionAgent()
    researcher = ResearcherAgent(aggregates=object(), fraud_detector=detector)
    feature_names = fraud_feature_names()
    transaction = {feature: 1.0 for feature in feature_names}
    with (
        patch(
            "multi_agent_framework.agent_manager.detect_fraud_transactions",
            side_effect=FileNotFoundError("training CSV is missing"),
        ),
        patch("multi_agent_framework.agent_manager.chat", side_effect=[
            {"role": "assistant", "tool_calls": [{"function": {
                "name": "detectar_fraude",
                "arguments": {"transactions": [transaction]},
            }}]},
            {"role": "assistant", "content": "No hay datos de entrenamiento."},
        ]),
    ):
        result = asyncio.run(researcher.execute("Clasifica esta transacción"))

    assert result["tool_results"][0]["result"]["error"] == "training CSV is missing"


if __name__ == "__main__":
    test_default_pipeline_runs_researcher_and_builder()
    test_custom_builder_receives_research()
    test_empty_builder_response_fails_explicitly()
    test_system_skips_research_when_orchestrator_says_it_is_not_needed()
    test_orchestrator_uses_its_configured_model_and_validates_route()
    test_agent_models_override_global_model_and_fall_back_when_unset()
    test_researcher_reports_actual_tool_arguments_and_failures()
    test_researcher_accepts_string_vintage_without_retry()
    test_skill_guides_are_allowlisted_and_read_by_section()
    test_researcher_consults_guide_and_records_following_analytics()
    test_dictionary_reads_multiline_definitions_and_rejects_missing_variables()
    test_researcher_includes_dictionary_and_reports_if_unavailable()
    test_researcher_can_request_a_full_dictionary_definition()
    test_researcher_validates_local_csv_without_accepting_arbitrary_paths()
    test_fraud_agent_tool_uses_c45_and_is_available_to_researcher()
    test_fraud_tool_reports_missing_training_data()
    print("Agent workflow tests passed.")
