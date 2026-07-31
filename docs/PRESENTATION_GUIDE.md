# Presentation Guide

1. Start the complete system with `python run_system.py --reset-active-state`.
2. Open Sofiya in the normal browser session using `SOFIYA01 / RideGuard@123`.
3. Open Nikita in an incognito session using `NIKITA01 / RideGuard@456`.
4. Start Sofiya's ride using browser GPS or entered coordinates.
5. Explain one-second JSON generation and roughly 11 metres of movement at 40 km/h.
6. At reading 16, show the PySpark/ML safety popup.
7. First show I AM SAFE: same Ride ID and sequence resume, and Nikita receives nothing.
8. Reset active state and repeat. This time allow the 15-second deadline to expire.
9. Show Nikita's emergency popup, authentic OpenStreetMap hospital source, and one-map transport progression.
10. Show the final reached-hospital update and ride history.

The project represents emergency coordination academically; it does not dispatch a real ambulance.
