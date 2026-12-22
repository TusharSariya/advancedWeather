# Responsive application layout

Auto-discovered layout extension, with no additional panel. Retains the native
Explorer panel selector so all registered named features remain keyboard reachable.
Escape or Close feature unmounts the selected panel and returns to the selector.
The phone panel becomes a scrollable nonmodal bottom sheet; clock, attribution
and readings remain in the document. Existing control IDs and state are retained.

Uses kit placement tokens and theme colors. Observes map/timeline dimensions and
map recovery, replaces the public basemap fit hook and its existing Fit island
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

Validation results: build passed, layout 5/5, existing kit 3/3, shell 7/7,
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
