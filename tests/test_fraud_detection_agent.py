import asyncio
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from fraud_detection.preprocessing import DATA_PATH
from multi_agent_framework.fraud_detection import (
    PROJECT_ROOT,
    TRAINING_DATA_PATH,
    detect_fraud_csv,
    detect_fraud_transactions,
    fraud_feature_names,
    load_fraud_classifier,
)
from multi_agent_framework.query_service import QueryService
from multi_agent_framework.agentlib.ollama import modelo_agente


def test_fraud_detection_trains_c45_and_classifies_transactions():
    features = fraud_feature_names()
    training = pd.DataFrame([
        {feature: (index + 1 if feature == "Time" else 0.0) for feature in features}
        for index in range(20)
    ])
    labels = pd.Series([0] * 10 + [1] * 10)
    transactions = [
        {feature: (3.0 if feature == "Time" else 0.0) for feature in features},
        {feature: (18.0 if feature == "Time" else 0.0) for feature in features},
    ]

    load_fraud_classifier.cache_clear()
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setattr(
                "fraud_detection.preprocessing.preprocess_data",
                lambda: (training, None, None, labels, None, None),
            )
            result = detect_fraud_transactions(transactions)
    finally:
        load_fraud_classifier.cache_clear()

    assert result["tipo"] == "deteccion_fraude_c45"
    assert result["transacciones_analizadas"] == 2
    assert [row["risk_level"] for row in result["resultados"]] == [
        "Legitimate",
        "Fraudulent",
    ]
    assert all(row["decision_path"] for row in result["resultados"])


def test_fraud_training_paths_point_to_database_csv():
    expected = PROJECT_ROOT / "database" / "creditcard.csv"
    assert DATA_PATH == expected
    assert TRAINING_DATA_PATH == expected


def test_fraud_detection_rejects_incomplete_transaction_before_training():
    features = fraud_feature_names()
    incomplete = {feature: 1.0 for feature in features[:-1]}
    load_fraud_classifier.cache_clear()
    with pytest.raises(ValueError, match="faltan variables"):
        detect_fraud_transactions([incomplete])


def _batch_classifier():
    from fraud_detection.c45.decision_tree import C45DecisionTree
    from fraud_detection.risk_classifier import FraudRiskClassifier

    tree = C45DecisionTree()
    tree.n_features = 2
    tree.tree = {
        "type": "node", "feature": 0, "threshold": 10.0,
        "left": {"type": "leaf", "prediction": 0, "probabilities": {1: 0.1}},
        "right": {"type": "leaf", "prediction": 1, "probabilities": {1: 0.8}},
    }
    return FraudRiskClassifier(tree, feature_names=["Time", "Amount"])


def test_fraud_csv_scores_all_rows_in_batches_and_ignores_class():
    classifier = _batch_classifier()
    rows = pd.DataFrame({
        "Amount": [1.0] * 35,
        "Class": ["ignored"] * 35,
        "Time": list(range(35)),
    })
    source = BytesIO(rows.to_csv(index=False).encode())
    with (
        patch("multi_agent_framework.fraud_detection.fraud_feature_names", return_value=["Time", "Amount"]),
        patch("multi_agent_framework.fraud_detection.load_fraud_classifier", return_value=classifier),
    ):
        result, report, sample = detect_fraud_csv(source, chunk_size=7)

    exported = pd.read_csv(BytesIO(report))
    expected = [
        classifier.classify_transaction([time, 1.0])
        for time in range(35)
    ]
    assert result["transacciones_analizadas"] == 35
    assert result["resumen"] == {"fraudulentas": 24, "legitimas": 11}
    assert [row["transaccion"] for row in result["resultados"]] == list(range(12, 32))
    assert [row["fraud_probability"] for row in result["resultados"]] == [
        row["fraud_probability"] for row in expected[11:31]
    ]
    assert exported["Transacción"].tolist() == list(range(1, 36))
    assert exported["Puntuación del modelo"].tolist() == [
        row["fraud_probability"] for row in expected
    ]
    assert exported["Clasificación"].tolist() == [
        "Fraudulenta" if row["risk_level"] == "Fraudulent" else "Legítima"
        for row in expected
    ]
    assert len(sample) == 20
    assert sample[0] == {"Time": 0.0, "Amount": 1.0}


def test_fraud_csv_prioritizes_scores_across_batches():
    classifier = _batch_classifier()
    classifier.model.tree["right"] = {
        "type": "node", "feature": 0, "threshold": 25.0,
        "left": {"type": "leaf", "prediction": 1, "probabilities": {1: 0.7}},
        "right": {"type": "leaf", "prediction": 1, "probabilities": {1: 0.9}},
    }
    rows = pd.DataFrame({"Time": range(35), "Amount": range(35)})
    with (
        patch("multi_agent_framework.fraud_detection.fraud_feature_names", return_value=["Time", "Amount"]),
        patch("multi_agent_framework.fraud_detection.load_fraud_classifier", return_value=classifier),
    ):
        result, _, _ = detect_fraud_csv(BytesIO(rows.to_csv(index=False).encode()), chunk_size=7)

    assert [row["transaccion"] for row in result["resultados"]] == [
        *range(27, 36), *range(12, 23),
    ]
    assert [row["monto"] for row in result["resultados"]] == [
        float(number - 1) for number in [*range(27, 36), *range(12, 23)]
    ]


@pytest.mark.parametrize("times, expected", [
    ([0, 1, 2], []),
    ([0, 11, 12], [2, 3]),
])
def test_fraud_csv_preview_contains_only_flagged_rows(times, expected):
    rows = pd.DataFrame({"Time": times, "Amount": [1.0] * len(times)})
    with (
        patch("multi_agent_framework.fraud_detection.fraud_feature_names", return_value=["Time", "Amount"]),
        patch("multi_agent_framework.fraud_detection.load_fraud_classifier", return_value=_batch_classifier()),
    ):
        result, report, sample = detect_fraud_csv(BytesIO(rows.to_csv(index=False).encode()), chunk_size=2)
    assert [row["transaccion"] for row in result["resultados"]] == expected
    assert len(pd.read_csv(BytesIO(report))) == len(times)
    assert len(sample) == len(times)


def test_fraud_csv_rejects_invalid_values_after_first_batch():
    source = BytesIO(b"Time,Amount\n1,2\n2,3\n3,inf\n")
    with (
        patch("multi_agent_framework.fraud_detection.fraud_feature_names", return_value=["Time", "Amount"]),
        patch("multi_agent_framework.fraud_detection.load_fraud_classifier", return_value=_batch_classifier()),
        pytest.raises(ValueError, match="Transacción 3: Amount"),
    ):
        detect_fraud_csv(source, chunk_size=2)


@pytest.mark.parametrize("data, message", [
    (b"Time\n1\n", "faltan campos: Amount"),
    (b"Time,Amount,extra\n1,2,3\n", "campos no reconocidos: extra"),
    (b"Time,Amount\n", "no contiene transacciones"),
])
def test_fraud_csv_rejects_bad_schema_and_empty_input(data, message):
    with (
        patch("multi_agent_framework.fraud_detection.fraud_feature_names", return_value=["Time", "Amount"]),
        patch("multi_agent_framework.fraud_detection.load_fraud_classifier") as load,
        pytest.raises(ValueError, match=message),
    ):
        detect_fraud_csv(BytesIO(data), chunk_size=2)
    load.assert_not_called()


def test_fraud_agent_executes_structured_json_request():
    from multi_agent_framework.agent_manager import FraudDetectionAgent

    agent = FraudDetectionAgent()
    result = {"tipo": "deteccion_fraude_c45"}
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(agent, "detect_transactions", Mock(return_value=result))
        with patch(
            "multi_agent_framework.agent_manager.chat",
            return_value={"content": '{"interpretation":"Son señales del clasificador."}'},
        ) as model:
            actual = asyncio.run(agent.execute('{"transactions": [{"Time": 1}]}'))
    assert actual == {
        **result,
        "interpretation": "Son señales del clasificador.",
    }
    assert model.call_args.kwargs["modelo"] == modelo_agente("fraud")


def test_fraud_agent_preserves_c45_classification_when_interpretation_fails():
    from multi_agent_framework.agent_manager import FraudDetectionAgent

    agent = FraudDetectionAgent()
    result = {
        "tipo": "deteccion_fraude_c45",
        "aviso": "Las clasificaciones son señales.",
        "resultados": [{"transaccion": 1, "risk_level": "Fraudulent"}],
    }
    with (
        patch.object(agent, "detect_transactions", return_value=result),
        patch(
            "multi_agent_framework.agent_manager.chat",
            side_effect=RuntimeError("fraud model unavailable"),
        ),
    ):
        actual = agent.analyze_transactions([{"Time": 1}])

    assert actual == {
        **result,
        "interpretation_error": "fraud model unavailable",
    }


def test_query_service_uses_registered_fraud_agent():
    service = QueryService.__new__(QueryService)
    service._system = Mock()
    result = {"tipo": "deteccion_fraude_c45"}
    service._system.detect_fraud.return_value = result

    actual = asyncio.run(service.detect_fraud([{"Time": 1}]))

    assert actual == result
    service._system.detect_fraud.assert_called_once_with([{"Time": 1}])
