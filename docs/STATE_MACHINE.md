# State Machine

`IDLE → RIDING → WAITING_FOR_CONFIRMATION`

Safe branch: `WAITING_FOR_CONFIRMATION → ALERT_CANCELLED → RIDING`

Emergency branch: `WAITING_FOR_CONFIRMATION → EMERGENCY_CONFIRMED → HOSPITAL_SEARCHING → HOSPITAL_SELECTED → TRANSPORTING_TO_HOSPITAL → EMERGENCY_RESOLVED`

Every transition is stored with a UTC timestamp. The backend worker owns the 15-second deadline, so page refreshes do not reset it.
