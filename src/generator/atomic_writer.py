"""Atomic JSON file publication."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def write_json_atomic(directory: Path, filename: str, payload: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    final_path = directory / filename
    temp_path = directory / f".{filename}.{os.getpid()}.tmp"
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True).encode("utf-8")
    with temp_path.open("wb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp_path, final_path)
    return final_path
