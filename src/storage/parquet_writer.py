"""Append-only Parquet writer with JSONL fallback for missing PyArrow."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Iterable

from src.common import PROJECT_ROOT, utc_now
from src.storage.parquet_schemas import arrow_schema, normalize_record


def append_records(dataset: str, records: Iterable[dict[str, Any]]) -> Path | None:
    normalized = [normalize_record(dataset, record) for record in records]
    if not normalized:
        return None
    root = PROJECT_ROOT / "storage" / "parquet" / dataset
    root.mkdir(parents=True, exist_ok=True)
    stamp = utc_now().replace(":", "").replace("-", "")
    token = uuid.uuid4().hex[:10]
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
        table = pa.Table.from_pylist(normalized, schema=arrow_schema(dataset))
        path = root / f"part-{stamp}-{token}.parquet"
        pq.write_table(table, path, compression="snappy")
        return path
    except ImportError:
        # Verification reports this as degraded; runtime history is still not lost.
        path = root / f"part-{stamp}-{token}.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for record in normalized:
                handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        return path
