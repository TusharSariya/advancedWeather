# Provider availability and privacy checks

Issue #405, checked 2026-12-22. This local example integrates the existing
[access rules](../32-access-evidence/README.md) and
[routing evaluator](../33-trip-options/README.md) with the
[#37 boundary](../37-failure-and-sharing/README.md). All inputs are fictional.
The earlier evidence remains unchanged.

The failure matrix retains the #37 ordering and timestamps. Closed roads take
priority over expired sky. Impossible visit windows and unknown access have
distinct messages. Unsupported trip estimates replace the old calibration
prerequisite. An unvisited alternative stays unknown. No success probability is
exported. Loading, offline, retry and refreshed decision examples are available
in [the keyboard-operable example](example.html). Retry preserves source age.
Refresh creates a separate decision and leaves the previous record unchanged.

The private/public field list and provider terms review from #37 still apply.
The exporter permits only the controlled state, abstention action, unsupported
estimate label, unknown outcome, fixed fictional cutoff and fictional attribution.
Real provider sharing rights remain a per-source decision. Private coordinates,
URLs, filenames, metadata, restricted values and unknown nested fields never
enter the public output. The negative check scans the complete HTML and JSON,
including attributes and embedded text. The example has no copy, map, image,
logging or download feature. Those surfaces require verification when implemented.

Run from the repository root.

```sh
python3 -B docs/experiments/37-validated-sharing/check.py
node docs/experiments/37-validated-sharing/browser.mjs
python3 -B -m unittest discover -s tests
```

Observed checks pass for all seven failure states, 18 upstream access cases,
closed and unknown routes, delayed access evidence and an empty visibility window.
The routing outputs cannot produce a positive drive result in those cases.
Whole-output export checks preserve permitted fields and reject an invalid state.
Phone and desktop browser checks at 320 and 1280 pixels verify keyboard disclosures,
readable layout and zero network requests. The narrow layout test initially found
overflow in exported JSON. Wrapped preformatted text resolves it.

This completes the revised boundary design and fictional integration checks for
review by #12, #474 and #475. It does not establish production application export
coverage, human comprehension or screen-reader speech. No provider capture,
private collection, deployment, requests or spending occurred.
