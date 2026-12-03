"""Preprocessing utilities for the synthetic cohort decision tree."""

import pandas as pd
from sklearn.model_selection import train_test_split

TARGET = "delinquency_at_mob6"

CATEGORICAL_FEATURES = [
    "VINTAGE",
    "STRATEGY",
    "STRATEGY_SEGMENT",
    "PRODUCT",
    "CHANNEL",
    "AGE_TAG",
    "SCORE_TAG",
]

NUMERIC_FEATURES = ["ACCOUNTS"]

FEATURES = CATEGORICAL_FEATURES + NUMERIC_FEATURES

REQUIRED_COLUMNS = FEATURES + [TARGET]


def load_training_data(csv_path):
    """Load and validate the labeled cohort dataset."""
    df = pd.read_csv(csv_path)

    missing = set(REQUIRED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    if df[REQUIRED_COLUMNS].isnull().any().any():
        raise ValueError("The dataset contains missing values.")

    if not set(df[TARGET].unique()).issubset({0, 1}):
        raise ValueError("Target must contain only 0 and 1.")

    return df



def split_data(df, random_state=42):
    """Split data into 60% train, 20% validation and 20% test."""

    X = df[FEATURES].copy()
    y = df[TARGET].copy()

    # First: separate 20% for testing
    X_train_val, X_test, y_train_val, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=random_state,
        stratify=y,
    )

    # Second: separate 25% of the remaining 80% for validation
    # This produces 20% validation and 60% training overall.
    X_train, X_val, y_train, y_val = train_test_split(
        X_train_val,
        y_train_val,
        test_size=0.25,
        random_state=random_state,
        stratify=y_train_val,
    )

    return X_train, X_val, X_test, y_train, y_val, y_test
