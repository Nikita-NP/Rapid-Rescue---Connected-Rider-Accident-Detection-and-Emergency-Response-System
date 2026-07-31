# Environment Report

The final route-aware build targets:

- Google Colab CPU runtime
- Java 17
- PySpark 3.5.8
- pandas 2.2.2
- requests 2.32.4
- Streamlit 1.49.1
- scikit-learn 1.8.0

The included setup scripts pin compatible versions and remove Colab's optional `dataproc-spark-connect` package because RideGuard uses local-mode PySpark rather than Spark Connect.

The artifact build environment did not include PySpark, Streamlit, PyArrow or external network access. Those checks are marked as skipped rather than passed.
