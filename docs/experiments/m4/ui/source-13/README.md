# Historical station UI

Issue #510, parent #455. Source catalogue → Inspect local catalogue → NOAA GHCNh and ISD → Open source view opens the historical station inspector. Select GHCNh or legacy ISD, enter an archive identifier and UTC interval, then inspect readiness. The result includes local Newfoundland times and preserves the underlying real forecast.

The retained source research contains format contracts and synthetic reader examples only. No operational archive adapter or qualified historical observations exist. Consequently this view performs no source reads and displays no measured series, QC results, deduplication count or missing-hour count. It describes source-specific units and quality requirements without interpreting unverified records. Station input is transient and performs no lookup.

Verified with the offline production build and Chrome at 320 and 1280 pixels. Catalogue navigation, keyboard activation, invalid station, reversed interval, archive switching, cleanup, retained forecast canvas, no horizontal overflow and zero external requests passed. No delayed observation response exists to exercise. Test station text is fictional and never claims coverage.

Run from repository root with the local server running.

```sh
npm run build --prefix poc/map/web
BASE_URL=http://127.0.0.1:49510 node poc/map/e2e/m4/ui/source-13/check.mjs
git diff --check
```

The historical hour, lineage, deduplication, quality and decision-cutoff observation checks remain open pending a qualified source and adapter under #465. #474 owns shared Replay navigation and #475 owns release verification. No provider calls or incremental spend. Removing this component reverses the UI change.
