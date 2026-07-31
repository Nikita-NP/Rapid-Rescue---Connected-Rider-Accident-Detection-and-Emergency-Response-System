"""Model-contract feature engineering shared by training and streaming."""
from __future__ import annotations

import numpy as np
import pandas as pd

FEATURES = [
    "Acc_X", "Acc_Y", "Acc_Z", "Gyro_X", "Gyro_Y", "Gyro_Z", "Speed",
    "Acceleration_Magnitude", "Gyroscope_Magnitude", "G_Force",
]


def engineer(frame: pd.DataFrame, gravity: float = 9.80665) -> pd.DataFrame:
    """Return a copy with numeric model features and derived magnitudes.

    Metadata columns are converted only when present, which allows the same
    function to process both historical training data and live stream rows.
    """
    result = frame.copy()
    numeric = [
        "Acc_X", "Acc_Y", "Acc_Z", "Gyro_X", "Gyro_Y", "Gyro_Z", "Speed",
        "Latitude", "Longitude", "Sequence_Number",
    ]
    for column in numeric:
        if column in result.columns:
            result[column] = pd.to_numeric(result[column], errors="coerce")
    required = ["Acc_X", "Acc_Y", "Acc_Z", "Gyro_X", "Gyro_Y", "Gyro_Z", "Speed"]
    missing = [column for column in required if column not in result.columns]
    if missing:
        raise ValueError(f"Feature engineering is missing columns: {missing}")
    result["Acceleration_Magnitude"] = np.sqrt(
        result["Acc_X"] ** 2 + result["Acc_Y"] ** 2 + result["Acc_Z"] ** 2
    )
    result["Gyroscope_Magnitude"] = np.sqrt(
        result["Gyro_X"] ** 2 + result["Gyro_Y"] ** 2 + result["Gyro_Z"] ** 2
    )
    result["G_Force"] = result["Acceleration_Magnitude"] / float(gravity)
    return result


def validity_mask(frame: pd.DataFrame) -> pd.Series:
    required = [
        "Ride_ID", "Rider_ID", "Timestamp", "Sequence_Number", "Acc_X", "Acc_Y",
        "Acc_Z", "Gyro_X", "Gyro_Y", "Gyro_Z", "Speed", "Latitude", "Longitude",
    ]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        return pd.Series(False, index=frame.index)
    mask = frame[required].notna().all(axis=1)
    mask &= frame["Latitude"].between(-90, 90)
    mask &= frame["Longitude"].between(-180, 180)
    mask &= frame["Speed"].between(0, 350)
    return mask
