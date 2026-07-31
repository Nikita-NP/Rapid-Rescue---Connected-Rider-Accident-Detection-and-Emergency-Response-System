"""Champion model and feature-contract loader."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from src.common import PROJECT_ROOT


@lru_cache(maxsize=1)
def load_bundle():
    model = joblib.load(PROJECT_ROOT / "models" / "champion_model.joblib")
    contract = json.loads((PROJECT_ROOT / "models" / "feature_contract.json").read_text(encoding="utf-8"))
    return model, contract


def predict_probabilities(frame: pd.DataFrame):
    model, contract = load_bundle()
    features = contract["features"]
    missing = [feature for feature in features if feature not in frame.columns]
    if missing:
        raise ValueError(f"Missing model features: {missing}")
    probabilities = model.predict_proba(frame[features].astype(float))[:, 1]
    return probabilities, float(contract.get("threshold", 0.5)), contract
