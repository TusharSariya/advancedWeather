# SWPC bulletin UI

Issue #522, parent #455. Checked December 22, 2026. Incremental cost $0.

Open Source catalogue → Inspect local catalogue → NOAA forecast text directory → Open source view. Select three-day or 27-day guidance, enter setup UTC or copy the active map forecast hour. The requested instant also displays America/St_Johns time. Product descriptions preserve three-hour and daily semantics.

The [source review](../../../source-swpc-text/README.md) provides documentation and synthetic parser examples. There is no qualified bulletin edition or numerical bulletin API. Consequently the UI cannot assign a native bin, show a real index, establish expiry or choose a historical revision. Those acceptance checks remain open. No source acquisition occurs.

Production build and Chrome tests at 320 and 1280 pixels passed. Tests exercise actual catalogue navigation, 02:59/03:00 UTC requests, product switching, missing setup, keyboard activation, preserved forecast canvas, overflow and cleanup. Zero external requests occurred. Boundary tests establish request handling only, not native interval matching.

Run `npm run build --prefix poc/map/web`, start the standard local launcher on port 49522, and run `node poc/map/e2e/m4/ui/source-25/check.mjs`. `BASE_URL` supports a different local test server.

Hand off navigation integration to #474 and combined release checks to #475. Native bulletin grammar, issue/receipt/revision verification and replay remain source work under #468.

## Retained provider integration

The revised view reads the local guidance API for three-day and 27-day products.
It displays original issue, receipt and digest, age at setup, the matching half-open
UTC interval and provider Kp. The outlook includes daily A index and radio flux.
Every interval also has America/St_Johns labels. The editable decision cutoff
remains fixed across subsequent reads and excludes editions received later.

The earlier missing-data limitation is superseded by the retained NOAA records.
There is no automatic refresh or remote request. Setup outside coverage has no
applicable guidance. Invalid or unavailable input clears the previous display.
This does not establish local aurora visibility or a historical publication time.

Build, eight repository checks and browser checks pass at 320 and 1280 pixels.
The real records select 00–03 UTC at 02:59 and 03–06 UTC at 03:00, show the daily
outlook, and disappear before receipt. Keyboard, empty input, layout, cleanup and
zero external requests pass. Run the existing check.mjs with BASE_URL set to the
local server. Handoff to #474 and #475 includes integrated replay verification.
Incremental provider requests and spend are zero.
