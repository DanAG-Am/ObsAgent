"""Prediction utilities for the synthetic cohort decision tree."""

from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from fraud_detection.cohort.preprocessing import (
    CATEGORICAL_FEATURES,
    FEATURES,
    NUMERIC_FEATURES,
    load_training_data,
)


DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[2]
    / "models"
    / "cohort_decision_tree_tuned.joblib"
)


def load_cohort_data(csv_path):
    """Load and validate unlabeled cohort data."""
    if hasattr(csv_path, "seek"):
        csv_path.seek(0)
    df = pd.read_csv(csv_path)

    missing = set(FEATURES) - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    if df.empty:
        raise ValueError("The dataset contains no cohort rows.")

    if df[FEATURES].isnull().any().any():
        raise ValueError("The dataset contains missing values.")

    return df


@lru_cache(maxsize=1)
def load_cohort_model(model_path: Path = DEFAULT_MODEL_PATH) -> Any:
    return joblib.load(model_path)


def predict_cohorts(
    csv_path,
    model_path=DEFAULT_MODEL_PATH,
    output_path=None,
):
    """Predict delinquency for unlabeled cohorts."""

    model = load_cohort_model(Path(model_path))
    df = load_cohort_data(csv_path)

    X = df[FEATURES].copy()

    predictions = model.predict(X)
    probabilities = model.predict_proba(X)

    class_one_index = list(model.classes_).index(1)

    results = df.copy()
    results["predicted_delinquency_at_mob6"] = predictions
    results["probability_delinquency_at_mob6"] = (
        probabilities[:, class_one_index]
    )

    if output_path is not None:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        results.to_csv(output_path, index=False)

    return results


def _decision_feature_label(feature_index: int, encoder: Any) -> str:
    offset = 0
    for feature, categories in zip(CATEGORICAL_FEATURES, encoder.categories_):
        category_count = len(categories)
        if feature_index < offset + category_count:
            category = categories[feature_index - offset]
            if hasattr(category, "item"):
                category = category.item()
            return f"{feature} == {category!r}"
        offset += category_count

    numeric_index = feature_index - offset
    if numeric_index < 0 or numeric_index >= len(NUMERIC_FEATURES):
        raise ValueError("The tuned model contains an unrecognized input feature.")
    return NUMERIC_FEATURES[numeric_index]


def explain_cohort_prediction(
    cohort: dict[str, Any],
    model_path: Path = DEFAULT_MODEL_PATH,
) -> dict[str, Any]:
    """Return the tuned tree's branch decisions for one cohort."""
    missing = [feature for feature in FEATURES if feature not in cohort]
    if missing:
        raise ValueError(f"Missing columns: {missing}")

    frame = pd.DataFrame(
        [{feature: cohort[feature] for feature in FEATURES}],
        columns=FEATURES,
    )
    if frame.isnull().any().any():
        raise ValueError("The cohort contains missing feature values.")

    model = load_cohort_model(Path(model_path))
    preprocessor = model.named_steps["preprocessor"]
    classifier = model.named_steps["classifier"]
    transformed = preprocessor.transform(frame)
    node_indicator = classifier.decision_path(transformed)
    node_ids = node_indicator.indices[
        node_indicator.indptr[0]:node_indicator.indptr[1]
    ]
    if len(node_ids) == 0:
        raise RuntimeError("The tuned model did not return a decision path.")

    steps = []
    for node_id in node_ids[:-1]:
        feature_index = int(classifier.tree_.feature[node_id])
        value = float(transformed[0, feature_index])
        threshold = float(classifier.tree_.threshold[node_id])
        went_left = value <= threshold
        steps.append({
            "feature": _decision_feature_label(
                feature_index,
                preprocessor.named_transformers_["categorical"],
            ),
            "value": value,
            "operator": "<=" if went_left else ">",
            "threshold": threshold,
            "branch": "izquierda" if went_left else "derecha",
        })

    prediction = model.predict(frame)[0]
    class_one_index = list(model.classes_).index(1)
    probability = model.predict_proba(frame)[0][class_one_index]
    return {
        "steps": steps,
        "leaf_node": int(node_ids[-1]),
        "predicted_delinquency_at_mob6": int(prediction),
        "probability_delinquency_at_mob6": float(probability),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument(
        "--model",
        default=str(DEFAULT_MODEL_PATH),
    )
    parser.add_argument(
        "--output",
        default="fraud_detection/cohort/data/cohort_holdout_predictions.csv",
    )

    args = parser.parse_args()

    results = predict_cohorts(
        csv_path=args.data,
        model_path=args.model,
        output_path=args.output,
    )

    print("Cohort predictions completed.")
    print(f"Total groups: {len(results)}")
    print("\nPredicted classes:")
    print(results["predicted_delinquency_at_mob6"].value_counts())
    print(f"\nResults saved at: {args.output}")
