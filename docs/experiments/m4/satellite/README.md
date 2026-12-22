# Retained GOES map samples

The #466 panel reads all nine retained native products through the existing #403 decoder. Its SQLite reader verifies rights, expiry, metadata and payload integrity before decoding. The API has no acquisition operation. Select each scan and CMI, ACM or HT product independently of the forecast clock. Native grid centers appear with values and units. Only DQF 0 values appear on the map. Receipt and scan intervals remain distinct.

The December 21 16 UTC C13 center reproduces 241.40970335900784 K. The three scan groups reproduce from retained records with zero new provider calls or spending. NOAA GOES-R ABI attribution appears in the panel. Raw records remain outside version control.

Run `PYTHONPATH=poc/map/server python3 -B -m unittest m4.satellite.test_satellite` with the retained cache and native netCDF library. The focused check and TypeScript/Vite build pass. Existing native bad-quality, missing-product and projection tests pass. Browser layout and interaction checks remain pending.

The map displays point centers, with no inferred pixel footprints. Small coverage near St. John's does not cover Whitbourne. Night microphysics, optical depth, SatWeave, motion across the large gaps and interactive height sensitivity remain unavailable. #466 stays open. #504 and #539 can reuse `/api/extensions/v1/m4_satellite/evidence`, whose `objects` have the existing native-evidence JSON schema. #505 must retain missing-channel states. #474 and #475 own combined navigation and release verification.
