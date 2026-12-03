
"""Hyperparameter tuning for the synthetic cohort decision tree."""

from pathlib import Path

import joblib
import pandas as pd

from sklearn.model_selection import GridSearchCV, PredefinedSplit
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
)

from fraud_detection.cohort.preprocessing import (
    load_training_data,
    split_data,
)
from fraud_detection.cohort.train import build_pipeline


MODEL_PATH = Path("models/cohort_decision_tree_tuned.joblib")


def tune_decision_tree(csv_path):
    """Tune the decision tree using a 60/20/20 data split."""

    df = load_training_data(csv_path)

    X_train, X_val, X_test, y_train, y_val, y_test = split_data(df)

    # Combine training and validation data for GridSearchCV.
    X_search = pd.concat([X_train, X_val], ignore_index=True)
    y_search = pd.concat([y_train, y_val], ignore_index=True)

    # -1: training observations
    #  0: validation observations
    test_fold = (
        [-1] * len(X_train)
        + [0] * len(X_val)
    )

    validation_split = PredefinedSplit(test_fold)

    pipeline = build_pipeline()

    param_grid = {
        "classifier__max_depth": [8, 12, 16, None],
        "classifier__min_samples_leaf": [1, 5, 10, 20],
        "classifier__min_samples_split": [2, 10, 20],
        "classifier__class_weight": [None, "balanced"],
    }

    search = GridSearchCV(
        estimator=pipeline,
        param_grid=param_grid,
        scoring="f1_macro",
        cv=validation_split,
        n_jobs=-1,
        verbose=1,
        refit=False,
    )

    # Select the best hyperparameters using the validation set.
    search.fit(X_search, y_search)

    # Refit the selected configuration using training and validation data.
    best_model = build_pipeline()
    best_model.set_params(**search.best_params_)
    best_model.fit(X_search, y_search)

    # Evaluate the final model on the untouched test set.
    predictions = best_model.predict(X_test)

    print("\n========== DATA SPLIT ==========")
    print(f"Training groups: {len(X_train)}")
    print(f"Validation groups: {len(X_val)}")
    print(f"Testing groups: {len(X_test)}")

    print("\n========== BEST PARAMETERS ==========")
    print(search.best_params_)

    print("\n========== VALIDATION ==========")
    print(f"Best validation macro F1: {search.best_score_:.6f}")

    print("\n========== TEST METRICS ==========")
    print(f"Accuracy: {accuracy_score(y_test, predictions):.6f}")
    print(
        f"Precision: "
        f"{precision_score(y_test, predictions, zero_division=0):.6f}"
    )
    print(
        f"Recall: "
        f"{recall_score(y_test, predictions, zero_division=0):.6f}"
    )
    print(
        f"Macro F1: "
        f"{f1_score(y_test, predictions, average='macro'):.6f}"
    )
    print(
        f"Class 1 F1: "
        f"{f1_score(y_test, predictions, pos_label=1):.6f}"
    )

    tree = best_model.named_steps["classifier"]

    print("\n========== TREE COMPLEXITY ==========")
    print(f"Depth: {tree.get_depth()}")
    print(f"Leaves: {tree.get_n_leaves()}")

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_model, MODEL_PATH)

    print(f"\nTuned model saved at: {MODEL_PATH}")

    results = {
        "y_test": y_test,
        "y_pred": predictions,
        "X_test": X_test,
        "train_size": len(X_train),
        "validation_size": len(X_val),
        "test_size": len(X_test),
        "best_params": search.best_params_,
        "validation_macro_f1": search.best_score_,
        "test_accuracy": accuracy_score(y_test, predictions),
        "test_precision": precision_score(
            y_test, predictions, zero_division=0
        ),
        "test_recall": recall_score(
            y_test, predictions, zero_division=0
        ),
        "test_macro_f1": f1_score(y_test, predictions, average="macro"),
        "model_path": str(MODEL_PATH),
    }

    return best_model, results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    args = parser.parse_args()

    tune_decision_tree(args.data)