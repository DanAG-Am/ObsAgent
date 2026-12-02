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


def split_data(df, test_size=0.20, random_state=42):
    """Split groups randomly while preserving class proportions."""
    X = df[FEATURES].copy()
    y = df[TARGET].copy()

    return train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=random_state,
        stratify=y,
    )
