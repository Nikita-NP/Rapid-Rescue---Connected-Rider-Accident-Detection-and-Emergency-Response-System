# Rapid Rescue Final Testing Report

## Artifact validation environment

- Python: 3.13 build environment
- Browser UI runtime: not available in the build container
- Streamlit, PySpark and PyArrow target-runtime validation: executed by the included Colab notebook after installation

## Executed automated tests

Command:

```bash
python -m pytest -q
```

Result:

```text
17 passed
```

Validated behaviours include:

1. Sofiya and Nikita authenticate and remain bidirectionally linked.
2. Family Details shows Nikita for Sofiya and Sofiya for Nikita with configured contact numbers.
3. Readings 1–15 remain normal and update 16 is impact-like.
4. A supplied road geometry is followed without cutting across buildings.
5. The rider route selects the shortest available OSRM alternative.
6. Movement remains close to 40 km/h.
7. The saved model flags the impact-like reading.
8. The 15-second timeout path contains automatic escalation and the confirmation-popup message.
9. `I AM SAFE` resumes the same ride without alerting the connected rider.
10. Ambulance stages have separate durations before road transport begins.
11. Transport ends at the selected hospital.
12. Route-distance hospital ranking and fallback behaviour remain correct.
13. Hospital and route details persist in SQLite.
14. Completed rides are available immediately while durable history writing completes.
15. Historical live alerts remain hidden after logout and fresh login.
16. Raw Streamlit stack traces are disabled for end users.
17. Streamlit toolbar/status selectors and reduced marker sizes are present in the UI build.

## Additional validation

- Python compilation for `src`, `app`, `scripts` and `tests`: PASS
- Colab notebook JSON parsing: PASS
- Final ZIP integrity: validated during packaging
- Runtime state cleaned before packaging: PASS

## Target-runtime status

The build environment did not have Streamlit, PySpark or PyArrow installed, so interactive browser rendering and a live Spark micro-batch were not executed here. The included Colab notebook installs the pinned dependencies, runs the complete automated test suite and verifies Streamlit health before generating the dashboard link.
