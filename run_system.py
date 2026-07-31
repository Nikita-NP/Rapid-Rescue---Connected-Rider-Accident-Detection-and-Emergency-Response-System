"""Single Rapid Rescue process supervisor entrypoint."""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from src.common import PROJECT_ROOT, load_config
from src.integration.environment_check import collect_environment
from src.runtime.database import init_db, reset_active_state
from src.runtime.process_manager import port_available, read_pid, stop_pid, write_pid

WORKERS = {
    "generator": [sys.executable, "-m", "src.generator.generator_worker"],
    "spark": [sys.executable, "-m", "src.streaming.spark_worker"],
    "workflow": [sys.executable, "-m", "src.emergency.workflow_worker"],
}


def stop_all() -> None:
    for name in ["streamlit", "workflow", "spark", "generator", "supervisor"]:
        try:
            stop_pid(name)
        except Exception as exc:
            print(f"Warning while stopping {name}: {exc}")


def status() -> int:
    for name in ["supervisor", "generator", "spark", "workflow", "streamlit"]:
        print(f"{name:12s}: {read_pid(name) or 'STOPPED'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Rapid Rescue system supervisor")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--reset-active-state", action="store_true")
    parser.add_argument("--clear-history", action="store_true")
    parser.add_argument("--streamlit-port", type=int, default=None)
    args = parser.parse_args()

    if args.stop:
        stop_all()
        print("Rapid Rescue stop signals sent.")
        return 0
    if args.status:
        return status()

    os.chdir(PROJECT_ROOT)
    init_db()
    if args.reset_active_state:
        reset_active_state(preserve_history=not args.clear_history)
        for directory in [PROJECT_ROOT / "streaming_data" / "input_json", PROJECT_ROOT / "streaming_data" / "quarantine", PROJECT_ROOT / "streaming_data" / "transport_tracking"]:
            for path in directory.glob("*"):
                if path.is_file():
                    path.unlink(missing_ok=True)

    report = collect_environment(check_spark_session=False)
    try:
        from src.streaming.model_inference import load_bundle
        load_bundle()
    except Exception as exc:
        print(f"ERROR: Champion model could not be loaded: {exc}")
        print("Run: python scripts/ensure_model.py")
        return 2
    if not report["python_ok"]:
        print("ERROR: Python 3.11 is recommended. Current:", report["python_version"])
    if not report["disk_ok"]:
        print("ERROR: At least 8 GB free disk space is required before PySpark installation/run.")
        return 2
    if not report["java_ok"]:
        print("ERROR: Java 17 is required. Run the platform setup script.")
        return 2

    existing = read_pid("supervisor")
    if existing:
        print(f"Rapid Rescue is already supervised by PID {existing}.")
        return 1
    write_pid("supervisor", os.getpid())

    config = load_config()
    port = args.streamlit_port or int(config.get("streamlit_port", 8501))
    if not port_available(port):
        print(f"ERROR: Port {port} is already in use. Choose --streamlit-port 8502 or stop the old process.")
        return 2

    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    env["SPARK_LOCAL_IP"] = "127.0.0.1"
    env["PYSPARK_PYTHON"] = sys.executable
    env["PYSPARK_DRIVER_PYTHON"] = sys.executable
    env["RIDEGUARD_RUN_ID"] = time.strftime("%Y%m%dT%H%M%S")

    logs = PROJECT_ROOT / "logs"
    logs.mkdir(exist_ok=True)
    children: dict[str, subprocess.Popen] = {}
    handles = []

    def shutdown(*_):
        for process in children.values():
            if process.poll() is None:
                process.terminate()
        deadline = time.time() + 8
        for process in children.values():
            while process.poll() is None and time.time() < deadline:
                time.sleep(0.1)
            if process.poll() is None:
                process.kill()
        for handle in handles:
            handle.close()
        for name in list(children) + ["supervisor"]:
            from src.runtime.process_manager import pid_file
            pid_file(name).unlink(missing_ok=True)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        for name, command in WORKERS.items():
            handle = (logs / f"{name}.log").open("a", encoding="utf-8")
            handles.append(handle)
            process = subprocess.Popen(command, cwd=PROJECT_ROOT, env=env, stdout=handle, stderr=subprocess.STDOUT)
            children[name] = process
            write_pid(name, process.pid)
            time.sleep(1)
        streamlit_handle = (logs / "streamlit.log").open("a", encoding="utf-8")
        handles.append(streamlit_handle)
        streamlit_command = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app/streamlit_app.py",
            "--server.port",
            str(port),
            "--server.address",
            "0.0.0.0",
            "--server.headless",
            "true",
            "--server.enableCORS",
            "false",
            "--server.enableXsrfProtection",
            "false",
            "--server.enableWebsocketCompression",
            "false",
            "--server.fileWatcherType",
            "none",
            "--browser.gatherUsageStats",
            "false",
        ]
        streamlit_process = subprocess.Popen(streamlit_command, cwd=PROJECT_ROOT, env=env, stdout=streamlit_handle, stderr=subprocess.STDOUT)
        children["streamlit"] = streamlit_process
        write_pid("streamlit", streamlit_process.pid)
        print(f"Rapid Rescue started. Open http://localhost:{port}", flush=True)
        print("Press Ctrl+C to stop all child processes cleanly.", flush=True)

        # Keep the UI available even if a background worker fails. This is
        # especially important behind the Google Colab proxy: otherwise the
        # browser may show Streamlit's loading skeleton after the supervisor
        # kills the UI because Spark had a transient startup failure.
        restart_counts = {"generator": 0, "spark": 0, "workflow": 0}
        while True:
            for name, process in list(children.items()):
                return_code = process.poll()
                if return_code is None:
                    continue
                if name == "streamlit":
                    print(
                        f"Streamlit stopped with code {return_code}. "
                        "Check logs/streamlit.log.",
                        flush=True,
                    )
                    return 3
                if restart_counts.get(name, 0) < 2:
                    restart_counts[name] = restart_counts.get(name, 0) + 1
                    print(
                        f"Worker {name} stopped with code {return_code}; "
                        f"restarting ({restart_counts[name]}/2).",
                        flush=True,
                    )
                    replacement = subprocess.Popen(
                        WORKERS[name],
                        cwd=PROJECT_ROOT,
                        env=env,
                        stdout=handles[["generator", "spark", "workflow"].index(name)],
                        stderr=subprocess.STDOUT,
                    )
                    children[name] = replacement
                    write_pid(name, replacement.pid)
                else:
                    print(
                        f"Worker {name} failed after retries. "
                        f"The UI remains available; check logs/{name}.log.",
                        flush=True,
                    )
                    children.pop(name)
            time.sleep(1)
    finally:
        shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
