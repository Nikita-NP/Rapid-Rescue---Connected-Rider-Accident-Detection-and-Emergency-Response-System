<div align="center">

# 🚑 Rapid Rescue

### Connected Rider Accident Detection and Emergency Response System

[![Version](https://img.shields.io/badge/version-5.0.0-0A66C2?style=for-the-badge)](#)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](#)
[![PySpark](https://img.shields.io/badge/PySpark-3.5.8-E25A1C?style=for-the-badge&logo=apachespark&logoColor=white)](#)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.49.1-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](#)
[![Tests](https://img.shields.io/badge/tests-17%20passed-2EA44F?style=for-the-badge)](#testing-and-verification)

**Rapid Rescue** is an end-to-end data engineering and machine learning project that monitors a rider journey, detects impact-like sensor patterns, requests a time-bound safety confirmation, alerts a connected rider, discovers an authentic nearby hospital, and visualizes emergency transport progress on a live map.

</div>

---

## Table of Contents

- [Project Overview](#project-overview)
- [Problem Statement](#problem-statement)
- [Core Capabilities](#core-capabilities)
- [End-to-End Workflow](#end-to-end-workflow)
- [System Architecture](#system-architecture)
- [Emergency State Machine](#emergency-state-machine)
- [Technology Stack](#technology-stack)
- [Streaming and ML Pipeline](#streaming-and-ml-pipeline)
- [Model Development and Evaluation](#model-development-and-evaluation)
- [Route-Aware Hospital Selection](#route-aware-hospital-selection)
- [Application Modules](#application-modules)
- [Data Storage and Reliability](#data-storage-and-reliability)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Presentation Accounts](#presentation-accounts)
- [Testing and Verification](#testing-and-verification)
- [Configuration](#configuration)
- [Documentation](#documentation)
- [Known Limitations](#known-limitations)
- [Potential Extensions](#potential-extensions)

---

## Project Overview

Rapid Rescue demonstrates a complete real-time accident-response pipeline for two bidirectionally connected riders. Each rider uses the same Streamlit interface through a separate authenticated account. A ride begins with browser GPS coordinates or manually entered coordinates and produces one sensor and location record every second.

The system performs the following operations:

1. Generates realistic accelerometer, gyroscope, speed, and GPS readings.
2. Moves the rider at approximately **40 km/h** along a road-shaped route.
3. Writes each reading atomically as JSON for streaming ingestion.
4. Processes the stream using **PySpark Structured Streaming**.
5. Engineers motion features and applies a saved **Scikit-Learn champion model**.
6. Pauses the ride when an impact-like pattern is detected.
7. Opens a backend-controlled **15-second safety confirmation**.
8. Resumes the same ride when the rider selects **I AM SAFE**.
9. Escalates the incident when the rider selects **SEND HELP** or does not respond.
10. Sends an in-application emergency notification to the linked rider.
11. Discovers genuine named hospitals using **OpenStreetMap**.
12. Ranks hospitals using **OSRM driving distance and estimated duration**.
13. Simulates emergency coordination and transport to the selected hospital.
14. Stores transactional state in SQLite and analytical history in Parquet.

---

## Problem Statement

During a serious road accident, the injured rider may be unable to call for help, communicate an accurate location, or identify an appropriate nearby hospital. Manual emergency communication can introduce delays and may leave family members without reliable status updates.

Rapid Rescue addresses this scenario through automated impact-pattern detection, a false-alarm cancellation window, reciprocal connected-rider notifications, location-aware hospital discovery, road-route-based hospital ranking, and continuous emergency status tracking.

> **Scope:** This repository is a presentation-ready academic implementation. Sensor readings, emergency coordination, and transport movement are simulated. It does not dispatch a real ambulance or replace certified emergency services.

---

## Core Capabilities

| Capability | Implementation |
|---|---|
| Linked rider accounts | Sofiya and Nikita are connected bidirectionally |
| Authentication | Salted PBKDF2-HMAC-SHA256 password verification |
| Rider location | Browser GPS with exact manual-coordinate fallback |
| Sensor generation | Accelerometer, gyroscope, speed, GPS, and scenario metadata |
| Streaming frequency | One atomic JSON event per second |
| Realistic motion | Approximately 11 metres per second at 40 km/h |
| Impact scenario | First 15 readings normal; reading 16 contains an impact-like pattern |
| Stream processing | PySpark Structured Streaming with an explicit schema |
| Feature engineering | Acceleration magnitude, gyroscope magnitude, and G-force |
| ML inference | Saved Scikit-Learn Logistic Regression champion model |
| Safety confirmation | 15-second backend-controlled confirmation window |
| False-alarm handling | **I AM SAFE** resumes the same Ride ID and sequence |
| Emergency escalation | Timeout or **SEND HELP** confirms the emergency |
| Notifications | Reciprocal in-application alerts and status updates |
| Hospital discovery | Live OpenStreetMap Overpass data with authentic cached fallback |
| Hospital ranking | OSRM road distance and estimated driving duration |
| Live visualization | Rider, impact, hospital, and transport tracking on one map |
| Transactional storage | SQLite in WAL mode |
| Analytical storage | Append-only Parquet history |
| Resilience | Worker restart attempts, idempotent records, bounded external calls, and quarantined invalid rows |

---

## End-to-End Workflow

### Normal ride flow

1. The rider logs in and provides a valid starting location.
2. Selecting **START RIDE** creates a new Ride ID.
3. The generator produces one realistic sensor/GPS event every second.
4. PySpark reads the atomic JSON stream and validates each record.
5. Engineered features are passed to the saved ML model.
6. Normal readings continue to update the live dashboard and map.

### Safety confirmation flow

1. Reading 16 contains the scheduled impact-like sensor pattern.
2. The ML model flags the reading above the configured threshold.
3. Ride generation pauses and the application displays a 15-second safety dialog.
4. Selecting **I AM SAFE** cancels escalation.
5. The same Ride ID and reading sequence resume.
6. The connected rider receives no emergency alert.

### Emergency escalation flow

1. The rider selects **SEND HELP**, or the 15-second timer expires.
2. The emergency is confirmed and the connected rider is notified.
3. Rapid Rescue searches for authentic named hospitals near the exact impact coordinates.
4. OSRM calculates driving distance and duration to candidate hospitals.
5. The shortest verified road route determines the selected hospital.
6. Emergency coordination progresses through ambulance and patient-transfer stages.
7. One transport coordinate is generated every second.
8. The same map shows movement toward the hospital.
9. The incident is resolved after hospital arrival.
10. Ride and emergency history remain available in the **Ride History** section.

---

## System Architecture

```mermaid
flowchart LR
    A[Streamlit Rider Interface] -->|Login / GPS / Commands| B[(SQLite Control Plane)]
    B --> C[Stateful Sensor Generator]
    C -->|Atomic JSON every second| D[Streaming Input Directory]
    D --> E[PySpark Structured Streaming]
    E --> F[Schema Validation]
    F --> G[Feature Engineering]
    G --> H[Saved Scikit-Learn Model]
    H -->|Prediction + Probability| B
    B --> I[Emergency Workflow Worker]
    I --> J[Connected Rider Notifications]
    I --> K[OpenStreetMap Hospital Discovery]
    K --> L[OSRM Route Ranking]
    L --> B
    I --> M[Transport Route Generator]
    M --> B
    B --> A
    B --> N[Parquet Analytical History]
```

### Supervised runtime processes

`run_system.py` launches and supervises four isolated components:

- **Streamlit UI** — authentication, ride controls, alerts, maps, family details, and history.
- **Generator worker** — stateful sensor and GPS event generation.
- **Spark worker** — streaming validation, feature engineering, and model inference.
- **Workflow worker** — safety timeout, emergency escalation, hospital selection, transport stages, and resolution.

SQLite acts as the shared transactional control plane across these processes.

---

## Emergency State Machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> RIDING: START RIDE
    RIDING --> WAITING_FOR_CONFIRMATION: Impact detected

    WAITING_FOR_CONFIRMATION --> ALERT_CANCELLED: I AM SAFE
    ALERT_CANCELLED --> RIDING: Resume same ride

    WAITING_FOR_CONFIRMATION --> EMERGENCY_CONFIRMED: SEND HELP / Timeout
    EMERGENCY_CONFIRMED --> HOSPITAL_SEARCHING
    HOSPITAL_SEARCHING --> HOSPITAL_SELECTED: Authentic hospital confirmed
    HOSPITAL_SELECTED --> TRANSPORTING_TO_HOSPITAL
    TRANSPORTING_TO_HOSPITAL --> EMERGENCY_RESOLVED: Hospital reached
    EMERGENCY_RESOLVED --> [*]
```

Every transition is stored with a timestamp and trigger. The confirmation deadline is owned by the backend workflow, so refreshing the browser does not restart the countdown.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| Programming language | Python 3.11 |
| Frontend and dashboard | Streamlit 1.49.1, PyDeck |
| Real-time processing | PySpark Structured Streaming 3.5.8 |
| Machine learning | Scikit-Learn 1.8.0, Joblib |
| Data processing | Pandas, NumPy |
| Transactional database | SQLite with WAL mode |
| Analytical storage | Apache Parquet, PyArrow |
| Streaming source | Atomic JSON files |
| Mapping and geospatial data | OpenStreetMap, Overpass API |
| Road routing | OSRM Table and Route APIs |
| Configuration | YAML, environment variables |
| Testing | Pytest |
| Runtime monitoring | Process supervision, PID files, component logs |
| Supported project workflows | macOS local execution and Google Colab |

---

## Streaming and ML Pipeline

```text
Sensor/GPS Generator
        ↓
Atomic JSON file write
        ↓
PySpark explicit schema
        ↓
Data validation
   ├── Valid rows → feature engineering
   └── Invalid rows → quarantine directory
        ↓
Acceleration Magnitude
Gyroscope Magnitude
G-Force
        ↓
Saved model inference
        ↓
Prediction + accident probability
        ↓
SQLite workflow state
        ↓
Safety confirmation or continued ride
```

### Model input features

The saved model expects the following ten numeric features:

- `Acc_X`
- `Acc_Y`
- `Acc_Z`
- `Gyro_X`
- `Gyro_Y`
- `Gyro_Z`
- `Speed`
- `Acceleration_Magnitude`
- `Gyroscope_Magnitude`
- `G_Force`

Ride identifiers, rider identifiers, timestamps, coordinates, and scenario metadata are excluded from model training and inference.

---

## Model Development and Evaluation

### Dataset summary

| Property | Value |
|---|---:|
| Dataset | `data/raw/road_accident_imu_dataset_8000.csv` |
| Total rows | 8,000 |
| Non-crash rows | 7,000 |
| Crash rows | 1,000 |
| Training rows | 6,400 |
| Untouched test rows | 1,600 |
| Training strategy | Stratified 80/20 split |
| Candidate evaluation | Four-fold stratified cross-validation on training data |

### Candidate models

- Logistic Regression
- Random Forest
- Gradient Boosting
- Extra Trees

The champion is selected by prioritizing:

1. Recall
2. Lowest false negatives
3. F1-score
4. PR-AUC
5. Precision

### Champion model

| Metric | Untouched test result |
|---|---:|
| Model | Logistic Regression |
| Decision threshold | 0.08 |
| Recall | 1.0000 |
| Precision | 1.0000 |
| F1-score | 1.0000 |
| PR-AUC | 1.0000 |
| ROC-AUC | 1.0000 |
| False negatives | 0 |

> **Interpretation note:** The supplied dataset is highly separable and produced perfect evaluation scores across several candidates. These values describe this dataset and split only and must not be interpreted as guaranteed real-world accident-detection performance. The dataset was supplied with the project, and its external provenance was not independently verified in the build environment.

The saved model, feature contract, threshold, preprocessing metadata, and evaluation metrics are versioned inside the `models/` directory.

---

## Route-Aware Hospital Selection

Rapid Rescue separates hospital discovery from route ranking to avoid presenting the straight-line nearest hospital as automatically nearest by road.

### Selection process

1. **OpenStreetMap Overpass** retrieves named objects tagged as hospitals.
2. Candidate records must contain a valid OSM object ID, name, coordinates, and source URL.
3. Haversine distance is calculated as an inexpensive lower bound.
4. **OSRM Table** calculates drivable distance and estimated duration.
5. Candidates are processed in batches with bounded timeouts and retry handling.
6. The hospital with the shortest verified road distance is selected.
7. The UI displays road distance, drive time, ranking method, and source link.

### Honest fallback policy

- Live OpenStreetMap is the primary source.
- A recent authentic OSM cache may be reused for nearby coordinates.
- Cached candidates are re-ranked for the current accident origin.
- When OSRM is unavailable, the UI explicitly labels the result as a Haversine fallback.
- When neither live nor cached OSM data can confirm a hospital, the system reports the lookup as unavailable and retries.
- No hospital name, phone number, or location is fabricated.

---

## Application Modules

### 1. Live Ride

- Browser GPS and manual coordinate entry
- Start and emergency controls
- Current rider and ride status
- Live rider movement at approximately 40 km/h
- Real-time sensor and prediction information
- One-map visualization for the full lifecycle

### 2. Emergency Alerts

- Connected-rider emergency notifications
- Accident location link
- Hospital name and location
- Road distance and estimated drive time
- Emergency progress and resolution updates
- Read/unread notification state

### 3. Family Details

- Connected rider name
- Rider identifier
- Configured contact number
- Reciprocal rider relationship

### 4. Ride History

- Completed rides
- Emergency outcomes
- Hospital and route information
- Immediate SQLite-backed history
- Durable Parquet analytical records

---

## Data Storage and Reliability

### SQLite transactional control plane

The runtime database stores:

- Users and linked accounts
- Active rides
- Generator commands and status
- Streaming predictions
- Active safety alerts
- Workflow transitions
- Hospital assignments
- Connected-rider notifications
- Emergency coordination events
- Active transport tracking
- Transport coordinates
- Component errors

SQLite runs in **WAL mode** with foreign keys and a busy timeout for short-lived concurrent connections.

### Parquet analytical history

Completed ride, prediction, alert, hospital, notification, and transport information is written as append-only Parquet history. Completed rides remain immediately visible through SQLite while durable Parquet writing finishes.

### Reliability mechanisms

- Atomic JSON writes prevent partial streaming files.
- Explicit Spark schemas prevent uncontrolled type inference.
- Invalid rows are moved to a quarantine directory.
- Prediction keys and database constraints prevent duplicate processing.
- Notification uniqueness constraints prevent duplicate alerts.
- The supervisor can restart failed background workers up to two times.
- External API calls use bounded timeouts, retries, and transparent fallbacks.
- Active session information is separated from historical ride records.
- Raw Streamlit tracebacks are hidden from end users.

---

## Project Structure

```text
Rapid_Rescue_Final/
├── app/
│   └── streamlit_app.py              # Rider-facing Streamlit dashboard
├── config/
│   └── application.yaml              # Runtime and workflow configuration
├── data/
│   ├── raw/                           # IMU accident dataset
│   └── reference/                     # Data documentation
├── docs/                              # Architecture, setup, viva, and presentation guides
├── models/
│   ├── champion_model.joblib          # Saved champion model
│   ├── evaluation_metrics.json        # Validation and test metrics
│   ├── feature_contract.json          # Required inference features and threshold
│   ├── model_metadata.json            # Model and training metadata
│   └── preprocessing_metadata.json    # Feature-engineering contract
├── reports/                           # Model, testing, environment, and verification reports
├── scripts/                           # Setup, verification, start, stop, and utility scripts
├── src/
│   ├── auth/                          # Authentication and linked-rider services
│   ├── emergency/                     # Alert handling and emergency state machine
│   ├── generator/                     # Sensor, rider, and transport generation
│   ├── hospitals/                     # OSM discovery and route-aware ranking
│   ├── integration/                   # Environment validation
│   ├── ml/                            # Reproducible model training
│   ├── notifications/                 # Reciprocal in-app notifications
│   ├── runtime/                       # SQLite database and process management
│   ├── storage/                       # Parquet history services
│   ├── streaming/                     # Spark schemas, features, and inference
│   └── tracking/                      # Rider and emergency route construction
├── storage/parquet/                   # Generated analytical history
├── streaming_data/
│   ├── input_json/                    # Atomic streaming events
│   ├── quarantine/                    # Invalid streaming records
│   └── transport_tracking/            # Transport tracking events
├── tests/                              # Automated functional tests
├── COLAB_START_HERE.ipynb              # End-to-end Google Colab launcher
├── FINAL_BUILD_INFO.json               # Final build metadata
├── requirements_colab.txt              # Pinned Colab dependencies
├── requirements_macos.txt              # Pinned macOS dependencies
└── run_system.py                       # Main multi-process supervisor
```

---

## Getting Started

### Prerequisites

For local macOS execution:

- Python **3.11**
- Java **17**
- At least **8 GB** of free disk space
- Internet access for live OSM/OSRM hospital and route requests

The project includes pinned dependencies for Streamlit, PySpark, Scikit-Learn, PyArrow, PyDeck, Pandas, NumPy, Requests, PyYAML, Psutil, and Pytest.

### Option 1: Run on macOS

#### 1. Open the project directory

```bash
cd Rapid_Rescue_Final
```

#### 2. Install Python 3.11 and Java 17

```bash
brew install python@3.11 openjdk@17
```

#### 3. Run the setup script

```bash
bash scripts/setup_macos.sh
```

#### 4. Activate the virtual environment

```bash
source venv/bin/activate
```

#### 5. Configure Java 17

```bash
export JAVA_HOME=$(/usr/libexec/java_home -v 17)
```

#### 6. Start the complete system

```bash
python run_system.py --reset-active-state
```

Open:

```text
http://localhost:8501
```

Press `Ctrl+C` in the terminal to stop all supervised processes cleanly.

### Option 2: Run in Google Colab

1. Upload `COLAB_START_HERE.ipynb` to Google Colab.
2. Run all notebook cells in order.
3. Upload the final project ZIP when the notebook requests it.
4. Allow the notebook to install Java 17 and the pinned Python packages.
5. Wait for the message:

```text
Streamlit health: OK
```

6. Open the generated dashboard URL.
7. Use a normal browser window for one account and an incognito window for the other.

> Browser GPS may be restricted behind the Colab proxy. Use the exact manual latitude and longitude fields when location permission is unavailable.

### Useful runtime commands

```bash
# Start with a clean active ride and alert state while preserving history
python run_system.py --reset-active-state

# Reset active state and remove historical workflow records
python run_system.py --reset-active-state --clear-history

# View process status
python run_system.py --status

# Stop all Rapid Rescue processes
python run_system.py --stop

# Use another Streamlit port
python run_system.py --reset-active-state --streamlit-port 8502

# Rebuild the saved ML artifacts
python scripts/ensure_model.py

# Run the verification suite
python scripts/verify_system.py

# Run automated tests
python -m pytest -q
```

Component logs are written to the `logs/` directory.

---

## Presentation Accounts

| Rider | Rider ID | Password | Connected Rider |
|---|---|---|---|
| Sofiya | `SOFIYA01` | `RideGuard@123` | Nikita |
| Nikita | `NIKITA01` | `RideGuard@456` | Sofiya |

### Recommended demonstration setup

- Open Sofiya in a normal browser window.
- Open Nikita in an incognito browser window.
- Start a ride from Sofiya's account.
- Observe readings 1–15 as normal.
- At reading 16, demonstrate both branches:
  - **I AM SAFE** — same ride resumes and Nikita receives no alert.
  - **No response / SEND HELP** — emergency escalation begins and Nikita receives the connected-rider alert.

---

## Testing and Verification

The included automated suite validates authentication, reciprocal rider linking, sensor sequencing, realistic movement, model inference, safe-response handling, emergency notification, road-route ranking, transport completion, session behavior, persistence, and UI safeguards.

Run:

```bash
python -m pytest -q
```

Verified result for this build:

```text
17 passed
```

Additional project checks include:

- Python compilation for `src/`, `app/`, `scripts/`, and `tests/`
- Colab notebook JSON validation
- Final ZIP integrity validation
- Clean runtime state before packaging
- Live OpenStreetMap lookup as a network-dependent verification step
- Target-runtime imports for Streamlit, PySpark, PyArrow, and PyDeck

The latest recorded build summary reports **17 passed core checks, 0 failed checks, and network/runtime-dependent checks handled separately**.

---

## Configuration

Runtime values are stored in `config/application.yaml`.

Important defaults include:

| Setting | Default |
|---|---:|
| Sensor interval | 1 second |
| Normal speed | 40 km/h |
| Scheduled impact reading | 16 |
| Safety confirmation window | 15 seconds |
| Alert cooldown | 60 seconds |
| Hospital lookup budget | 45 seconds |
| Hospital cache age | 30 days |
| OSRM request timeout | 6 seconds |
| Spark master | `local[2]` |
| Spark shuffle partitions | 2 |
| Streamlit port | 8501 |
| Display timezone | Asia/Kolkata |

External service endpoints and optional overrides can be configured through the YAML file and `.env.example`.

---

## Documentation

The repository includes dedicated documentation for:

| File | Purpose |
|---|---|
| `START_HERE.md` | Fast launch and presentation instructions |
| `docs/PROJECT_OVERVIEW.md` | Functional project overview |
| `docs/ARCHITECTURE.md` | Runtime architecture |
| `docs/DATA_FLOW.md` | Streaming and emergency data flow |
| `docs/STATE_MACHINE.md` | Emergency lifecycle transitions |
| `docs/ROUTE_AWARE_HOSPITAL_SELECTION.md` | OSM discovery and OSRM ranking logic |
| `docs/MACOS_SETUP.md` | macOS setup instructions |
| `docs/COLAB_SETUP.md` | Colab setup instructions |
| `docs/PRESENTATION_GUIDE.md` | Demonstration sequence |
| `docs/INTERVIEW_EXPLANATION.md` | Technical interview explanation |
| `docs/VIVA_QA.md` | Viva questions and answers |
| `docs/LIMITATIONS.md` | Current project constraints |
| `reports/model_report.md` | Model development and evaluation summary |
| `reports/testing_report.md` | Automated testing report |

---

## Known Limitations

- IMU and GPS events are synthetically generated after the starting coordinate is captured.
- Reading 16 contains a deterministic impact-like pattern for repeatable presentation testing.
- Model metrics are based on the included 8,000-row dataset and are not evidence of guaranteed field performance.
- The external provenance of the supplied dataset was not independently verified in the build environment.
- Hospital discovery depends on live OpenStreetMap availability or a recent authentic local cache.
- The public OSRM service has no guaranteed service-level agreement.
- Emergency notifications are delivered inside the connected-rider application only.
- Ambulance stages and transport movement are simulated.
- No real emergency service, hospital system, wearable device, SMS provider, or dispatch platform is connected.
- Browser geolocation can be restricted when the application is hosted through a notebook proxy.
- The current packaged setup workflows target macOS and Google Colab.

---

## Potential Extensions

- Integrate a physical smartphone or wearable IMU stream.
- Replace file-based streaming with Apache Kafka for distributed deployment.
- Validate the model on independently sourced real-world accident datasets.
- Add model drift, latency, and data-quality monitoring.
- Use managed routing services with production availability guarantees.
- Add role-based dashboards for hospitals, ambulance operators, and emergency coordinators.
- Integrate consent-based SMS, push notifications, and verified emergency contacts.
- Deploy Spark, database, and application components as independently scalable services.
- Add secure secret management, HTTPS, audit controls, and production authentication.

---

<div align="center">

**Rapid Rescue — Detect. Confirm. Connect. Respond.**

Built as an end-to-end Big Data Analytics, machine learning, streaming, and geospatial emergency-response project.

</div>
