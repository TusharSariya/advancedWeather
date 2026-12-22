# Synthetic scenario replay

Supporting library for #296 and consumers #297–300. No panel, automatic activation,
network, timers or production entry point. All inputs are simulated; state fingerprints
are computed evidence, not observations, calibrated probabilities or forecast skill.
The exploratory grid and M1 trip example are not accepted base scenes.

Import `preset` from `fixtures.ts` and `Replay`, `validatePreset`, `stateHash` from
`replay.ts`. The seven named presets are `fog` (coastal fog), `front` (moving front),
`conflict` (conflicting scenarios), `delay` (route delay), `blocked` (terrain),
`receipt` (late receipt), and `outage`. Values are synthetic flags or nonnegative
numbers (front position index and delay minutes). These are minimal fault inputs,
not physical models or route computations. Seed is preserved metadata: the explicit
event list determines all behavior, with no pseudorandom generation.

Consumers must dynamically import this library only inside a DEV/test check and an
explicit user opt-in. Construct with `{mode:'development', enabled:true}` only after
that check, or `{mode:'test', enabled:true}` in tests. Production mode and disabled
sessions throw. These caller-supplied flags are a misuse guard, not a security
boundary. This folder intentionally has no discovery `index.ts` and contributes no
production UI or automatic behavior. Do not add a production activation path.

Version 1 accepts only `synthetic-m2`, the named preset IDs, uint32 seed, fixed cutoff,
`reset:'initial'` and a bounded ordered event list. Events carry distinct release,
actual availability and valid UTC times plus scenario, member and site identities.
Only allowlisted scalar writes are accepted. Unknown keys (including URLs and code),
other scenes, unsupported versions, invalid dates, duplicate IDs, out-of-order events,
and simultaneous writes to the same identity/valid-time/field fail validation.
`expected` asserts the event's declared value, not eligibility at cutoff. A complete
payload is validated and copied before constructing any state; failure cannot partially
apply it. Trusted local callers must supply plain data, not accessor-bearing objects.

The reference evening is Jan 9 2027 20:30 through Jan 10 01:00 in
America/St_Johns, stored as 00:00Z–04:30Z Jan 10. Frame 6 valid time is 01:30Z
(22:00 local). This virtual clock is a separate lab event clock; it never invents or
changes map valid time. Consumers should use the extension context's current selection
and original frame clock when integrating a demonstration. `step()` processes the
next timestamp group atomically; `advanceTo(UTC)` is monotonic and bounded. Cutoff
stays fixed: receipts/releases after it never enter historical evidence, even after
the event clock advances. Processed IDs still record excluded late events.
`reset()` returns the exact initial empty state, including clock and processed IDs.
Snapshots are detached. State keys retain scenario/member/site/valid-time/field.
`stateHash` returns canonical JSON, a semantic fingerprint rather than a digest.

From repository root:

```sh
npm ci --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/extensions/presets/replay.test.mjs
npm --prefix poc/map/web run build
git diff --check
```

Expected and actual: five test groups passed, comparing independent sessions for all
seven presets, event order/fingerprints, forward/reset replay and detached state.
Negative payload cases and production/disabled guards threw; two receipt events were
processed but only the eligible event appeared in historical evidence. Backward clock
movement threw. Build and diff whitespace check passed after dependency setup.
No CSV files or relative Markdown links are present. No browser test is claimed:
this supporting library has no UI and makes no map mutation. Consumer integration,
physical plausibility, real-source coverage and measured predictive skill remain
outside this fixture-only evidence.

Representative fixture contracts: delay moves from 0 to 15 minutes; front moves
from column 0 to column 1; late receipt arrives at 00:10Z. Temporal pairs retain
the same coastal scenario, member a, St John’s site and valid time. The conflict
pair instead compares members a and b at that same site/scenario/valid time.
The required mode is `trip` for delay/blocked and `weather` for other presets.
Each event field must match its preset name; mixed modes/fields and array-valued
identities are rejected. The fifth test verifies these exact contracts.
