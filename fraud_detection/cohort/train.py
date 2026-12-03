
"""Train a decision tree on the synthetic cohort dataset."""

from pathlib import Path

import joblib

from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    classification_report,
)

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
    random_state=42,
):
    """Train the decision tree using 60/20/20 data split."""

    df = load_training_data(csv_path)

    (
        X_train,
        X_val,
        X_test,
        y_train,
        y_val,
        y_test,
    ) = split_data(
        df,
        random_state=random_state,
    )

    # Train only with the training set
    model = build_pipeline()
    model.fit(X_train, y_train)

    # Evaluate on validation set
    y_val_pred = model.predict(X_val)

    # Evaluate on test set
    y_test_pred = model.predict(X_test)

    # Save model
    model_path = Path(model_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path)

    results = {
        "y_val": y_val,
        "y_val_pred": y_val_pred,
        "y_test": y_test,
        "y_pred": y_test_pred,
        "X_test": X_test,
        "train_size": len(X_train),
        "validation_size": len(X_val),
        "test_size": len(X_test),
        "validation_accuracy": accuracy_score(y_val, y_val_pred),
        "test_accuracy": accuracy_score(y_test, y_test_pred),
        "model_path": str(model_path),
        "precision": precision_score(y_test, y_test_pred, zero_division=0),
    "recall": recall_score(y_test, y_test_pred, zero_division=0),
    "macro_f1": f1_score(y_test, y_test_pred, average="macro"),
    "class_1_f1": f1_score(y_test, y_test_pred, pos_label=1),
    "confusion_matrix": confusion_matrix(y_test, y_test_pred),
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
    print(f"Validation groups: {results['validation_size']}")
    print(f"Testing groups: {results['test_size']}")

    print(f"\nValidation Accuracy: {results['validation_accuracy']:.4f}")
    print(f"Test Accuracy: {results['test_accuracy']:.4f}")

    print("\nTest Classification Report:")
    print(classification_report(results["y_test"], results["y_pred"]))

    metrics = results

    print("\n========== TEST METRICS ==========")
    print(f"Precision: {metrics['precision']:.6f}")
    print(f"Recall: {metrics['recall']:.6f}")
    print(f"Macro F1: {metrics['macro_f1']:.6f}")
    print(f"Class 1 F1: {metrics['class_1_f1']:.6f}")

    print("\n========== CONFUSION MATRIX ==========")
    print(metrics["confusion_matrix"])

    print(f"\nModel saved at: {results['model_path']}")