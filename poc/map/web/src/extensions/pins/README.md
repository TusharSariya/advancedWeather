# Session pins (#285)

Open Sites / Session pins in the Explorer panel. Add the two illustrative towns
or unsupported test point using native keyboard buttons; clicking an uncovered
map area adds an arbitrary point while this panel is open. Existing map town
selection also adds the corresponding pin. Select is idempotent. Removing the
active pin selects the next entry, or the previous final entry; focus follows it.
Removing the final pin or clearing returns focus to the first Add button.
Closing the panel removes map and UI listeners while preserving session pins.
Reload starts an empty session. No persistence, lookup service, GPS or provider
request is used. Unknown access and clearance remain unknown.

`store.ts` exports `sessionPins`, `createPinStore`, `examples`, `Pin` and
`PinSnapshot`. Consumers (#287–289) can call `subscribe(callback)` (immediate
immutable snapshot, returns unsubscribe), `snapshot`, `add([longitude, latitude])`,
`select(id)`, `remove(id)`, and `clear()`. IDs are stable within the session, including
remove/re-add until clear; town IDs are `st-johns` and `whitbourne`. Custom IDs are opaque.
The active ID is synchronized with the extension context's `site`; no time or
cutoff is changed. Import the store directly to avoid importing presentation CSS.
Selecting null clears only active selection, preserving pins. Unchanged selections do not notify subscribers or replace focused controls. Clear discards coordinate-to-ID mappings. Subscribers must unsubscribe when disposed. Do not log or persist coordinates.

Coverage here is a deliberately conservative fixture capability label, not a
geospatial model: only the exact two illustrative coordinates are supported.
All arbitrary points say outside coverage (unsupported by local fixtures), even
if geographically near a town. No weather, access or forecast skill is inferred.
The unavailable-map fallback is the same keyboard list. No custom marker layer
is created; selection is visible in the panel and shared selection interface.

From repository root:

```sh
npm ci --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/extensions/pins/*.test.mjs
npm --prefix poc/map/web run build
(cd poc/map/web && npx playwright test -c src/extensions/pins/playwright.config.ts)
git diff --check
```

Verified: five unit tests pass; production build passes; three Chrome production
browser tests pass at 320/375/1280 CSS pixels. Browser tests block external
requests, stub the local API as unavailable, and use `?offline=1`. They check all
three entries, repeated keyboard selection without duplicates, active removal
and focus, arbitrary map click, unsupported coverage, clear and reload, empty
local/session storage, unchanged URL, no external or mutation requests, and no
panel horizontal overflow. Unit negatives cover invalid coordinates, absent IDs,
immutable snapshots and unsubscribe. Initial browser clicks hit the overlay;
using an uncovered map point corrected the test. Initial config cwd was corrected.
These results are computed synthetic fixture evidence, not field observations.

Limits: no screen-reader session or full weather API validation; core weather is
intentionally unavailable in these pin-only browser cases. Browser checks inspect
Web Storage, URLs and request traces; code contains no IndexedDB/cookie APIs.
Build retains the existing large-main-chunk warning. No CSV changes or relative
links are present in this document.

Registration regression: the shared site selection owns initialization.
`bindPinSelection` adopts it before observing store changes, skips the initial
store notification, and suppresses reciprocal publication. Delayed-registration
unit coverage proves a selected town is not cleared; an unsupported external
identity is preserved without inheriting a town. The original cloud browser
suite passes all three widths against the actual local API:

```sh
(cd poc/map/web && PINS_TEST_PORT=50285 npx playwright test -c src/extensions/pins/playwright.config.ts)
(cd poc/map/web && npx playwright test -c src/extensions/cloud/playwright.config.ts)
```

`PINS_TEST_PORT` overrides the default 49285 when another test server owns it.
Mobile browser tests scroll the canvas into view and locate an uncovered canvas
point rather than relying on a fixed page coordinate. Both suites passed after
the registration correction; no shared files or dependency locks changed.
