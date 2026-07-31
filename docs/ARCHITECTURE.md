# Architecture

`run_system.py` supervises four isolated processes: Streamlit UI, stateful generator, local PySpark Structured Streaming, and emergency workflow. SQLite in WAL mode is the transactional control plane. JSON files are the streaming source. Parquet stores append-only analytical history. Live OpenStreetMap provides named hospitals and OSRM is attempted for a road-shaped route; a geospatial interpolation remains available for movement when routing is unavailable.

The two authenticated accounts, Sofiya and Nikita, are linked bidirectionally. Only one ride is active at a time, so both browser sessions observe the same active lifecycle through the same interface and one map per session.
