import json

from multi_agent_framework.conversation_context import (
    MAX_AGENT_CONTEXT_CHARS,
    build_agent_request,
    conversation_source_id,
)
from multi_agent_framework.file_context import UploadedFileContext


def _file_context(name: str, digest: str, content: str) -> UploadedFileContext:
    return UploadedFileContext(name, digest, content, [], [], False)


def test_context_keeps_turn_roles_and_excludes_other_sources():
    file = _file_context("input.txt", "file-digest", "uploaded data")
    source_id = conversation_source_id("/data/one", None, [file])
    other_source_id = conversation_source_id("/data/two", None, [file])
    messages = [
        {"role": "user", "content": "other source question", "source_id": other_source_id},
        {"role": "assistant", "content": "other source answer", "source_id": other_source_id},
        {"role": "user", "content": "first question", "source_id": source_id},
        {"role": "assistant", "content": "first answer", "source_id": source_id},
    ]

    encoded, omitted = build_agent_request(
        "follow up", messages, source_id, [file]
    )
    request = json.loads(encoded)

    assert omitted is False
    assert request["historial_previo"] == [
        {"role": "user", "content": "first question"},
        {"role": "assistant", "content": "first answer"},
    ]
    assert request["historial_anterior_omitido"] is True
    assert "other source" not in encoded
    assert request["archivos_adjuntos_autorizados"][0]["contenido"] == "uploaded data"


def test_context_omits_oldest_complete_turns_when_the_history_limit_is_reached():
    source_id = conversation_source_id(None, None, [])
    messages = []
    for index in range(4):
        messages.extend([
            {"role": "user", "content": f"question {index} " + "u" * 1_000,
             "source_id": source_id},
            {"role": "assistant", "content": f"answer {index} " + "a" * 1_000,
             "source_id": source_id},
        ])

    encoded, omitted = build_agent_request("current", messages, source_id, [])
    request = json.loads(encoded)

    assert len(encoded) <= MAX_AGENT_CONTEXT_CHARS
    assert omitted is True
    assert request["historial_anterior_omitido"] is True
    assert request["historial_previo"][0]["content"].startswith("question 3")
    assert all("question 0" not in item["content"] for item in request["historial_previo"])


def test_context_bounds_attachments_and_compacts_panel_without_malformed_json():
    source_id = conversation_source_id(None, {"indicador": "Tasa"}, [])
    files = [
        _file_context(f"file-{index}.txt", str(index), "x" * 3_500)
        for index in range(3)
    ]
    panel = {
        "indicador": "Morosidad",
        "metric": "delinquency_rate_amount",
        "resumen": {"cosecha": 202401},
        "clasificacion": {
            "orden": "mayor a menor",
            "alcance": "Todos los segmentos",
            "resultados": [
                {"cosecha": index, "producto": "A" * 50} for index in range(100)
            ],
        },
    }

    encoded, omitted = build_agent_request("Resume estos datos", [], source_id, files, panel)
    request = json.loads(encoded)

    assert len(encoded) <= MAX_AGENT_CONTEXT_CHARS
    assert omitted is True
    assert request["contenido_de_archivos_omitido"] is True
    assert request["contexto_del_panel_recortado"] is True
    assert request["contexto_del_panel"]["resumen"] == {"cosecha": 202401}
    assert "resultados" not in request["contexto_del_panel"]["clasificacion"]
    assert len(request["archivos_adjuntos_autorizados"]) < len(files)


def test_context_rejects_an_overlong_current_question():
    source_id = conversation_source_id(None, None, [])
    try:
        build_agent_request("x" * 4_001, [], source_id, [])
    except ValueError as error:
        assert "4000" in str(error)
    else:
        raise AssertionError("An overlong question must be rejected")


if __name__ == "__main__":
    test_context_keeps_turn_roles_and_excludes_other_sources()
    test_context_omits_oldest_complete_turns_when_the_history_limit_is_reached()
    test_context_bounds_attachments_and_compacts_panel_without_malformed_json()
    test_context_rejects_an_overlong_current_question()
    print("Conversation context tests passed.")
