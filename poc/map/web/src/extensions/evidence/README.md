# Evidence origin and limits

Sites → Origin & limits registers with the real map shell and follows its site,
valid UTC and frozen cutoff. Select an illustrative town; unsupported selections
and unavailable map frames produce unknown readings. No arbitrary pin is mapped
to a default town. Selection remains in the application's memory.

Import `EvidenceRecord`, `assessEvidence`, and `exampleEvidence` from `./model`
and `evidenceCard` from `./component` for site cards, trip inputs and failure views.
The card uses the shared kit's native details/summary and owns no listeners.
Consumers replace cards when selection changes; the registered panel unsubscribes
on close. The record distinguishes valid time, release, receipt and cutoff. All
joins use timestamp instants; disclosures display America/St_Johns and original
UTC. Source age means minutes from release to cutoff, only when known and usable.

`assessEvidence` returns state, value, reason and sourceAgeMinutes. Late or absent
receipt, missing source/method/coverage, nonfinite/missing values and unknown
kinds suppress values and verified badges. A known zero remains zero. This is a
provenance gate, not an authenticity or calibration assessment: consumers remain
responsible for supplying truthful kinds, temporal coverage and source methods.

The unit-only `exampleEvidence` records are invented fog, 90 minus a synthetic 55-degree Jupiter
zenith distance, verification of this file's four-record array, and unknown site
access. These unit-only fixed illustrative timestamps are fixture provenance, not real
publication or acquisition events. Angles are not an ephemeris. Real access,
clearance, forecast skill and field conditions remain unknown.

From repository root:

```sh
npm ci --prefix poc/map/web
npm --prefix poc/map/web run build
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/evidence/playwright.config.ts
git diff --check
```

Expected and actual: build passes; four tests pass. Model checks distinguish all
four states, known zero, unknown source age, late receipt, missing source/method,
missing value/receipt, invalid cutoff, NaN, unsupported site and missing valid time.
Chrome checks at 320/375/1280 CSS pixels open the real panel offline, verify the
unavailable API state, render all four fixture disclosures through the reusable
component within the shell, activate a disclosure by keyboard, check no document
overflow with forced colors/reduced motion and close/reopen the panel.
External requests are blocked. The absent local API logs an expected connection
refusal. Positive component fixtures are injected by the test; a successful live
API frame is not covered. No screen-reader session or real-world validation.
No new dependencies, CSVs or relative Markdown links. Diff whitespace check passes.

## Production-source correction

The registered panel now calls `createEvidenceAdapter`, exported from `./adapter`.
It uses FieldsClient (#268) for the actual selected scenario/frame/surface cell
and createTargetAdapter (#275) for retained Jupiter geometry. St John's and
Whitbourne use their supplied coordinates. No synthetic constant angle or fog
percentage is used by the panel. Adapter errors and coverage gaps retain their
own unknown reasons. Requests are cancelled on selection change and panel close.

Source release and historical receipt remain null. The present-day track fetch
receipt is deliberately not used as historical availability. Consequently the
frozen decision stays unknown. Expanding a disclosure shows an explicitly
excluded raw simulated/computed/verified-metadata reading when coverage exists.
These labels describe origin, not historical eligibility. Missing source age is
not displayed. The four unit-only examples still test accepted evidence and late
receipt with simulated timestamps; they are not production source records.

Additional reproduction (repository root):

```sh
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm --prefix poc/map/web run build
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/evidence/production.config.ts
```

Expected and actual: one production-server Chrome test passes. It uses the built
application and real local API on loopback port 51286 with external requests
blocked. Frame 6 St John's fog is Present (1), Whitbourne fog is Absent (0), and
Jupiter altitude matches the retained API record rather than 35°. Moving to frame
7 removes the angle and shows unknown for the exact-sample gap. Both raw source
readings remain excluded from the frozen decision because receipt is unknown.
This supersedes the earlier limitation about successful local API frame coverage;
there are still no live-provider or field-observation claims.

Final review checks: five unit/offline UI tests and one production test pass.
The adapter accepts only coastal-band-01 (mapped explicitly to A), A and B;
retained-m1 and unknown scenarios return unsupported without fetching fallback
scenario A. Visible cards distinguish source kind from frozen-decision eligibility.
Source kind is unknown when source, method, coverage, value or coverage evidence
is missing; missing provenance never receives a verified-metadata label.
