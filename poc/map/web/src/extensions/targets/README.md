# Offline target catalogue

Registered Sky panel `targets` uses the shared selection. Search name or stable ID,
filter class and activate a native button with Enter or Space. Duplicate Jupiter
names always show their IDs and evidence. Selection changes only `target`; site,
cutoff and valid UTC remain untouched. No remote catalogue requests occur.

Import `catalogue`, `filterTargets`, `createTargetAdapter`, `CatalogueResult` and
`CatalogueRecord` from `./catalogue`. The adapter follows the shared envelope and
abort contract. Jupiter delegates to the [computed track adapter](../track/README.md).
Other IDs produce explicitly simulated records with invented angles, separate from
computed data. Consumers must clear old angles before loading, handle unavailable
and request failure separately, and dispose `LatestRequest` when closed. No active
panel means no work. When the optional dome module is installed, activation registers this adapter with
its `setDomeTargetAdapter` hook and releases it on cleanup. Without that module,
the catalogue still works. Selection/time updates change button pressed state in
place so keyboard focus survives playback; search/filter changes rebuild options.
With no site selected, the panel asks the user to choose a named town.

Supported illustrative sites are `st-johns` and `whitbourne`. Synthetic samples
cover 2027-01-10 00:00–04:30Z at exact 30-minute intervals (Jan 9 20:30–Jan 10
01:00 America/St_Johns). A 15-minute frame has no sample. Angles are clockwise from
true north with AIRLESS altitude; they are not terrain clearance or visibility.
Release and actual availability remain unknown, distinct from valid time. These
examples are neither observations nor measured forecast skill.

From repository root:

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
(cd poc/map/web && npx playwright test --config src/extensions/targets/playwright.config.ts)
git diff --check
```

Expected and actual: five tests pass; production TypeScript/build pass. Adapter
checks select all synthetic classes with fixed site/time, preserve computed schema
using a labelled test double, disambiguate duplicate names, reject unsupported
sites/unknown IDs/missing times/intermediate frames, and distinguish request errors.
Browser tests exercise the real application panel with external requests blocked,
keyboard selection with retained button focus, filtering, empty results, evidence labels, fixed site/time,
missing-coordinate state, close cleanup and no horizontal overflow at 320/375/1280.
The local scene API is absent in this browser run, so positive angle evidence is
adapter-level, not an end-to-end server or field observation. Computed numbers in
the test double are not retained Horizons samples. No CSV files or dependencies
changed. Relative README link checked; diff whitespace check passes. Existing
large-map bundle warning remains.
