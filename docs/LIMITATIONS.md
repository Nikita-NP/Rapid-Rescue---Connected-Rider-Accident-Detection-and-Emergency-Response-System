# Limitations

- The live IMU and GPS feed is synthetically generated after the browser starting coordinate.
- The trained model is based on the user-provided 8,000-row dataset; its external provenance was not independently verified in the build environment.
- Hospital selection depends on live OpenStreetMap or a recent cached OSM result. The system deliberately refuses to invent a facility when both are unavailable.
- Transport statuses and movement are an academic simulation; no real ambulance or hospital system is connected.
- In-application alerts appear immediately while the linked account page is open and remain unread for the next login otherwise.
- Browser geolocation may be restricted behind a hosted notebook proxy, so exact manual coordinates are supported.
