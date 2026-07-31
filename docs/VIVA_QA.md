# Viva Questions and Answers

**What is the project objective?**  
RideGuard detects whether current sensor behaviour resembles an impact or collision event after it occurs, asks the rider to confirm safety, and coordinates an in-application emergency workflow with the linked rider.

**Why PySpark Structured Streaming?**  
It reads one-second JSON sensor events using an explicit schema, performs repeatable feature engineering, applies the saved champion model in micro-batches, and uses checkpointing plus duplicate keys for restart safety.

**Why SQLite?**  
The four local processes need a lightweight transactional control plane. WAL mode, short-lived connections, unique constraints, and UTC state make commands and alerts idempotent.

**Why are Sofiya and Nikita linked?**  
The bidirectional link demonstrates emergency communication without an external telecom provider. If one rider has a confirmed emergency, the other receives the popup and all status updates; the reverse flow uses the same code.

**How is movement made realistic?**  
At approximately 40 km/h, a rider moves about 11.11 metres per second. The generator updates coordinates geodesically once per second with small speed and heading variations rather than random jumps.

**Why is reading 16 special?**  
The first 15 readings establish normal motion. Reading 16 contains an impact-like accelerometer, gyroscope, and speed-drop pattern. It still must pass through PySpark feature engineering and the trained model before an alert is created.

**What happens when I AM SAFE is pressed?**  
The active alert is cancelled transactionally. The same Ride ID, sequence number, coordinates, and generator process resume. No connected-rider emergency notification is created.

**How are hospitals selected?**  
The exact impact coordinates are sent to OpenStreetMap Overpass. Only named hospitals with an OSM object ID, coordinates, and source URL are accepted, then Haversine distance selects the nearest. A recent OSM cache can be reused nearby; the project never fabricates a hospital.

**Why is there one map?**  
The same map changes context from the active ride to impact response and hospital transport. It shows the current rider, impact marker, authentic hospital marker, movement path, and arrival without duplicating maps.

**Are real ambulances dispatched?**  
No. Emergency coordination and transport statuses are an academic simulation. The connected-rider popup is real inside the running application, but no external emergency service is contacted.
