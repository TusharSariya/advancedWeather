# Retained GOES scan archive

Issue #539, parent #455. Open Source catalogue, Inspect local catalogue, NOAA GOES open data archive, Open source view. Three exact acquisition starts group nine retained G19 products. Each entry shows its native interval, creation, receipt, generation, digest, units and quality vocabulary. Coverage is the retained 5 × 5 sample near St. John’s. Whitbourne and hidden lower cloud remain unknown.

Choose the December 22 03 UTC interval and open CMI, ACM or HT. The existing ABI renderer opens the exact requested start and field. The archive imports the shared local read and selection functions from #504, with no duplicate rendering implementation or archive download. Later local reads recheck retention. Missing or duplicated products disable only their corresponding open action. Malformed timestamps clear the archive.

Build and eight repository tests pass. Chrome checks at 320 and 1280 pixels passed catalogue navigation, keyboard handoff to the exact HT scan, missing HT with CMI still available, layout and zero external requests. Run `node poc/map/e2e/m4/ui/source-42/check.mjs` against the local server using BASE_URL. The successful case uses retained records. The removed HT is an explicit negative fixture. No provider acquisition or spending occurred.

Handoff to #474 and #475 covers combined navigation and replay. The local provider forecast remains mounted while browsing historical scans. Native forecast initialization and historical first availability remain unknown.

Review checks bind each field to its native product filename, G19 platform and exact acquisition start, while preserving differing product end times. Missing generation, digest, creation or receipt metadata disables opening. A negative browser case substitutes the ACM source for CMI and confirms only CMI becomes disabled. Both widths pass. Cloud-mask units now read categorical cloud mask.
