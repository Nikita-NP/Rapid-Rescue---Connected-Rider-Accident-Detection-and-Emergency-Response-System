# Hospital source policy

RideGuard does not ship or select from an unverified static hospital list.
At emergency time it queries OpenStreetMap Overpass using the exact impact
coordinates and accepts only named hospitals with an OSM object ID and source
URL. A recent successful OSM result may be reused from the local cache when the
query point is nearby. If neither live OSM nor a recent OSM cache is available,
the application reports that a verified hospital could not be confirmed and
retries; it never invents a hospital name, location, phone number, or distance.
