# Start Here

## Accounts

- Sofiya: `SOFIYA01` / `RideGuard@123`
- Nikita: `NIKITA01` / `RideGuard@456`

Use a normal browser window for one account and an incognito window for the other.

## macOS

```bash
bash scripts/setup_macos.sh
source venv/bin/activate
export JAVA_HOME=$(/usr/libexec/java_home -v 17)
python run_system.py --reset-active-state
```

Open `http://localhost:8501`.

## Google Colab

Open `COLAB_START_HERE.ipynb`, run all cells, and upload this ZIP when requested.

## Presentation flow

Start a ride with browser GPS or exact entered coordinates. Readings 1–15 are normal, reading 16 is the impact pattern, and the trained model controls the 15-second safety popup. I AM SAFE resumes the same Ride ID; no response alerts the linked account and begins the authentic OpenStreetMap hospital workflow.
