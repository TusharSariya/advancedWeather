# OVATION map inspection

For #520 and #455. Open Explorer panel, then Evidence · Aurora evidence.
The historical sample displays two native grid points, with intensity zero at
307°/48° and 306°/47°. NOAA / NWS SWPC attribution, original receipt,
observation and forecast times, setup and unknown driver status accompany the
readout. Camera, visual and telescope selections remain separate.

Map markers use the API's native coordinates. The local API exposes only the
two anchors. Regional raster rendering remains incomplete. The native grid
points are separated from the illustrative town locations and never expanded
to imply spatial coverage. Selecting a marker focuses the data table.

Changing readiness immediately clears values and markers. Reading after
2026-12-22 16:25 UTC leaves guidance unavailable. Invalid or missing responses
clear the previous evidence. A zero remains a measured model intensity.
Provider cloud persistence across panels is handled by #551 and requires
combined verification. No observing probability is estimated.

Run the existing loopback server on port 49520, then
`node poc/map/e2e/m4/ui/source-23/check.mjs`. BASE_URL can select another
loopback server. Production TypeScript/Vite build and Chrome checks pass at
320 and 1280 pixels, including keyboard marker activation, readiness beyond
validity, response failure, no overflow and zero external attempts.
The missing response is an explicit test fixture. Successful values come from
the existing retained SQLite evidence. No provider access or cache writes occur.

The explicit Fit OVATION points control frames the native points with space for
the desktop panel and phone controls. Panel navigation leaves the camera alone.
Marker buttons sit above the cloud canvas. Browser checks activate the fit
control by keyboard, verify both horizontal screen bounds and reject a delayed
successful response after readiness changes.
