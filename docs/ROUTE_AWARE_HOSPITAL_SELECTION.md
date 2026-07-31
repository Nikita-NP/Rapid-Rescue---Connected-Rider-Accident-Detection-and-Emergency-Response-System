# Route-aware authentic hospital selection

RideGuard now separates **hospital discovery** from **road-route ranking**:

1. OpenStreetMap Overpass returns genuine named objects tagged `amenity=hospital`
   or `healthcare=hospital`, including their OSM ID, coordinates and available tags.
2. Haversine distance gives an inexpensive straight-line lower bound only.
3. OSRM Table calculates drivable road distance and estimated duration from the
   accident location to candidates.
4. The hospital with the minimum verified road distance is selected.
5. If road routing is temporarily unavailable, the UI explicitly labels the
   result as a straight-line fallback; it never claims that fallback is the
   nearest by road.

## Why the uploaded draft needed correction

- `route_ranking.py` was at the project root while `hospital_service.py` imported
  `src.hospitals.route_ranking`, so the project package could not import it.
- The OSRM Table request omitted the `destinations` parameter. That makes the
  source coordinate appear as destination zero and shifts the result list,
  potentially giving the first hospital a false zero-metre distance.
- Only eight Haversine candidates were routed and the code assumed that was
  always sufficient. The new batching algorithm uses the mathematical lower
  bound `road distance >= straight-line distance` to know when the winner is
  proven.
- Cached selections were chosen again by Haversine without re-routing from the
  new accident coordinate. The new cache stores authentic candidates and
  re-ranks them for the current origin.

## UI fields

- Road distance
- Estimated drive time
- Routing method: `OSRM_ROAD_ROUTE` or `HAVERSINE_FALLBACK`
- Hospital source and OpenStreetMap object link

The public OSRM server has no service-level guarantee. The application therefore
uses bounded timeouts, one retry, explicit fallbacks and honest UI labels.
