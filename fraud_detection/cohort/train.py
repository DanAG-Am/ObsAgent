"""Train a decision tree on the synthetic cohort dataset."""

from pathlib import Path

import joblib

from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.tree import DecisionTreeClassifier

from fraud_detection.cohort.preprocessing import (
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    load_training_data,
    split_data,
)


MODEL_PATH = Path("models/cohort_decision_tree.joblib")


def build_pipeline():
    """Build preprocessing and decision tree pipeline."""

    preprocessor = ColumnTransformer(
        transformers=[
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                CATEGORICAL_FEATURES,
            ),
            ("numeric", "passthrough", NUMERIC_FEATURES),
        ]
    )

    classifier = DecisionTreeClassifier(
        criterion="gini",
        random_state=42,
    )

    return Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            ("classifier", classifier),
        ]
    )


def train_decision_tree(
    csv_path,
    model_path=MODEL_PATH,
    test_size=0.20,
    random_state=42,
):
    """Train the model and return the model and test predictions."""

    df = load_training_data(csv_path)

    X_train, X_test, y_train, y_test = split_data(
        df,
        test_size=test_size,
        random_state=random_state,
    )

    model = build_pipeline()
    model.fit(X_train, y_train)

    y_pred = model.predict(X_test)

    model_path = Path(model_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)

    joblib.dump(model, model_path)

    results = {
        "y_test": y_test,
        "y_pred": y_pred,
        "X_test": X_test,
        "train_size": len(X_train),
        "test_size": len(X_test),
        "model_path": str(model_path),
    }

    return model, results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument(
        "--model",
        default=str(MODEL_PATH),
    )

    args = parser.parse_args()

    model, results = train_decision_tree(
        csv_path=args.data,
        model_path=args.model,
    )

    print("Decision Tree training completed.")
    print(f"Training groups: {results['train_size']}")
    print(f"Testing groups: {results['test_size']}")
    print(f"Model saved at: {results['model_path']}")
    print("\nClass predictions:")
    print(results["y_pred"][:10])
