# Fraud detection limitations

## Purpose
The cohort decision tree in the frontend predicts delinquency at MOB 6; it is
not a fraud detector. Do not present its output as a fraud classification.

## Required inputs
- Cohort features: `VINTAGE`, `STRATEGY`, `STRATEGY_SEGMENT`, `PRODUCT`,
  `CHANNEL`, `AGE_TAG`, `SCORE_TAG`, and `ACCOUNTS`.
- The tuned model at `models/cohort_decision_tree_tuned.joblib`.

## Procedure
Use the cohort prediction tab and its `predecir_morosidad` tool for the
delinquency target. For a fraud request, state that this interface does not
provide fraud classification rather than applying the cohort model.

## Forbidden behavior
- Do not label cohort predictions as fraud or legitimacy classifications.
- Do not infer causes or recommend operational actions from model predictions.
- Do not treat predicted probabilities as necessarily calibrated.
- Do not claim the tuned model has been independently validated for operational
  decisions.
- If the tuned model or cohort features are unavailable, report the explicit
  error instead of presenting a successful prediction.
