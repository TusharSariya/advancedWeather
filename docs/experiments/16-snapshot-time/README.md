# Forecast snapshot time contract

Proposed research result for [#16](https://github.com/TusharSariya/advancedWeather/issues/16), supporting #2 and #17. Synthetic fixtures only. The established constraint is [ADR 0001](../../decisions/0001-forecast-availability.md). Policy details below remain proposals for [RFC 0001](../../rfc/0001-replay.md).

A replay must preserve the data available when the observer asked. A later correction creates a new decision. Source timestamps, receipt evidence and forecast validity answer different questions.

## Typed logical schema

This is a storage independent specification. Required fields must be present even when their value has an explicit unknown state. Adapters must validate these types before selection.

| Record or field | Type and constraint |
|---|---|
| `schema_version`, `policy_version` | Positive integer and immutable policy identifier |
| `snapshot_id` | Unique immutable string for one normalized version and its metadata |
| `kind` | Enum `forecast`, `observation` |
| `provider`, `product`, `product_version` | Nonempty strings, provider namespace included |
| `grid` | Object with grid identifier, horizontal CRS, vertical datum, spatial footprint and height convention. Each unavailable value carries an explicit state |
| `run` | Provider run identifier and initialization TimeEvidence |
| `member` | Provider member string or explicit `deterministic`. Never join members across providers by number |
| `variable`, `units` | Versioned variable identifier and declared unit string |
| `valid` | Tagged instant or half-open interval with UTC start and end. End must exceed start |
| `issued`, `published`, `received` | TimeEvidence for issue, public release and first successful complete receipt respectively |
| `revision` | Nonnegative integer derived from an evidenced provider revision order. Unknown order must remain unresolved |
| `content_id` | Immutable identifier for the exact retained payload or permitted representation |
| `checksum` | Algorithm, digest and byte representation description, or explicit unavailable state. Does not establish authenticity |
| `flags` | List of quality codes, including partial, corrupt, publication unavailable or clock conflict |
| `rights` | Licence reference, retrieval date, permitted uses and redistribution status |
| `retention` | Permitted payload retention deadline or documented indefinite/unknown state, and metadata retention rule |
| `receipt_event` | Immutable event identifier, recorded UTC instant and snapshot reference. Repeated fetches append events and preserve original receipt |
| `decision` | ID, cutoff UTC, requested slots, policy version, selected IDs, exclusions, evidence mode, manifest identifier and software revision |

TimeEvidence is a tagged union. `known` requires `utc`, original text, original time scale, supplied offset, named zone if applicable, conversion method/version and evidence reference. `missing` means the expected field was absent in the supplied source. `unknown` means its meaning or value could not be established. These states cannot be encoded as zero, empty strings or guessed timestamps. Original time scales other than UTC require an evidenced conversion before eligibility. A normalized timestamp alone cannot reconstruct an ambiguous source time.

Each slot is an exact tuple of provider, product/version, grid, run, member, variable, units and valid interval. Revision selection happens within a slot. Consumers explicitly choose a complete run and required slots before combining trajectories. This ticket supplies no rule for mixing runs, filling missing members or interpolating validity.

## Proposed selection rule

1. Freeze the input manifest known at the decision cutoff. Append new receipt events without changing prior manifests. Later metadata corrections become new records. Exclusions in a saved decision cover only records known then.
2. Require complete, usable payload evidence and known first receipt at or before the cutoff. Unknown receipt evidence cannot support operational replay. Publication alone can support a separately labelled provider-public reconstruction if its timing is evidenced. It cannot establish what our system possessed.
3. Require issue no later than receipt. When publication is known require issue ≤ publication ≤ receipt. Quarantine conflicts without adjusting clocks. Equality is eligible. Unknown issue, malformed instants, partial payloads and unresolved original time scales also require exclusion.
4. Missing or unknown publication may be accepted when complete receipt and issue are evidenced. Preserve a publication quality flag. Publication is supplementary evidence for operational replay.
5. Deduplicate identical revision/content pairs within each slot. Preserve all receipt events. Use the lexicographically smallest immutable record ID as canonical for a manifest. A revision associated with different content makes the slot unresolved until reviewed.
6. Select the highest evidenced revision among eligible records in each requested slot. A late older revision cannot replace a newer one. Exclude other eligible versions as superseded. Unknown revision order or incomparable versions require an unresolved result.
7. Return selected IDs, canonical duplicate links, exclusion codes, missing slots and the immutable manifest. A later observation can label the outcome in a separate evaluation record and cannot enter forecast selection.

Pseudocode follows this order.

```text
manifest = freeze(records known by cutoff, policy, requested slots)
for slot in requested slots:
    candidates = validate_and_filter(manifest[slot], cutoff)
    candidates = canonicalize_exact_duplicates(candidates)
    if conflicting_revision_content(candidates): return unresolved_slot
    selected = greatest_evidenced_revision(candidates)
    record selected ID and all exclusion reasons
persist manifest and selection together
```

Saving the manifest also handles a later record whose first receipt remains unknown. Replaying an old manifest must not discover that record retroactively. A retrospective scan without a saved manifest can recover known receipt eligibility, but cannot prove the historical set of exclusions for unknown receipts.

Alternative policies include rejecting every missing publication time, selecting solely by public release, and selecting by initialization. Strict publication requirements discard demonstrably received records. Public release supports a research reconstruction with different evidence. Initialization alone permits unfinished forecasts. The proposed operational policy uses successful receipt as its availability boundary.

## Examples and expected results

[examples.json](examples.json) contains a compact fixture for one fictional provider/product/grid/run/member/variable slot valid at 2027-01-10 02:00 UTC. O is a later observation for that valid instant. These records exercise the selection fields and deliberately omit the descriptive schema fields above. They are test vectors rather than complete ingestion records.

| Record | Issue UTC | Published UTC | First receipt UTC | Revision |
|---|---|---|---|---|
| A | Jan 9 23:00 | Jan 9 23:45 | Jan 9 23:50 | 1 |
| B | Jan 9 23:00 | Jan 9 23:55 | Jan 10 00:10 | 2 |
| O | Jan 10 02:05 | Jan 10 02:06 | Jan 10 02:10 | Outcome only |

| Decision or case | Expected selection and explanation |
|---|---|
| Jan 10 00:00 UTC | A. B has not arrived |
| Jan 10 00:10 UTC | B. A superseded, equality eligible |
| Replay 00:00 after B arrives | A with identical historical exclusions |
| Jan 10 03:00 UTC | B. O excluded as outcome only |
| Duplicate A | A, canonical duplicate link preserved |
| Unknown first receipt only | No selection, `unknown_receipt` |
| Issue after receipt | No selection, `clock_conflict` |
| Missing publication with evidenced receipt | A, publication state retained |
| Same revision with differing payload IDs | No selection, `revision_conflict` |

Joins use UTC. Display uses `America/St_Johns`. January 9 2027 at 20:30 corresponds to January 10 00:00 UTC. November 7 2027 at 01:30 repeats, yielding 04:00 UTC with fold 0 and 05:00 UTC with fold 1. Reject that wall time without offset or fold. March 14 2027 at 02:30 does not exist in this zone and must be rejected without a silent shift. The executable checks use the installed IANA zone database and validate local times by round trip through UTC. Future timezone law changes require rerunning and recording the zone database version.

## Reproduce and review

From the repository root run the following command with Python 3.9+ and installed IANA timezone data.

```sh
python3 -B docs/experiments/16-snapshot-time/proof.py
```

[proof.py](proof.py) is a small executable specification of the selection kernel and the time conversion tests. It is intentionally scoped to one already validated slot and an immutable input manifest. It does not implement ingestion, schema validation, run readiness, persistence, rights enforcement or provider-public reconstruction. It rejects neither unknown issue fields nor incomplete records itself because those belong to the stated validation precondition.

The assertions check both decision times, replay stability, equality, later outcome exclusion, duplicate identity, unknown receipt, clock conflict, missing publication, conflicting revisions, input order independence and both daylight-saving edges. Failure exits nonzero. Expected output starts with `PASS` and then prints the deterministic replay results.

## Handoff and open questions

#2 should preserve immutable manifests and record IDs, including exclusions and the exact policy version. #17 should keep late observations in the evaluation role and preserve missing visibility values. Provider adapters must supply evidence for revision ordering, complete receipt, original time scale and allowed retention. Providers with absent history may support only an explicitly labelled reconstruction.

RFC review is needed for the proposed missing-publication policy, slot-wide quarantine of revision conflicts, evidence required to order revisions and how long receipt metadata may be retained. The existing ADR establishes the cutoff principle but does not settle these details. No shared document has been changed by this investigation.

No real provider ingestion or weather skill was validated. Source timing and zone behavior require adapter and environment validation before deployment. No database or cloud service is selected. The work uses synthetic local inputs with zero cloud requests and zero spend.

Verification on 21 December 2026 UTC passed the executable proof and all seven repository preflight tests. `git diff --check` passed. The proof refuses optimized Python execution so assertions cannot silently disappear. Local Markdown targets were checked. No CSV files were added or changed.
