"""Validate that the resilient hospital lookup patch is installed."""
from __future__ import annotations

import importlib
from pathlib import Path

from src.common import PROJECT_ROOT

def main() -> int:
    path = PROJECT_ROOT / "src" / "hospitals" / "overpass_client.py"
    text = path.read_text(encoding="utf-8")
    required = (
        "NOMINATIM_FALLBACK",
        "effective_total_budget = max(30.0",
        "OVERPASS_ENDPOINTS",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise SystemExit(f"Hospital lookup patch incomplete: {missing}")
    import src.hospitals.overpass_client as overpass_client
    import src.hospitals.hospital_service as hospital_service
    importlib.reload(overpass_client)
    importlib.reload(hospital_service)
    print("Hospital lookup patch: PASS")
    print("Overpass primary + one-request Nominatim fallback enabled.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
