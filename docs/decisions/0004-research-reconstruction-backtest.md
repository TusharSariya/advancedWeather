# ADR 0004 · Score backfilled forecasts as a labelled research reconstruction

**Status** · Accepted by the owner December 24, 2026. Proposed the same day under [#947](https://github.com/TusharSariya/advancedWeather/issues/947) (parent [#940](https://github.com/TusharSariya/advancedWeather/issues/940)). It works inside [ADR 0001](0001-forecast-availability.md), which allows a marked research reconstruction, and follows [ADR 0002](0002-provider-fidelity.md) and [ADR 0003](0003-archive-retention.md). It authorizes no download or spending.

## Context

The strict backtest asks what was on this machine before 18:00 UTC on the day of the decision. Forecasts downloaded later (backfilled) carry the download time, so none of them qualify and the [M7 report](../experiments/m7/README.md) scored 0 of 365 nights.

A reconstruction asks a weaker question: if the system had been running then, which forecast could it probably have had? The answer is an estimate. Scores built on it describe how well the cloud forecasts did, not what this system would have advised.

## Options

| Option | Fidelity to what was known | What it gives |
|---|---|---|
| Strict only | Exact | No scores until a season or more of daily captures has built up |
| Treat the run's start time as its availability | Leaks forecasts that were still being computed | Scores that look better than possible. Rejected by ADR 0001 |
| **Start time plus a documented delay per source, in a separate opt-in mode (proposed)** | Estimated, stated in every output | Scores now, labelled as reconstruction |

### Which hours to score

The strict night window is 01:00 to 05:00 UTC. Several archived forecasts have nothing inside it.

| Rule | Effect |
|---|---|
| Keep 01:00 to 05:00 | AIFS (6-hourly) and GEFS (no 03:00 step archived) score nothing. IFS has one hour (03:00) up to 144 h and none after |
| **00:00 and 06:00 UTC for every model (proposed)** | Every model has these steps at every range. Forecast and observation describe the same two instants. They fall one hour before and after the window (20:30 and 02:30 NST, 21:30 and 03:30 NDT) |
| Each model's own nearest steps | Uses more data, but models are then scored on different hours and cannot be compared |
| Fetch 3-hourly GEFS steps | Gives GEFS a 03:00 value. AIFS still has none, so a second rule is needed anyway |
| Interpolate hourly values | Invents forecasts. Rejected |

## Decision

`python -B -m avalon.backtest_year --reconstruction` runs the reconstruction. Without the flag the strict backtest and its output are unchanged. The two have different output shapes and share no totals.

**Availability.** A stored row counts as available at its run start time plus the delay below. If the provider recorded its own release time and that is later, the later time counts. Stored receipt times are ignored and nothing is written to the archive. A source without a delay in the registry is refused.

| Source | Delay | Later delay, also reported | Basis, checked December 24, 2026 |
|---|---|---|---|
| NOAA GEFS | 7 h | 10 h | [NCEP production status](https://www.nco.ncep.noaa.gov/pmb/nwprod/prodstat/): 30-day average completion of each cycle's ensemble forecasts is about 6 h 30 min. File times on the [NOAA AWS bucket](https://noaa-gefs-pds.s3.amazonaws.com/index.html) showed leads 6 to 36 at about 4 h |
| ECCC HRDPS | 5 h | 7 h | [MSC Datamart](https://dd.weather.gc.ca/today/model_hrdps/continental/2.5km/) file times of 3 h 13 min to 3 h 29 min, one day, three runs. ECCC publishes no schedule that was found |
| ECMWF IFS and AIFS ENS | 10 h | 13 h | [ECMWF open data](https://github.com/ecmwf/ecmwf-opendata/blob/main/README.md): 7 to 9 h after start. [dynamical.org IFS schedule](https://github.com/dynamical-org/reformatters/blob/71ae5767e3c1a9e01a3f15652d010cb681c08426/src/reformatters/ecmwf/ifs_ens/forecast_15_day_0_25_degree/dynamical_dataset.py) (starts 08:05 UTC, alarm at 8 h 40 min) and [AIFS schedule](https://github.com/dynamical-org/reformatters/blob/71ae5767e3c1a9e01a3f15652d010cb681c08426/src/reformatters/ecmwf/aifs_ens/forecast/dynamical_dataset.py) (starts 5 h 59 min after the run). The total adds 1 h to ECMWF's upper figure |
| Google WeatherNext 3 | 9 h | 12 h | [Google FAQ](https://developers.google.com/weathernext/guides/faq): 7 h 45 min on Cloud Storage for 6-hourly runs, plus or minus 15 min, and late delivery reported after 60 min |

ECMWF's dissemination schedule page refused automated reading, so its open data statement was used instead.

**Which run.** The newest run available by 18:00 UTC that has both hours, and started no more than 48 hours before. Archive labels that pinned a run for departure are ignored, because backfilled runs were never pinned at a departure.

**What is scored.** At each of the five anchors and each of the two hours, the fraction of members with at most 25 % total cloud (0 or 1 for HRDPS), against the GOES-19 cloud mask saying clear or probably clear. The score is the Brier score: 0 is perfect, lower is better. A member missing its value makes that sample missing. A missing or flagged observation stays missing. The V4 drive-or-stay decision and its payoff table are **not** run: they assume a continuous hourly window.

**Baselines.** Persistence says tonight repeats the same hour of the last finished night. Climatology is the clear frequency at the same site and hour over the 30 nights before the cutoff (at least 10 observed). It is trailing, not leave-one-out, so it uses nothing from the future. Observations are read without a receipt test, as truth is in the strict mode. The newest one a baseline uses is 12 hours older than the cutoff.

**Uncertainty.** Nights are resampled in blocks of 7 (seed 947, 1,000 draws, 95 % interval), because cloudy spells last days and the sites of one night move together. Below 14 scored nights no interval is given. Scores are also given on the nights all scoring models share. No model is ranked or called best.

## What the archive as backfilled today can score

These follow from the archived run hours and leads, not from measured results.

| Model | Archived | Result at the 18:00 UTC cutoff |
|---|---|---|
| IFS | 00 UTC, to 360 h | Days 1, 3, 7 and 14 |
| AIFS | 06 UTC, to 360 h | Days 1, 3, 7 and 14. With the later delay, from a run one day older than the cutoff day's |
| HRDPS | four runs, 0 to 24 h | Day 1 only, from July 9, 2026 |
| **GEFS** | 18 UTC, 0 to 24 h | **Nothing, at any day.** The cutoff day's 18 UTC run does not exist yet at 18:00, and the previous one stops short of the night. Reported as a missing step |
| **WeatherNext 3** | 18 UTC, mostly 1 to 24 h | **Nothing, apart from nights the one 360 h run reaches** |

Scoring GEFS needs a further download that this ADR does not authorize. The newest GEFS run usable at 18:00 is the 06 UTC run, whose leads 18 and 24 are 00:00 and 06:00 (`--gefs-cycle-hours 6 --gefs-leads 18,24`; days 3, 7 and 14 need 66,72, 162,168 and 330,336). Extrapolating from the one measured lead of 18.1 MB per run, two leads over a year are about 13 GB of free anonymous download. Fetching the 3-hourly step instead would not help: the cutoff day's 03:00 step comes from the unavailable 18 UTC run.

## What could make these scores look better than reality

- A real system has outages, slow downloads and late providers. Here every archived run arrives on schedule.
- Delays were read on one day and applied to a whole year. Provider and dynamical.org schedules changed; the AIFS schedule records a change on October 27, 2026. The HRDPS delay rests on one day. Some products may not have been published in this form all year, which was not checked.
- Backfilled files may be reprocessed or corrected versions of what was published then.
- A 30-night climatology is noisy, which makes it easier to beat than a long record would be.
- Models are scored from runs of different ages (HRDPS about 6 h old at the cutoff, IFS 18 h, AIFS 12 h). This penalises the older ones. The output reports the age.
- The satellite cloud mask at night has its own errors, and one pixel is not the sky an observer sees. "At most 25 % model cloud" and "mask says clear" are different quantities.
- 00:00 and 06:00 are not the scored window itself. Skill in the middle of the night may differ.

The later-delay table shows how much the scores move if delivery was slower. It does not cover the other items.

## What the owner is asked to accept

1. Research-only scores may treat a backfilled run as available at its start time plus the delays above.
2. The reconstruction scores 00:00 and 06:00 UTC instead of 01:00 to 05:00.
3. It scores cloud at those instants against satellite observation, without the drive-or-stay decision.

Accepting does not make any result causal, a measure of this system's advice or a trip-success probability.

## Review trigger

Revisit when a season of strictly causal captures exists, when a provider or dynamical.org changes its schedule, when new run hours or leads are archived, or if anyone wants these scores to support a decision claim.
