# Data Flow

Browser GPS or entered coordinate → START RIDE command → one atomic JSON sensor row per second → explicit Spark schema → feature engineering → saved model inference → SQLite prediction → workflow state machine.

Normal rows continue. The sixteenth row contains the one scheduled impact pattern. A positive model decision pauses generation and opens the 15-second safety dialog. I AM SAFE resumes the same Ride ID and sequence. No response creates an in-application alert for the linked account, queries named OpenStreetMap hospitals at the impact coordinates, starts transport tracking, updates the same map, and resolves at hospital arrival.
