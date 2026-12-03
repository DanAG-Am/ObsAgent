import asyncio
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from fraud_detection.cohort.predict import (
    DEFAULT_MODEL_PATH,
    explain_cohort_prediction,
    load_cohort_model,
    predict_cohorts,
)
from fraud_detection.cohort.preprocessing import (
    CATEGORICAL_FEATURES,
    FEATURES,
    TARGET,
)
from fraud_detection.preprocessing import DATA_PATH
from multi_agent_framework.fraud_detection import (
    COHORT_MODEL_PATH,
    PROJECT_ROOT,
    TRAINING_DATA_PATH,
    cohort_feature_names,
    detect_fraud_csv,
    detect_fraud_transactions,
    fraud_feature_names,
    load_cohort_model as load_agent_cohort_model,
    load_fraud_classifier,
    predict_cohort_delinquency,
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


def test_cohort_prediction_loads_the_tuned_model_and_predicts_mob6_delinquency():
    features = cohort_feature_names()
    cohort = {feature: "example" for feature in features}
    cohort["ACCOUNTS"] = 12
    model = Mock()
    model.classes_ = [0, 1]
    model.predict.return_value = [1]
    model.predict_proba.return_value = [[0.15, 0.85]]

    load_agent_cohort_model.cache_clear()
    try:
        with patch(
            "multi_agent_framework.fraud_detection.joblib.load",
            return_value=model,
        ) as load:
            result = predict_cohort_delinquency([cohort])
    finally:
        load_agent_cohort_model.cache_clear()

    load.assert_called_once_with(COHORT_MODEL_PATH)
    model.predict.assert_called_once()
    model.predict_proba.assert_called_once()
    assert result["tipo"] == "prediccion_morosidad_cohortes"
    assert result["objetivo"] == "delinquency_at_mob6"
    assert result["resultados"] == [{
        "cohorte": 1,
        "predicted_delinquency_at_mob6": 1,
        "probability_delinquency_at_mob6": 0.85,
    }]


def test_cohort_csv_predictor_uses_tuned_model_and_excludes_target():
    rows = pd.DataFrame([
        {
            **{
                feature: index + 1 if feature == "ACCOUNTS" else f"category-{index}"
                for feature in FEATURES
            },
            TARGET: index,
        }
        for index in range(2)
    ])
    model = Mock()
    model.classes_ = np.array([0, 1])
    model.predict.return_value = np.array([0, 1])
    model.predict_proba.return_value = np.array([[0.8, 0.2], [0.1, 0.9]])

    load_cohort_model.cache_clear()
    try:
        with patch(
            "fraud_detection.cohort.predict.joblib.load",
            return_value=model,
        ) as load:
            results = predict_cohorts(BytesIO(rows.to_csv(index=False).encode()))
    finally:
        load_cohort_model.cache_clear()

    load.assert_called_once_with(DEFAULT_MODEL_PATH)
    model_input = model.predict.call_args.args[0]
    assert model_input.columns.tolist() == FEATURES
    assert TARGET not in model_input.columns
    assert results["predicted_delinquency_at_mob6"].tolist() == [0, 1]
    assert results["probability_delinquency_at_mob6"].tolist() == [0.2, 0.9]


def test_cohort_tuning_refits_selected_model_on_training_and_validation(
    monkeypatch, tmp_path
):
    from fraud_detection.cohort import tune

    def row(accounts, strategy="train"):
        return {
            **{
                feature: strategy if feature == "STRATEGY" else "train"
                for feature in FEATURES
                if feature != "ACCOUNTS"
            },
            "ACCOUNTS": accounts,
        }

    X_train = pd.DataFrame([row(1), row(2)], columns=FEATURES)
    X_val = pd.DataFrame([row(3, "validation-only")], columns=FEATURES)
    X_test = pd.DataFrame([row(4), row(5)], columns=FEATURES)
    y_train = pd.Series([0, 1])
    y_val = pd.Series([1])
    y_test = pd.Series([0, 1])

    class Search:
        best_params_ = {"classifier__max_depth": 2}
        best_score_ = 0.75

        def fit(self, X, y):
            assert len(X) == len(X_train) + len(X_val)
            assert len(y) == len(y_train) + len(y_val)

    monkeypatch.setattr(tune, "load_training_data", lambda _: None)
    monkeypatch.setattr(
        tune,
        "split_data",
        lambda _: (X_train, X_val, X_test, y_train, y_val, y_test),
    )
    monkeypatch.setattr(tune, "GridSearchCV", lambda **_: Search())
    monkeypatch.setattr(tune, "MODEL_PATH", tmp_path / "model.joblib")
    monkeypatch.setattr(tune.joblib, "dump", lambda *_: None)

    model, _ = tune.tune_decision_tree("unused.csv")

    encoder = model.named_steps["preprocessor"].named_transformers_["categorical"]
    strategy_index = CATEGORICAL_FEATURES.index("STRATEGY")
    assert "validation-only" in encoder.categories_[strategy_index]


def test_cohort_decision_path_matches_tuned_tree_prediction():
    model = load_cohort_model()
    encoder = model.named_steps["preprocessor"].named_transformers_["categorical"]
    cohort = {}
    for feature, categories in zip(CATEGORICAL_FEATURES, encoder.categories_):
        category = categories[0]
        cohort[feature] = category.item() if hasattr(category, "item") else category
    cohort["ACCOUNTS"] = 8

    explanation = explain_cohort_prediction(cohort)
    expected_prediction = int(model.predict(pd.DataFrame([cohort], columns=FEATURES))[0])

    assert explanation["steps"]
    assert explanation["predicted_delinquency_at_mob6"] == expected_prediction
    assert explanation["leaf_node"] >= 0
    assert all(
        (step["branch"] == "izquierda")
        == (step["value"] <= step["threshold"])
        for step in explanation["steps"]
    )


def test_cohort_prediction_rejects_missing_features_before_loading_model():
    with (
        patch("multi_agent_framework.fraud_detection.load_cohort_model") as load,
        pytest.raises(ValueError, match="faltan variables"),
    ):
        predict_cohort_delinquency([{"ACCOUNTS": 12}])
    load.assert_not_called()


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


def test_cohort_agent_executes_structured_json_request():
    from multi_agent_framework.agent_manager import FraudDetectionAgent

    agent = FraudDetectionAgent()
    result = {"tipo": "prediccion_morosidad_cohortes"}
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(agent, "predict_cohorts", Mock(return_value=result))
        with patch(
            "multi_agent_framework.agent_manager.chat",
            return_value={"content": '{"interpretation":"Predicción del modelo."}'},
        ) as model:
            actual = asyncio.run(agent.execute('{"cohorts": [{"ACCOUNTS": 12}]}'))
    assert actual == {
        **result,
        "interpretation": "Predicción del modelo.",
    }
    assert model.call_args.kwargs["modelo"] == modelo_agente("fraud")


def test_cohort_agent_preserves_prediction_when_interpretation_fails():
    from multi_agent_framework.agent_manager import FraudDetectionAgent

    agent = FraudDetectionAgent()
    result = {
        "tipo": "prediccion_morosidad_cohortes",
        "aviso": "Las predicciones son estimaciones.",
        "resultados": [{"cohorte": 1, "predicted_delinquency_at_mob6": 1}],
    }
    with (
        patch.object(agent, "predict_cohorts", return_value=result),
        patch(
            "multi_agent_framework.agent_manager.chat",
            side_effect=RuntimeError("interpretation unavailable"),
        ),
    ):
        actual = agent.analyze_cohorts([{"ACCOUNTS": 12}])

    assert actual == {
        **result,
        "interpretation_error": "interpretation unavailable",
    }


def test_query_service_uses_registered_cohort_predictor():
    service = QueryService.__new__(QueryService)
    service._system = Mock()
    result = {"tipo": "prediccion_morosidad_cohortes"}
    service._system.predict_cohort_delinquency.return_value = result

    actual = asyncio.run(service.predict_cohort_delinquency([{"ACCOUNTS": 12}]))

    assert actual == result
    service._system.predict_cohort_delinquency.assert_called_once_with(
        [{"ACCOUNTS": 12}]
    )
