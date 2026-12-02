"""Hyperparameter tuning for the synthetic cohort decision tree."""

import joblib

from sklearn.model_selection import GridSearchCV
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


def tune_decision_tree(csv_path):
    df = load_training_data(csv_path)

    X_train, X_test, y_train, y_test = split_data(df)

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
        cv=3,
        n_jobs=-1,
        verbose=1,
    )

    search.fit(X_train, y_train)

    best_model = search.best_estimator_
    predictions = best_model.predict(X_test)

    print("\n========== BEST PARAMETERS ==========")
    print(search.best_params_)

    print("\n========== CROSS VALIDATION ==========")
    print("Best CV macro F1:", search.best_score_)

    print("\n========== TEST METRICS ==========")
    print("Accuracy:", accuracy_score(y_test, predictions))
    print("Precision:", precision_score(y_test, predictions))
    print("Recall:", recall_score(y_test, predictions))
    print("Macro F1:", f1_score(y_test, predictions, average="macro"))
    print("Class 1 F1:", f1_score(y_test, predictions))

    tree = best_model.named_steps["classifier"]

    print("\n========== TREE COMPLEXITY ==========")
    print("Depth:", tree.get_depth())
    print("Leaves:", tree.get_n_leaves())

    joblib.dump(
        best_model,
        "models/cohort_decision_tree_tuned.joblib",
    )

    print("\nTuned model saved successfully.")

    results = {
        "y_test": y_test,
        "y_pred": predictions,
        "X_test": X_test,
        "train_size": len(X_train),
        "test_size": len(X_test),
        "best_params": search.best_params_,
        "cv_macro_f1": search.best_score_,
        "model_path": "models/cohort_decision_tree_tuned.joblib",
    }

    return best_model, results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    args = parser.parse_args()

    tune_decision_tree(args.data)
