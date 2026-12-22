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

The four local examples are invented fog, 90 minus a synthetic 55-degree Jupiter
zenith distance, verification of this file's four-record array, and unknown site
access. The fixed illustrative timestamps are fixture provenance, not real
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
