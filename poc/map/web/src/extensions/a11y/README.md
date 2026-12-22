# Integrated accessibility checks (#301)

This explicit Node/Playwright harness runs the real application and local v1 API.
It does not register a decorative application panel. Inputs are synthetic,
including the offline geography and cloud/fog fixture; results are computed test
evidence, not observing outcomes or measured forecast skill.

## Reproduce

From the repository root, install pinned prerequisites with `npm ci --prefix
poc/map/web` and follow the [server setup](../../../../server/README.md).
Generate the local fixture and start the API on loopback port 8000:

```sh
python3 -B poc/map/scene/generate.py poc/map/scene/output
poc/map/server/.venv/bin/python -B -m poc.map.server.app --scene-dir poc/map/scene/output
```

In another terminal run `npm run dev --prefix poc/map/web -- --port 49301`.
Then create baselines once, inspect each PNG, and rerun without update:

```sh
UPDATE_BASELINES=1 node poc/map/web/src/extensions/a11y/check.mjs
node poc/map/web/src/extensions/a11y/check.mjs
```

Screenshots and the JSON report stay in ignored `local/`. They are local-only,
reviewable artifacts, never published assets. Updating overwrites all six PNGs;
review the differences and record the reason before accepting an update. Exact
pixels are intentionally machine/browser specific. Keep Chrome, OS fonts, device
scale and viewport constant; regenerate after a reviewed environmental change.
The harness records Chrome's version, pins time to 2027-01-10T00:00Z, uses Arial,
disables motion and rejects non-loopback browser requests. No live assets load.

## Method and limits

Tab from initial document focus to Explorer, then use repeated first-letter keys
to cycle native select options, allowing the typeahead buffer to expire between
views. Every registered view is opened this way. Tab enters available controls. If a
view has no focusable controls, Shift+Tab returns to Explorer before Escape; the
report records that distinction. Replay loading is awaited before entry.
Escape inside the shell must restore Explorer focus. No pointer, focus injection or selectOption
is used in that journey. The Sites to trip journey adds both towns with Tab and
Enter and requires frame 6's 60 pp comparison in a semantic table. It checks the
status role and slider value text. Each visual variant reloads a fresh application, seeks frame 6, adds both towns,
and normalizes scroll positions. Theme setup for visual tests uses selectOption;
that setup is not claimed as keyboard evidence.

The missing-name mutation must fail the browser accessible-name assertion. The
clock-cover mutation must fail a center-point occlusion test and change screenshot
bytes. Both negative cases are removed after testing. Six viewport/theme variants
(320, 375, 1280 CSS pixels; dark/red) require no document horizontal overflow,
visible unobscured clock and exact screenshot agreement with local baselines.

This is not a WCAG certification. DOM live regions do not prove screen-reader
speech. Each view's entry and return are covered, not every internal workflow.
Center-point occlusion and document overflow do not establish that every label or
control is free of overlap. Font availability and OS rendering can change pixels.
A dedicated screen-reader evaluation, full contrast audit, and broader internal
workflow coverage remain future checks. Existing upstream view defects must be
reported rather than repaired outside this issue's allowed directory.

## Recorded local evidence (2026-12-21)

Chrome 159.0.8154.113 on macOS traversed all 29 registered views at 375px.
The finalized readiness-aware journey reported no focus-return defects and no
unnamed controls in the captured role snapshots. The two towns were added using
Tab/Enter, the table reported 60 pp at frame 6, the column headers had scopes,
the cloud cards explicitly said simulated, and the status distinguished unknown
release/availability. These are non-colour cues and semantic evidence only.
All six baseline PNGs were inspected: clock and Explorer remained readable;
mobile content below the viewport requires ordinary scrolling. The captured
viewport does not depict the full comparison table below the fold.

Both intentional mutations were caught. An early visual comparison also caught
traversal-dependent state; fresh page loads and explicit frame/scroll setup now
isolate each visual variant. Earlier apparent Escape failures were Tab leaving a
panel with no enabled controls, not a failed Escape handler inside the panel.

The separate unchanged comparison run exited 0: all six PNGs matched byte for
byte, all 29 views completed, and `defects` was empty. Both negative controls
were detected again. `node --check` and `git diff --check` passed; the server
relative link resolves and local generated artifacts are ignored. No CSV changed.
