# Responsive application layout

Auto-discovered layout extension, with no additional panel. Retains the native
Explorer panel selector so all registered named features remain keyboard reachable.
Escape or Close feature unmounts the selected panel and returns to the selector.
The phone panel becomes a scrollable nonmodal inline sheet; clock, attribution
and readings remain in the document. Existing control IDs and state are retained.

Uses kit placement tokens and theme colors. Observes timeline dimensions for panel height only and
map recovery for initial camera fitting, replaces the public basemap fit hook and its existing Fit island
listener, and restores both on disposal. Camera padding reserves the measured
timeline height. Phone map is its own 330px region instead of sitting behind the
entire document. Map, then time, precede extended readings and attribution.

Run from repository root:

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/layout/playwright.config.ts
git diff --check
```

Tests use offline Chrome with external requests blocked: 320, 375, 1280 widths,
667x375 landscape and 640x450 reflow equivalent to a 1280x900 viewport at 200%.
Assertions cover projected southern tip above the timeline, horizontal overflow,
long evidence panel, Escape/focus return, graphics failure and retry. This is
synthetic rendering evidence, not field observations or forecast skill.

Limitations: local weather API is absent in this harness, exercising unavailable
clock text. The controls fixture suite passed 6/6, including pending seek, render failure
with retained text, and recovery. These are simulated inputs. Browser zoom itself and
screen-reader output have not been manually checked. No live map host requests.

Validation results: build passed, layout 6/6, existing kit 3/3, shell 7/7,
and controls 6/6.
The first layout run caught a selector/Fit overlap on desktop; navigation now
reserves the map tool column. A later first-load race in panel expansion was
fixed by synchronizing the initial selected value on activation. A simultaneous
kit run was rejected by Vite's project lock; sequential rerun passed.

Existing shell regressions at the isolated layout port:

```sh
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/layout/shell.config.ts
```

Controls fixtures require the web directory as their working directory:

```sh
(cd poc/map/web && npx playwright test -c src/extensions/layout/controls.config.ts)
```

The unmodified native select scales to registered option counts without a grid
of 25 buttons. This base contains only the kit and track views; the full combined
25-panel application must be rechecked after integration.

Follow-up overlap checks cover both markers, timeline and attribution while a
long panel is open, including 1280x800. Desktop fitting permanently reserves the
measured feature lane, so opening or closing features never moves a manual
camera. Timeline resizing/visibility only remeasures panel height, never fits the
map. The mobile sheet stays inline so all map, clock and attribution controls
remain reachable without dismissal. Tests Tab into the long panel disclosure,
activate it with Enter, dismiss with Escape and assert focus return. Manual
camera center/zoom remain unchanged after timeline hiding.

Follow-up verification: layout 6/6 and shell 7/7 pass with build and diff checks.
Chrome intermittently logs a ResizeObserver undelivered-notifications warning on
phone layout changes; geometry and interaction assertions pass. This warning is
recorded as a remaining diagnostic limitation, not treated as a passing console
cleanliness check.

Replay follow-up: hidden or display-none timelines use the footer/viewport as the
panel and explicit-fit lower boundary. Hidden attribute changes are observed
without refitting the camera; CSS honors the timeline hidden attribute. Desktop
regressions assert the exact footer-derived panel max-height and usable height
while the timeline is hidden. Phone fit reserves 64px below geography for the
southern marker. Layout readiness is exposed as `data-layout-ready` after the
initial fit; geometry assertions wait for asynchronous marker placement rather
than sampling a pre-layout frame. Build and 18/18 repeated layout cases passed.

## Integrated application regression pass

The integrated application now uses the inline layout up to 1000 CSS pixels,
including 820x600. Map tools form a single row above the town markers. Replay
Exit participates in normal grid/flex flow instead of covering town buttons.
Feature selects inherit their panel font and have a minimum 44px height.
Marker click/keydown/keyup propagation is stopped at the native button, preserving
its own selection handler while preventing synthetic keyboard clicks from
creating a contradictory map pin. Listeners are cleaned up on disposal.

Verification against the combined application: build passed; original shell 7/7,
standalone layout 7/7, controls/failure 6/6, and production/API integration 5/5. Production
checks use the built application and real local scene API, block external
requests, select Whitbourne with Enter while Pins is active, assert its active
name and no Outside coverage, traverse the long evidence panel by keyboard,
check marker/timeline/footer overlap, and enter/exit replay without covering the
town buttons. Layout tests also cover 667x375 landscape and 820x600. These results
supersede the earlier base-only integration limitation above.

For production integration, generate the scene, build the web application and
start the local server as documented in [the server guide](../../../../server/README.md), then run:

```sh
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/layout/production.config.ts
```

The production build deliberately omits development map test hooks. Production
assertions therefore exercise DOM and native keyboard behavior; camera/failure
injection remains in the unchanged development-hook layout and controls suites.

The standalone `playwright.config.ts` layout suite needs no API server and tests
unavailable weather gracefully. Replay entry/exit is tested only by
`production.config.ts`, which requires the built application and local API on
port 8000. This avoids making the standalone command depend on a running API.

## Reachable desktop failure status

At widths above 1000px the status card now fits the existing 112px tool lane to
the right of the feature panel. Its text and Retry map button wrap within that
lane. This preserves the full status region without placing it over long panel
content; phone placement and theme styling are unchanged.

The standalone layout suite now has 15 cases. Eight new cases open Sites to trip
at 1001, 1024, 1280 and 1440 pixels in Original and Red light modes, then inject
map failure. They assert that the full status card does not overlap the panel,
the center of Retry map hits the button itself, an unforced click recovers the
map, and keyboard Enter recovers a second failure without closing the feature.
The same cases retain marker and timeline non-overlap checks. All 15 passed
without an API on port 8000; expected local proxy refusals exercise unavailable
weather/replay data. Build passed. These are synthetic rendering checks only.
The unchanged original shell suite also passed 7/7, including launch failures,
phone marker separation and short desktop fitting. `git diff --check` passed.
