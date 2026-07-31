"""Environment preflight for macOS and Google Colab."""
from __future__ import annotations

import importlib.util
import json
import platform
import shutil
import subprocess
import sys
from typing import Any

from src.common import PROJECT_ROOT


def collect_environment(check_spark_session: bool = False) -> dict[str, Any]:
    free_gb = shutil.disk_usage(PROJECT_ROOT).free / (1024 ** 3)
    java_text = ""
    try:
        java_text = subprocess.run(["java", "-version"], capture_output=True, text=True, timeout=8).stderr.strip()
    except Exception as exc:
        java_text = str(exc)
    report = {
        "python_version": platform.python_version(),
        "python_ok": sys.version_info[:2] == (3, 11),
        "java_version_output": java_text,
        "java_ok": '17' in java_text,
        "free_disk_gb": round(free_gb, 2),
        "disk_ok": free_gb >= 8,
        "imports": {},
    }
    for name in ["numpy","pandas","sklearn","joblib","streamlit","pyarrow","pyspark","yaml","requests"]:
        report["imports"][name] = importlib.util.find_spec(name) is not None
    if check_spark_session and report["imports"]["pyspark"]:
        try:
            from pyspark.sql import SparkSession
            spark = SparkSession.builder.master("local[1]").appName("RideGuardEnvironmentCheck").config("spark.ui.enabled","false").getOrCreate()
            report["spark_session_ok"] = spark.range(1).count() == 1
            spark.stop()
        except Exception as exc:
            report["spark_session_ok"] = False
            report["spark_session_error"] = str(exc)
    return report


def main() -> None:
    report = collect_environment(check_spark_session=True)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
