#!/usr/bin/env bash
set -euo pipefail
apt-get update -qq
apt-get install -y -qq openjdk-17-jdk-headless
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
export PATH="$JAVA_HOME/bin:$PATH"
export SPARK_LOCAL_IP=127.0.0.1
python -m pip uninstall -y -q dataproc-spark-connect || true
python -m pip install -q --no-cache-dir -r requirements_colab.txt
python scripts/ensure_model.py
python scripts/verify_system.py
