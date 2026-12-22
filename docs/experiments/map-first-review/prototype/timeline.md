# Extended local replay timeline (#655)

The map reads `/timeline` for its UTC range, replay anchor and retained coverage.
The initial selection is three hours after that anchor. Each layer requests
`/frame?model=wn&field=cloud&valid=<UTC ISO instant>` at the exact selected time.
The server consults the integrity checked local range cache, then the existing
native adapter. It never asks a provider or substitutes another model.

The range supports hourly keyboard movement, Home/End, midnight UTC day ticks,
day jumps and Replay. Labels include the Newfoundland local date and UTC offset;
the exact UTC time stays visible. Past positions are earlier forecasts, not
observations. Per-layer retained endpoints and explicit gaps distinguish shorter
coverage. A new selection clears old values immediately. A 90 ms input debounce
coalesces scrubs, and generation checks prevent late responses repainting them.
A bounded 48-frame browser cache avoids repeat frame reads during nearby scrubs;
entries last at most 60 seconds and never beyond a supplied expiry. The backend
rechecks local retained data.

Compare and Trip preserve the selected UTC instant and render four adjacent
hours. Map requests only the selected instant. Switching models, cloud levels
or backgrounds preserves time. The range input remains mounted during updates
so keyboard and touch focus survive. No hundreds-hour comparison table loads.

## Verification

Run the prototype's unittest discovery with the project's Python environment and
`PYTHONPATH=poc/map/server`. `test_timeline_ui.py` exercises the HTTP boundary
with fixture adapters: catalogue transport, native fallback, exact UTC forwarding
and invalid input rejection. `test_timeline_index.py` covers UTC/DST and index
semantics. These fixture tests do not establish provider forecast accuracy.

An offline Chromium run with retained public-source data checked 1366, 390 and
320 px widths, first and last positions, replay, keyboard focus, selected-time
continuity across all views, both towns, native initial wind, explicit wind gaps
at the horizon, rapid input and satellite switching. No horizontal page overflow
or JavaScript errors occurred. Screenshots and request evidence stay private.
The replay spans 2026-12-21 22 UTC to 2027-01-06 00 UTC; history and horizon
cloud values came from retained WN3 frames, not fixtures. No provider downloads
or charges were incurred by this work.

## Limits and handoff

This is the existing local Avalon prototype, with a fixed cached geography crop,
not a live forecast service. Confirmed times do not guarantee every field or
model is retained. The existing HRDPS and WN3 native adapters retain their short
windows. Hourly range positions do not interpolate missing native fields.

Capture readouts are delegated to #656. `/timeline` includes records and
`/frame` preserves valid, initialization, receipt, source, units, statistic and
available interval/expiry metadata. Extended frames provide safe constituent receipts rather than internal parent
keys. Legacy native adapters provide captured run, receipt and available expiry,
publication and revision metadata. Missing publication or expiry stays unknown.
