"""Reproducible offline candidate training and champion selection."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import ExtraTreesClassifier, GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.common import PROJECT_ROOT
from src.streaming.feature_engineering import FEATURES, engineer


def _threshold(y_true: pd.Series, probability: np.ndarray, minimum_precision: float = 0.65) -> float:
    choices: list[tuple[tuple[float, float, float, float], float]] = []
    for value in np.arange(0.05, 0.951, 0.01):
        predicted = probability >= value
        precision = precision_score(y_true, predicted, zero_division=0)
        if precision < minimum_precision:
            continue
        recall = recall_score(y_true, predicted)
        f1 = f1_score(y_true, predicted)
        choices.append(((recall, f1, precision, -value), float(value)))
    return max(choices)[1] if choices else 0.5


def _metrics(y_true: pd.Series, probability: np.ndarray, threshold: float) -> dict:
    predicted = (probability >= threshold).astype(int)
    matrix = confusion_matrix(y_true, predicted)
    return {
        "threshold": threshold,
        "recall": recall_score(y_true, predicted),
        "precision": precision_score(y_true, predicted, zero_division=0),
        "f1": f1_score(y_true, predicted),
        "pr_auc": average_precision_score(y_true, probability),
        "roc_auc": roc_auc_score(y_true, probability),
        "false_negatives": int(matrix[1, 0]),
        "confusion_matrix": matrix.tolist(),
    }


def train(input_csv: Path, output_dir: Path) -> dict:
    input_csv = input_csv.resolve()
    output_dir = output_dir.resolve()
    frame = pd.read_csv(input_csv)
    required = {"Acc_X", "Acc_Y", "Acc_Z", "Gyro_X", "Gyro_Y", "Gyro_Z", "Speed_kmh", "Crash_Label"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Training CSV is missing columns: {missing}")
    frame = frame.rename(columns={"Speed_kmh": "Speed"})
    frame = engineer(frame)
    X = frame[FEATURES].astype(float)
    y = frame["Crash_Label"].astype(int)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=42,
    )
    candidates = {
        "LogisticRegression": Pipeline([
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=1500, class_weight="balanced", random_state=42)),
        ]),
        "RandomForest": RandomForestClassifier(
            n_estimators=250, min_samples_leaf=2, class_weight="balanced", n_jobs=-1, random_state=42,
        ),
        "GradientBoosting": GradientBoostingClassifier(
            n_estimators=150, learning_rate=0.05, max_depth=3, random_state=42,
        ),
        "ExtraTrees": ExtraTreesClassifier(
            n_estimators=250, min_samples_leaf=2, class_weight="balanced", n_jobs=-1, random_state=42,
        ),
    }
    cv = StratifiedKFold(n_splits=4, shuffle=True, random_state=42)
    validation: dict[str, dict] = {}
    fitted: dict[str, object] = {}
    for name, model in candidates.items():
        probability = cross_val_predict(
            model, X_train, y_train, cv=cv, method="predict_proba", n_jobs=-1,
        )[:, 1]
        threshold = _threshold(y_train, probability)
        validation[name] = _metrics(y_train, probability, threshold)
        model.fit(X_train, y_train)
        fitted[name] = model
    champion_name = max(
        validation,
        key=lambda name: (
            validation[name]["recall"], -validation[name]["false_negatives"],
            validation[name]["f1"], validation[name]["pr_auc"], validation[name]["precision"],
        ),
    )
    champion = fitted[champion_name]
    threshold = float(validation[champion_name]["threshold"])
    test_probability = champion.predict_proba(X_test)[:, 1]
    test_metrics = _metrics(y_test, test_probability, threshold)
    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(champion, output_dir / "champion_model.joblib")
    metrics = {
        "data_provenance": "User-provided road_accident_imu_dataset_8000.csv; external source provenance was not independently verified in this build environment.",
        "rows": len(frame), "train_rows": len(X_train), "test_rows": len(X_test),
        "class_distribution": {str(k): int(v) for k, v in y.value_counts().sort_index().items()},
        "selection_data": "Four-fold cross-validated training split only",
        "champion": champion_name,
        "candidate_validation_metrics": validation,
        "untouched_test_metrics": test_metrics,
    }
    (output_dir / "evaluation_metrics.json").write_text(json.dumps(metrics, indent=2, default=float), encoding="utf-8")
    metadata = {
        "project": "RideGuard", "model_name": champion_name, "model_version": "4.0.0",
        "python_build_version": platform.python_version(), "target_python_version": "3.11", "sklearn_build_version": sklearn.__version__,
        "training_data": str(input_csv.relative_to(PROJECT_ROOT)),
        "training_data_sha256": __import__("hashlib").sha256(input_csv.read_bytes()).hexdigest(),
        "training_data_provenance": metrics["data_provenance"],
        "selection_priority": ["recall", "false_negatives", "f1", "pr_auc", "precision"],
    }
    (output_dir / "model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    contract = {
        "feature_contract_version": "4.0.0", "features": FEATURES,
        "dtypes": {feature: "float64" for feature in FEATURES},
        "gravity_constant_m_s2": 9.80665, "target": "Crash_Label",
        "model_version": "4.0.0", "threshold": threshold,
        "excluded_metadata": ["Ride_ID", "Rider_ID", "Latitude", "Longitude", "Timestamp", "Scenario", "Scenario_Phase", "Event_ID"],
    }
    (output_dir / "feature_contract.json").write_text(json.dumps(contract, indent=2), encoding="utf-8")
    (output_dir / "preprocessing_metadata.json").write_text(
        json.dumps({"feature_engineering": ["Acceleration_Magnitude", "Gyroscope_Magnitude", "G_Force"], "imputation": "None; invalid live rows are quarantined"}, indent=2),
        encoding="utf-8",
    )
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-csv", type=Path, default=PROJECT_ROOT / "data/raw/road_accident_imu_dataset_8000.csv")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "models")
    args = parser.parse_args()
    print(json.dumps(train(args.input_csv, args.output_dir), indent=2, default=float))


if __name__ == "__main__":
    main()
