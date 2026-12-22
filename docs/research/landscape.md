# Terrain, sky brightness and travel research

Current release requirements follow [ADR 0002](../decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

Research checked 2026-12-20/21. The proposed outcome is the probability of observing a specified target from an accessible site after departure from a given origin. This report covers the geographic and travel inputs. All model designs below are recommendations. Catalog availability does not establish that every candidate location has complete data.

## Highest priority sources

| Source | Data and access | Use and limitations |
|---|---|---|
| NRCan HRDEM and LiDAR | [Catalog](https://open.canada.ca/data/en/dataset/957782bf-847c-4644-a757-e383c0057995), [STAC API](https://datacube.services.geo.ca/stac/api/), [coverage viewer](https://datacube.services.geo.ca/en/viewer/elevation/index.html) | Prefer paired digital terrain and surface models to identify mountains, buildings and vegetation. Download rasters locally and retain acquisition date and vertical datum. LiDAR coverage varies geographically. |
| NRCan MRDEM 30 m | Collection `mrdem-30` in the [NRCan STAC API](https://datacube.services.geo.ca/stac/api/), [national strategy](https://geo.ca/initiatives/national-elevation-data-strategy/) | National fallback for distant terrain horizons. Mark sites with only coarse terrain as having uncertain nearby obstruction. |
| Overture buildings | [Building schema](https://docs.overturemaps.org/schema/reference/buildings/building/) | Footprints, optional height and source provenance supplement missing surface models. Missing height must remain unknown. Footprints alone cannot establish sky clearance. |
| NASA Black Marble | [Version 2 user guide](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf) and LAADS/Earthdata | Daily VNP46A2 and VJ146A2 moonlight-adjusted radiance, quality masks, snow flags and age of last good retrieval. Use monthly/yearly products for stable baselines and daily data for changes. |
| EOG VIIRS nighttime lights | [Downloads and specifications](https://eogdata.mines.edu/products/vnl/) | Annual and monthly lighting histories, 15 arc-second GeoTIFF. Retain coverage counts, filtering version and masks. Many products carry CC BY 4.0, but check the exact product license. |
| NL511 | [Developer API](https://511nl.ca/developers/doc) | Current road conditions, events, advisories, cameras and ferries. Requires an account and developer key, with ten calls per sixty seconds. Cache shared responses. |
| Provincial ferries | [Marine Services](https://www.gov.nl.ca/ti/ferryservices/) | Official schedules/status via NL511. Weather can change sailing schedules. Include queues, sailing cutoffs and cancellation scenarios. |
| Parks Canada | [Terra Nova dark sky preserve](https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky) | Curated observing candidates and site context. Verify operating hours, winter access, parking and closures separately for the travel date. |
| Local observing measurements | Calibrated all-sky cameras, directional sky photometry, SQM measurements and trip outcome logs | The most direct evidence for target visibility, obstruction changes and artificial glare. Record exposure, lens, calibration, pointing, temperature and observation time. |

## Terrain coverage verified

The live NRCan STAC `/collections` endpoint returned `hrdem-lidar`, `hrdem-mosaic-1m`, `hrdem-mosaic-2m`, `hrdem-arcticdem`, `cdem` and `mrdem-30`.

A live query for the St. John's vicinity, bbox `-52.8,47.4,-52.6,47.7`, returned `NRCAN-FHIMP_PICAI_NL_Newfoundland_UTM22_2024-1m` and `NRCAN-St_Johns_2020_2-1m`. Both advertise `dsm`, `dtm`, `extent`, `coverage`, and virtual raster assets. A western Avalon query, bbox `-54.2,47.3,-53.7,47.7`, also returned 2024 UTM21 and UTM22 projects. These are footprint intersections. Actual coverage polygons and valid raster pixels still need inspection before claiming coverage at a telescope location.

Reproduce discovery with `GET https://datacube.services.geo.ca/stac/api/search?collections=hrdem-lidar&bbox=-52.8,47.4,-52.6,47.7&limit=3`. Use returned asset URLs rather than constructing tile filenames. The province's [flood mapping guidance](https://www.gov.nl.ca/eccc/files/NL-Technical-Guidance-for-Flood-Hazard-Mapping-Master-Document-2025v2.pdf) also identifies HRDEM terrain and surface products as usable local elevation sources. Acquisition year is crucial because vegetation and structures can change after the survey.

## Computing the horizon

For each accessible parking or telescope position, generate a 360-degree elevation mask from the surface model and a second mask from bare terrain. Begin with fine azimuth spacing, then refine around target tracks and narrow gaps. Observer height, tripod height and positional error belong in the calculation. Use a metric coordinate system and consistent vertical reference, with Earth curvature over long distances. Refraction near the horizon is uncertain and should be sampled rather than treated as a fixed universal correction.

Use high resolution close to the site and progressively coarser terrain far away. Model the sea horizon geometrically from observer elevation. A DEM's water voids must not become mountains or imply an unconstrained horizon. Compare each target's topocentric azimuth and altitude with this mask through the observing interval. For the extended solar or lunar disk, evaluate limb clearance as well as its center. For auroras, test an angular region of sky and uncertain emission height rather than a single star coordinate.

DSM minus DTM provides an obstruction-height estimate, but a surface model can misrepresent transparent canopies and survey artifacts. Use leaf-on/leaf-off scenarios and field panoramas. A GNSS reading uncertain by several metres can change whether a nearby tree blocks a low target. Store several possible setup positions within each site, with parking-to-observer walking time and equipment carrying constraints.

Cloud geometry is a separate time-varying obstruction. Trace a target ray through cloud layers and uncertainty in layer height and location. A terrain view mask cannot replace this. Global forecast cloud fractions do not specify exact cloud boundaries or optical thickness. The regional model should retain that uncertainty, particularly for low-altitude targets and minute-long eclipse opportunities.

## Artificial and natural sky brightness

VIIRS provides upward radiance observed from orbit. Converting it to what an observer sees requires an atmospheric propagation and calibration model. The [2016 world atlas discussion](https://darksky.org/news/80-of-world-population-lives-under-skyglow-new-study-finds/) describes its role as a baseline. Its age makes it unsuitable as the sole live estimate.

Black Marble daily products are approximately 500 m/15 arc-second and adjust for moonlight and atmospheric effects. The product guide documents quality flags and gap filling. Check the last valid observation age so an old value is not presented as a new measurement. The lunar adjustment means natural Moon brightness must be calculated separately for the observing scene. These products support lighting source estimates, rather than a direct directional star visibility measurement. [NASA product guide](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf)

Proposed inputs include nearby and distant source radiance by bearing, aerosol and humidity forecasts, cloud height/coverage, snow cover and albedo, Moon phase and altitude, separation between Moon and target, twilight, and terrain shielding. Include local streetlights, headlights, fishing vessels, industrial lighting and scheduled lighting changes where observed. Clouds may obstruct celestial light while increasing artificial illumination. A coastal location can have dark overhead sky but a bright town in the target direction. A single Bortle class is too coarse for this conditional model.

Predict calibrated sky brightness by sky direction and wavelength band. Convert that into target contrast or camera signal-to-noise using instrument throughput, exposure, tracking, aperture, target surface brightness and observer dark adaptation. Keep an empirical fallback based on local sky camera and photometer observations until the physical model is validated. More precise source maps cannot overcome an unmeasured local floodlight or changing LED spectra.

## Travel and access

Use a routable [OpenStreetMap](https://www.openstreetmap.org/copyright) road graph with [OSRM](https://project-osrm.org/docs/v5.24.0/api/) as the base, with a routing engine and explicit access restrictions. Road presence does not establish vehicle access, ownership or nighttime permission. Routing libraries need speed/traffic data to produce reliable arrival estimates. A departure-time option alone does not supply observed future traffic. Consider a traffic-aware commercial routing service only after evaluating coverage, historical availability, cost and terms for Newfoundland.

Layer NL511 event geometry and road conditions onto each candidate route, and archive snapshots if the API terms permit. The documentation establishes current endpoints but does not promise a historical archive. This gap matters for retrospective testing. The same weather that clears a sky can delay travel or close a road, so travel and visibility cannot automatically be assumed independent.

Represent arrival as a distribution that includes drive, stops, parking, walking, equipment setup and cooldown. A site is useful only if the observer can remain there through the event and return. Add gate times, closures, road maintenance, ferry timing, reservation requirements, parking capacity and seasonal accessibility as structured constraints. Road cameras can corroborate surface conditions, with their timestamps and coverage retained.

Terra Nova officially lists Sandy Pond, Ochre Hill, Blue Hill and the Visitor Centre among viewing locations. This provides a sound initial candidate inventory, but the designation does not establish that every access road or facility is available every winter night. [Official site guidance](https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky)

## Probability and validation requirements

For departure X/time Y and destination Z, simulate joint weather, access and arrival scenarios. Evaluate the target during the attainable window using direction-dependent horizon clearance, cloud transmission, sky brightness and equipment sensitivity. Report probability of a defined successful outcome, its uncertainty, the usable duration, travel estimate and the main limiting factors. Define success separately for naked-eye aurora, detectable photographic aurora, planetary detail, deep-sky signal and eclipse contact visibility.

Retain issue-time provenance for every forecast. Backtests must use only road and atmospheric information available at departure. Collect failed trips as carefully as successful trips, including access failures and cases where someone chose not to go. Otherwise the model will learn an optimistic selected sample. Calibrate geographic and seasonal performance and evaluate new sites separately from familiar ones.

Priority implementation order is NRCan horizon masks and site surveys, stable VIIRS lighting baselines plus local measurements, NL511 access constraints, and then directional sky brightness and route uncertainty models. Required additional access is an NL511 developer key and possibly Earthdata registration. Terrain and catalog discovery above used public unauthenticated endpoints. No paid requests, accounts, cloud changes or forecast calculations were made for this research.

## OpenFreeMap display basemap intake (2026-12-21, #251)

The map proof of concept uses the hosted Dark style at `https://tiles.openfreemap.org/styles/dark`, backed by OpenMapTiles-schema OpenStreetMap vector geography. This is display geography only: roads do not establish access and no routing or weather evidence is derived from it. Global advertised coverage includes Newfoundland; exact source edition, local completeness, publication latency and tile refresh time are unavailable. Weekly planet downloads do not establish the hosted tile refresh cadence.

Primary references checked 2026-12-21: [quick start](https://openfreemap.org/quick_start/), [provider attribution and licence](https://openfreemap.org/), [terms updated December 19, 2026](https://openfreemap.org/tos/) and [privacy updated December 17, 2026](https://openfreemap.org/privacy/). Commercial display is permitted without registration or fees; the service has no SLA. Preserve linked OpenMapTiles and OpenStreetMap attribution (OpenFreeMap credit also displayed). Underlying OSM database licensing is distinct from the project's MIT licence. No downloaded tiles or provider fixtures are committed.

Expected external request host is `tiles.openfreemap.org` for style, vector source metadata, glyphs, sprites and tiles, delivered through Cloudflare. Unexpected hosts stop the smoke session. The host receives viewport-derived URLs and normal browser headers/IP, not device geolocation. Provider routine logs expire after seven days, incident logs up to thirty days. The app records neither selections nor location and adds no analytics. Browser transient caching only; no application tile cache or offline collection. Initial island fit plus Avalon detail budget estimate: 100–300 requests and 5–30 MB, one manually driven session of at most 90 seconds, no refresh loop or automatic retries. Denial, throttling or cost prompt stops the session. Routine tests use a source-free synthetic style and block external requests. See the [shell report](../../poc/map/web/README.md) for actual validation and limitations.
