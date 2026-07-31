"""Validate the saved model and retrain from the bundled user-provided CSV when required."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    try:
        from src.streaming.model_inference import load_bundle
        model, contract = load_bundle()
        if not hasattr(model, "predict_proba") or not contract.get("features"):
            raise ValueError("model bundle contract is incomplete")
        print("Rapid Rescue model bundle: READY")
        return 0
    except Exception as exc:
        print(f"Saved model could not be loaded in this runtime: {exc}")
        print("Retraining from data/raw/road_accident_imu_dataset_8000.csv ...")
        from src.ml.train_model import train
        train(ROOT / "data/raw/road_accident_imu_dataset_8000.csv", ROOT / "models")
        from src.streaming.model_inference import load_bundle
        load_bundle.cache_clear()
        load_bundle()
        print("Rapid Rescue model bundle: RETRAINED AND READY")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
