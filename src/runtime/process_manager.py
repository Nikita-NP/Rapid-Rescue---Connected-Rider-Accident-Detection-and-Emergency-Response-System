"""Process helper utilities for RideGuard workers."""
from __future__ import annotations

import os
import signal
import socket
from pathlib import Path

from src.common import PROJECT_ROOT

PID_DIR = PROJECT_ROOT / "runtime_state" / "pids"


def pid_file(name: str) -> Path:
    PID_DIR.mkdir(parents=True, exist_ok=True)
    return PID_DIR / f"{name}.pid"


def process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def write_pid(name: str, pid: int) -> None:
    pid_file(name).write_text(str(pid), encoding="utf-8")


def read_pid(name: str) -> int | None:
    path = pid_file(name)
    if not path.exists():
        return None
    try:
        pid = int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        path.unlink(missing_ok=True)
        return None
    if not process_alive(pid):
        path.unlink(missing_ok=True)
        return None
    return pid


def stop_pid(name: str) -> bool:
    pid = read_pid(name)
    if pid is None:
        return False
    os.kill(pid, signal.SIGTERM)
    pid_file(name).unlink(missing_ok=True)
    return True


def port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0
