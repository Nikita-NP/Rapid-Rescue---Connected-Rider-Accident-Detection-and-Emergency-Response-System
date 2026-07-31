"""Start Rapid Rescue in Google Colab with proxy-safe Streamlit settings."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "logs" / "colab_system.log"


def main() -> int:
    os.chdir(ROOT)
    (ROOT / "logs").mkdir(exist_ok=True)
    subprocess.run([sys.executable, "run_system.py", "--stop"], check=False)
    env = os.environ.copy()
    env.update({"PYTHONUNBUFFERED":"1","JAVA_HOME":"/usr/lib/jvm/java-17-openjdk-amd64","SPARK_LOCAL_IP":"127.0.0.1"})
    handle = LOG.open("w", encoding="utf-8")
    process = subprocess.Popen([sys.executable,"-u","run_system.py","--reset-active-state"], cwd=ROOT, env=env, stdout=handle, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(90):
        if process.poll() is not None:
            handle.close()
            print(LOG.read_text(encoding="utf-8", errors="replace")[-8000:])
            raise SystemExit("Rapid Rescue stopped before Streamlit became healthy.")
        try:
            if requests.get("http://127.0.0.1:8501/_stcore/health", timeout=1).status_code == 200:
                print("Streamlit health: OK")
                print(f"Supervisor PID: {process.pid}")
                return 0
        except requests.RequestException:
            pass
        time.sleep(1)
    raise SystemExit("Streamlit did not become healthy within 90 seconds.")

if __name__ == "__main__":
    raise SystemExit(main())
