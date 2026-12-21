# Parks availability review

Keep Parks Canada for manually verified access context. Prune its use as a weather forecast or automatic nighttime permission check. Checked 2026-12-21 for #92, with no provider payload collection. The four [route recommendations](dispositions.csv) preserve [routes.csv](routes.csv). Three external routes remain Keep for distinct purposes and the synthetic local record is Fallback for offline replay only.

## Future coverage

These are administrative statements, neither forecasts, nowcasts nor observations of access. There is no model initialization, ensemble member, forecast step or guaranteed lead time. Future usefulness extends only through an explicitly applicable schedule or notice interval. Publication cadence, scheduled issuance time and expected delivery lag are undocumented for all three HTML routes. Actual first complete receipt must be measured separately.

| Route | Future applicability and dated evidence | Recommendation and limits |
|---|---|---|
| Viewing, mutable HTML, anonymous | [Official viewing page](https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky) gives February 2018 designation and a 2025-03-10 modification date. No validity end or update interval. | Keep for candidate identification. Sandy Pond, Ochre Hill, Blue Hill and Visitor Centre are candidates only. Designation cannot authorize entry. Reconsider if locations are withdrawn. |
| Hours, mutable HTML, anonymous | [Official hours](https://parks.canada.ca/pn-np/nl/terranova/visit/heu-hou) retrieved through search after direct opening failed. The dated season spans May 21 to October 11, 2027 for day-use areas and lookouts. Visitor Centre has seasonal weekday and clock schedules, including daily 09:00–17:00 June 26–September 6, subject to change. Publication and revision dates were not established. | Keep for facility-specific schedule review. Café and some store details remain TBD or variable. Administration has year-round weekday hours, which say nothing about nighttime parking. No January opening promise follows from this page. Reconsider after winter-specific confirmation or a replacement schedule. |
| Bulletins, mutable HTML, anonymous | [Inspected bulletin](https://parks.canada.ca/pn-np/nl/terranova/info/bul/4a528f4a-7b3f-4a9e-bfca-7228062555be) issued 2026-10-07 ends 2027-01-31. It describes shared visitor/harvester access in Zone 1 from 2026-10-13 and prohibition of hunting in Zone 2. Its footer says 2018-09-10, conflicting with issue text. | Keep for scoped restrictions. A hunting prohibition is not a visitor closure. Preserve both date claims and confirm facility applicability. No guaranteed notice completeness. Reconsider if authoritative structured notices become available. |
| Local record, synthetic A, local | [Fixture](fixture.json) has invented receipt and applicability times. No provider delivery cadence or horizon. | Fallback for testing retained evidence. It establishes no live access. Reconsider real replay only after authorized evidence retention and verified facility mapping. |

The [information page](https://parks.canada.ca/pn-np/nl/terranova/info) is discovery context, not another independent source. The [catalogue documentation](https://data-apca.opendata.arcgis.com/api/search/definition/) returned no readable text on this review. Defer a catalogue/API route for closure automation until a facility-hours collection and history contract are documented. Neither supporting link adds a route to the preserved comparison.

## Past coverage and capture

No historical forecast vintages exist in this comparison. The 2018 designation is a historical fact, not evidence that an archived page was available on every intervening date. The dates above are the earliest and latest explicit dates relevant to the inspected statements, not archive bounds. Earliest retained edition, latest complete snapshot, retention duration, missing notices and revision history are unknown. Current pages can replace earlier seasons or notices. No immutable edition identifiers or documented historical backfill endpoint were established.

To attempt backfill, start from the exact hours/viewing URL or bulletin UUID above and the official information page, then seek dated retained evidence or confirmation from the park. This is manual investigation, not a guaranteed archive retrieval method. Reconstructing an old schedule from today's page cannot establish its original delivery. Without contemporaneous receipt evidence strict replay abstains.

Use HTML and manual interpretation with the existing local JSON sidecar and Python standard-library reader in [recipes.py](recipes.py). No dedicated closure SDK was verified. Record URL, title, issue date when evidenced, raw date wording, local revision/content identity, actual first complete receipt, facility identifier, interpreted validity interval and interpretation provenance. Preserve revisions without overwriting earlier records. Use America/St_Johns for local schedule conversion and UTC for joins. Model members are inapplicable. A schedule for one building cannot be assigned to nearby parking or either comparison site.

Public reading supplies no verified paid or registered tier. Total review, storage and transfer costs remain unknown under the [existing dry estimates and rights caveats](README.md#cost-and-rights). Confirm retention and redistribution rights before capturing real pages. No spending or live adapter validation occurred.

## Synthetic cutoff and handoff

At 2027-01-10 00:00 UTC, target 02:00 UTC, the St. John’s and Whitbourne comparison uses the same time window. Terra Nova statements cannot be applied to either coordinate merely by proximity. The proof queries both site identities and returns unknown. Its invented Synthetic Pond closure is a separate demonstration, not a real location assertion.

[proof.py](proof.py) exercises the retained closure received at 23:00, valid 01:00–03:00, which excludes Synthetic Pond. A revised closure first received at 00:10 cannot change the earlier result. Removing receipt excludes the record from replay. Expiry before 02:00, the wrong facility, or designation alone returns unknown. No freshness interval is invented for mutable pages and an old unconfirmed schedule cannot establish current permission.

Handoff to #32 and #50 is manual facility review plus abstention on unknown access. Pursue automation only with a documented facility mapping, complete notice coverage, version history and rights. Forward planning can use published 2027 seasonal intervals, but this source provides no fixed forecast horizon and does not confirm the January example night.
