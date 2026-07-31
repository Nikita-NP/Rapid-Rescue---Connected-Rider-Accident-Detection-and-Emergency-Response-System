# Google Colab setup — route-aware build

Run the included `COLAB_START_HERE.ipynb` cells in order.

1. Upload the latest route-aware ZIP.
2. Extract it into `/content/RideGuard_Workspace`.
3. Run `scripts/setup_colab.sh` to install Java 17 and pinned packages.
4. Run compilation, core tests and route-ranking tests.
5. Start the complete system using `scripts/start_colab_system.py`.
6. Wait for `Streamlit health: OK`.
7. Open the generated cache-busted dashboard link.
8. Use a normal window for Sofiya and an incognito window for Nikita.
9. Stop the processes using the final cell after the presentation.

The first PySpark installation may take several minutes. Browser GPS inside the
Colab proxy is best-effort; use entered coordinates when browser location is
blocked.
