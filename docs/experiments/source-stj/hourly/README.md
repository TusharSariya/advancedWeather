# Hourly logical records and non-API routes

Checked 2026-12-21 against [NRCan hourly documentation](https://www.spaceweather.gc.ca/data-donnee/geomag/indices/si-hrinfo-en.php). No stable request path and complete byte framing were verified for hourly archives. Review/forecast pages describe derived series but their native payload schema remains unresolved. Observatory plots supply human context. No OpenAPI path is invented for these routes.

The documented record contains a three-letter station, UTC date, hour 1–24, and X/Y/Z triples for range, mean, maximum rate and standard deviation. Units are nT except maximum rate in nT/min. Hour 1 means 00–01 UTC and hour 24 ends on the next date. 9999/99999 are missing sentinels. These near-real-time records are provisional.

[sample.json](sample.json) is a synthetic logical-record serialization, not a claimed provider JSON format. [reader.py](reader.py) validates types, units, triples and time boundaries. Native byte decoding still needs a verified sample and specification. The main report's SDK search did not establish a dedicated NRCan hourly or forecast reader. GeomagPy format support alone cannot establish compatibility.

Issue/release/receipt/revision are absent from this logical record. Preserve them separately when evidenced. Do not substitute a regional forecast or a page refresh date for measurement history. Missing native evidence requires abstention. Local tests include malformed triples, invalid hours and missing sentinels.
