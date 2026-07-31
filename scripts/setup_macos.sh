#!/usr/bin/env bash
set -euo pipefail

FREE_KB=$(df -Pk . | awk 'NR==2 {print $4}')
if [ "$FREE_KB" -lt 8388608 ]; then
  echo "At least 8 GB free disk space is required before installing PySpark."
  exit 2
fi
if ! command -v python3.11 >/dev/null 2>&1; then
  echo "Install Python 3.11: brew install python@3.11"
  exit 2
fi
if ! /usr/libexec/java_home -v 17 >/dev/null 2>&1; then
  echo "Install and register Java 17: brew install openjdk@17"
  exit 2
fi
rm -rf venv
python3.11 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install --no-cache-dir -r requirements_macos.txt
export JAVA_HOME=$(/usr/libexec/java_home -v 17)
export SPARK_LOCAL_IP=127.0.0.1
python scripts/ensure_model.py
python scripts/verify_system.py
