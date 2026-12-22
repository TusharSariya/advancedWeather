# Should I drive for this sky?

Current release requirements follow [ADR 0002](../decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

**Eastern Newfoundland · Research snapshot · 20 December 2026 Newfoundland time / 21 December UTC**

For each possible departure and observing site, estimate the chance of achieving a **specific observing goal before the deadline**, then compare it with staying home and leaving later. The most valuable new data would be paired observations of the same sky from the coast and inland, including bad nights. They would tell us when a drive actually changes the outcome.

[Clouds, fog, smoke and seeing](atmosphere.md) · [Astronomy and aurora](celestial.md) · [Terrain, sky brightness and travel](landscape.md) · [Source inventory](sources.csv) · [Station audit](station-audit.csv)

## A concrete decision

Suppose you leave St. John's at 20:30 on **Saturday 9 January 2027** for the Whitbourne area to photograph Jupiter. Assume 75 minutes of travel plus 15 minutes to set up, strictly for illustration. You need a clear, steady view for at least ten consecutive minutes and will stop at 00:30. Check a precisely surveyed observing spot before routing anyone. The coordinates below are town-scale examples at assumed 50 m elevation.

| Newfoundland time | Jupiter at St. John's | Jupiter at Whitbourne | What to check |
|---|---|---|---|
| 20:30 | 79.3° azimuth, 9.0° up | 78.7°, 8.4° up | A low eastern obstruction matters if staying home. |
| 22:00 | 95.8°, 24.1° up | 95.1°, 23.6° up | At setup, check just south of east. |
| 23:00 | 108.1°, 34.1° up | 107.3°, 33.6° up | Recompute the ray through the moving cloud layers. |
| 00:30 Sunday | 131.4°, 47.3° up | 130.3°, 46.9° up | Check the southeast horizon and seeing before packing up. |

I queried [JPL Horizons](https://ssd-api.jpl.nasa.gov/doc/horizons.html) for [St. John's](https://ssd.jpl.nasa.gov/api/horizons.api?format=json&COMMAND=%27599%27&OBJ_DATA=%27NO%27&MAKE_EPHEM=%27YES%27&EPHEM_TYPE=%27OBSERVER%27&CENTER=%27coord%40399%27&COORD_TYPE=%27GEODETIC%27&SITE_COORD=%27-52.71%2C47.56%2C0.050%27&START_TIME=%272027-01-10+00%3A00%27&STOP_TIME=%272027-01-10+05%3A00%27&STEP_SIZE=%2730+m%27&QUANTITIES=%274%2C9%2C13%2C25%27&CSV_FORMAT=%27YES%27&APPARENT=%27AIRLESS%27) and [Whitbourne](https://ssd.jpl.nasa.gov/api/horizons.api?format=json&COMMAND=%27599%27&OBJ_DATA=%27NO%27&MAKE_EPHEM=%27YES%27&EPHEM_TYPE=%27OBSERVER%27&CENTER=%27coord%40399%27&COORD_TYPE=%27GEODETIC%27&SITE_COORD=%27-53.55%2C47.42%2C0.050%27&START_TIME=%272027-01-10+00%3A00%27&STOP_TIME=%272027-01-10+05%3A00%27&STEP_SIZE=%2730+m%27&QUANTITIES=%274%2C9%2C13%2C25%27&CSV_FORMAT=%27YES%27&APPARENT=%27AIRLESS%27). These are topocentric angles without atmospheric refraction, measured clockwise from true north. Local time is UTC−03:30 that night. The geometric improvement between 20:30 and 22:00 also occurs at home. **Compare both sites at the same future times** or the model will mistakenly credit the drive for Jupiter rising. The weather window here lies outside the current [15-day WeatherNext horizon](https://developers.google.com/weathernext/guides/models). This is a geometry example only.

## Five decisions the system has to make

1. **Can you get there in time?** Specify origin, decision time, departure, latest return, road access, walk, setup and cooldown. Simulate delays using weather along the route and departure-specific travel estimates. Exclude confirmed closures and forbidden access. Mark unknown access explicitly. Compare the same setup requirements at home. See [travel sources](landscape.md).
2. **Is the event in view?** Calculate local contacts, a target track or a luminous auroral region. Compare altitude with the obstruction angle at that bearing for the actual tripod position. Use separate masks for terrain, buildings and seasonal canopy. Include vertical datum, curvature, near-horizon refraction and positional uncertainty. Check the site with a 360° panorama. See [celestial geometry](celestial.md) and [terrain verification](landscape.md).
3. **Will that direction be clear?** Preserve the same WeatherNext member across locations, levels and hours. Pair it with plausible regional and local corrections. At elevation 10°, a layer 2 km above the observer intersects the ray roughly 11.3 km away, or 2 / tan(10°) in a flat approximation. Use curved-Earth rays for low angles and long paths. Advect cloud edges using successive satellite scans and winds. Perturb growth, overlap, height and timing. A cloud fraction does not locate a hole in the sky. See [atmospheric sources](atmosphere.md).
4. **Will the target be detectable?** Estimate transmission and sky background in that direction. Model light from towns, local lamps, snow, smoke, hazy cloud and the Moon separately. Include atmospheric blur, dew, focus, exposure and tracking when detail matters. For aurora, integrate possible luminous regions over visible sky. During a strong display include overhead and southern sky. Record visual and photographic outcomes separately.
5. **Is this choice better than the alternatives?** For every simulated weather and event scenario, compare home, each site, delaying and a reachable fallback. Report gain over home in percentage points and the chance of success away when home fails. Also report the reverse, travel time, likely usable minutes and latest useful departure. A secondary site under the same cloud bank offers little insurance. Only simulate a switch if it could be chosen using information available at that time and the second drive is feasible.

## Define what counts as seeing it

These are proposed user-selectable success tests. Durations and quality cutoffs should come from the observer. Avoid a universal sky score.

| Goal | Example observable outcome | Dominant data beyond basic weather |
|---|---|---|
| Solar eclipse | Second contact visible, any glimpse of totality, or full totality uninterrupted, reported separately | Site-specific path and contacts, solar limb clearance, direct-beam transmission, rapid cloud motion. Outside the umbra the chance of totality is zero. |
| Lunar eclipse or Moon | Chosen phase, limb feature or occultation visible for the requested interval | Moon altitude, phase and libration, terrain and horizon extinction. A red eclipsed Moon has different contrast from a full Moon. |
| Planet | Detect Jupiter, or separately record cloud belts at a chosen image scale | Apparent size and altitude, seeing, dispersion, field of view, cooling and tracking. A sharpness test requires measured images or seeing. |
| Aurora | See texture visually for five minutes or detect emission in a specified exposure | Solar wind and magnetic trends, auroral geometry, moonlit background, low clouds and horizon. Forecast the occurrence and local detectability separately. |
| Deep sky | Accumulate 45 usable minutes in two hours, with a minimum sub-exposure quality | Surface brightness, filters, Moon separation, aerosol, sky radiance, field rotation, tracking and rejected frames. Sum usable exposures when interruptions are acceptable. |
| Meteors, comets and occultations | At least one meteor, comet detected above background, or timed disappearance recorded | Radiant and visible sky area, updated brightness/orbit, path uncertainty and camera cadence. Keep event uncertainty separate from weather. |

## Where to spend effort first

| Decision lead | Useful inputs | What to show |
|---|---|---|
| Months to more than 15 days | Local geometry, long-term weather by season and hour, historical satellite cloud, light maps, site surveys | Historical odds and geometric eligibility. Choose destinations and backups. |
| 3–15 days | WeatherNext full runs, ECMWF and GEPS comparisons, route feasibility | Regional alternatives and forecast disagreement. Avoid minute-specific promises. |
| 12–72 hours | Updated ensembles, HRDPS inside 48 hours, astronomy guidance, smoke and aerosol, marine air, road conditions | When to leave and how much local uncertainty remains. |
| 0–12 hours | Successive GOES scans, METAR, HRDPS, cameras, current space weather and road events | Re-rank sites as conditions evolve. Prioritize cloud motion near departure and arrival. |
| Last hour | On-site image quality and local sky cameras, latest clouds and solar wind, access confirmation | A short-term go, wait or fallback call with a timestamp. Keep the original prediction for scoring. |

Use **Cloud Storage** for the full WeatherNext member trajectories. Earth Engine can help prepare terrain and imagery. BigQuery can help compare forecast history. The same WeatherNext statistics from different interfaces are duplicate evidence. [Google's access guide](https://developers.google.com/weathernext/guides/access-forecast) explains what each contains.

## Evidence from eastern Newfoundland

**Station coverage.** I queried the [Canadian climate station catalogue](https://api.weather.gc.ca/collections/climate-stations/items?bbox=-55.5,46.5,-52.5,49.5&limit=500&f=json) in a study box from 46.5–49.5°N and 55.5–52.5°W. This deliberately includes Gander as a comparator. I kept records with hourly end dates on or after 1 November 2026, retrieved [ECCC hourly observations](https://open.canada.ca/data/en/dataset/df2e6e1a-6057-4c4d-a509-94aa57705a8c) with a date buffer and filtered the returned UTC timestamps to November. The [station audit](station-audit.csv) contains counts and reproducible requests. Each field counts nonempty observations, excluding NA/ND, per unique UTC timestamp. Flags and station moves still need quality review.

- Of 13 station records, only **St. John's International (719 hours)** and **Gander International (718 hours)** had visibility values. All 13 provided some temperature and dew point data. Gander Airport CS and Gander International are separate records.
- Bonavista, Cape Race and Terra Nova had useful surface measurements but no visibility values in that collection during the sample. Airport visibility is horizontal. It cannot label whether Jupiter was visible through a break in cloud.
- These are coverage checks for one month and one product. Search aviation reports separately. Contains information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada).

**Aurora coverage.** I screened the [Aurorasaurus 2014–2025 cleaned web-observation CSV](https://zenodo.org/records/16783265) using the same inclusive box on numeric st_x longitude and st_y latitude. Just **one of 22,280 rows** fell inside it. It was positive. This says little about aurora frequency. It shows how sparse local labels are in this release. [The project explains reporting and curation](https://blog.aurorasaurus.org/?p=2520). Use regional reports for context and collect synchronized local evidence. Treat a missing report as an unknown outcome.

**Lead time.** [NOAA OVATION](https://www.swpc.noaa.gov/products/aurora-30-minute-forecast) normally looks 30–90 minutes ahead and can lose that lead on fallback. Compare its forecast time to setup completion, even on a short trip. Never keep the last map fixed through a two-hour drive. Use broader activity scenarios beyond its horizon and schedule a new decision at an accessible stopping point.

## How to estimate W

Let the decision time be when the user asks. X is the origin, Y the proposed departure, Z an exact setup site and N the event, success rule and equipment. Keep the forecast conditional on information actually available at the decision time. The following design should be tested against real trips.

1. Draw a coherent weather trajectory, an event trajectory when uncertain, access and delay, and optical conditions. Use shared scenarios across sites. Estimate dependence from simultaneous observations or use whole historical residual sequences. Do not pair member 7 of different models merely because they share an index.
2. Set ready time to departure plus drive, parking, walk and setup. Intersect the remaining session with event contacts, access hours and the return deadline. At each time test geometry, target contrast, cloud transmission and required seeing. Use event-scale timing but retain unresolved uncertainty between forecast samples.
3. Record one success indicator for the entire scenario. Calculate the weighted fraction of scenarios that succeed. Repeated sub-hour draws from one member share its weight. Report the conditional chance given timely setup separately from the overall trip chance. Do not multiply independent hourly cloud, road and event percentages.
4. Learn the mapping from this score to observed trip outcomes on **separate, later dates**. Pool sparse sites cautiously. Fit simple logistic recalibration first, then compare more flexible methods when data supports them. Use [reliability curves and held-out calibration](https://scikit-learn.org/stable/modules/calibration) and [proper probability scores](https://scikit-learn.org/stable/modules/model_evaluation.html). Group uncertainty estimates by storm or night, avoiding false precision from multiple images of one sky.
5. Test the **whole site-selection policy** on later nights and unseen locations. Compare success per trip, unnecessary drives, missed opportunities and extra kilometres against staying home, the nearest dark site, persistent cloud and the raw ensemble. Show an uncalibrated score or a range until the reliability data support a percentage. For rare eclipses, validate ordinary Sun or Moon sightlines at comparable angles, then separately test eclipse geometry and disclose the weaker evidence.

A worked arithmetic example uses **invented** paired results for 100 equally weighted scenarios. Suppose 43 succeed both places, 24 only away, 9 only at home and 24 neither. The raw away score is 67%, home is 52%, and the expected gain is 15 percentage points. The drive rescues 24% of scenarios and loses 9%. Calibration, uncertainty and drive cost still matter. These numbers are unrelated to the Jupiter example.

## Data collection plan

- **Start the observation record first.** Pair a coastal camera with an inland camera on the same nights. At each site record a georeferenced horizon panorama, tripod positions, nearby lamps, sky brightness by sector, instrument details, site hours, parking and setup time. Capture stars by sky sector, cloud, aurora, exposure and sensor health. Match telescope sharpness and actual observer logs to the same timestamps. Separate equipment failure from cloud. An all-sky camera cannot directly measure telescope seeing.
- **Keep a replayable archive.** For every forecast store provider, version, run, member, publication time, first successful retrieval, valid interval, grid, units, uncertainty, licence and quality flags. Preserve the actual payload or a permitted snapshot. Backtests must exclude every record that arrived after the decision. Grid reanalysis and revised space-weather science products can inform climatology but can leak future information.
- **Log the alternatives.** Save all candidate routes and predicted arrival quantiles at decision time, the actual choice, delays, exposure attempts, outcome, failure reason and whether an unvisited site was independently observed. A skipped trip is not a failed observation. Use cameras at unchosen sites to measure the benefit of choosing a different site.
- **Add complexity when it wins.** Begin with clear-interval prediction for a bright star or planet over several directions and lead times. Add aurora and instrument-specific goals as labels arrive. Verify against later storms, separate coastal and inland sites, seasons, Moon phases and equipment. Report sample support and the age of each critical source.

## Access and publication

The full ensemble is [Requester Pays](https://docs.cloud.google.com/storage/docs/requester-pays). Crop by region, time and variable and reuse cached chunks. Keep credentials, route histories, personal addresses, camera images and restricted forecasts outside a public repository. Google's [weather licensing guide](https://developers.google.com/weathernext/guides/disclaimers) distinguishes historical data by valid time from real-time data. Read [sections 2–4 of the terms](https://storage.googleapis.com/weathernext-public/terms-of-use.pdf) before sharing. Simple crops or recolouring do not qualify as a value-added service. Non-retrievable published results have attribution and notice requirements. Keep route, catalog, camera and map licences separate.

This study did not enable services, download paid forecasts, create a monitoring job, train a model or establish operational forecast accuracy.
