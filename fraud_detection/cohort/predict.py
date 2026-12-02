"""Prediction utilities for the synthetic cohort decision tree."""

from pathlib import Path

import joblib
import pandas as pd

from fraud_detection.cohort.preprocessing import (
    FEATURES,
    load_training_data,
)


DEFAULT_MODEL_PATH = Path("models/cohort_decision_tree.joblib")


def load_cohort_data(csv_path):
    """Load and validate unlabeled cohort data."""
    df = pd.read_csv(csv_path)

    missing = set(FEATURES) - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    if df[FEATURES].isnull().any().any():
        raise ValueError("The dataset contains missing values.")

    return df


def predict_cohorts(
    csv_path,
    model_path=DEFAULT_MODEL_PATH,
    output_path=None,
):
    """Predict delinquency for unlabeled cohorts."""

    model = joblib.load(model_path)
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
