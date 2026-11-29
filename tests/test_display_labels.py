from multi_agent_framework.display_labels import (
    FIELD_LABELS,
    TOOL_LABELS,
    SKILL_LABELS,
    COMMON_TERM_LABELS,
    display_answer,
    display_trace_value,
)


def test_common_terms_are_consistent():
    assert COMMON_TERM_LABELS["ranking"] == "clasificación"
    assert COMMON_TERM_LABELS["category"] == "categoría"
    assert COMMON_TERM_LABELS["segment"] == "segmento"


def test_existing_tool_labels_remain():
    assert TOOL_LABELS["segment_ranking"] == "Clasificación de segmentos"


def test_existing_field_labels_remain():
    assert FIELD_LABELS["revenue"] == "Ingresos"


def test_inline_identifiers_are_translated():
    result = display_answer("Use `segment_ranking`.")
    assert result == "Use Clasificación de segmentos."


def test_trace_keys_are_translated():
    result = display_trace_value({
        "revenue": 1000,
        "accounts": 50,
    })

    assert result == {
        "Ingresos": 1000,
        "Cuentas": 50,
    }

def test_age_tag_values_are_translated():
    result = display_trace_value({
        "age_tag": "01| Young < 25",
    })

    assert result == {
        "Grupo de edad": "Menor de 25 años",
    }


def test_unknown_age_tag_values_remain_unchanged():
    result = display_trace_value({
        "age_tag": "Unknown age group",
    })

    assert result == {
        "Grupo de edad": "Unknown age group",
    }
