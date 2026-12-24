# Decision records

Use a Discussion to compare options while the question is open. When a choice changes a shared interface, scientific assumption, cost commitment or publishing rule, capture it in a numbered Markdown record through a pull request. Link the evidence and affected issues in both directions.

No implementation stack has been selected. The [architecture](../architecture.md) is a proposal. Current questions are linked from the [roadmap](../roadmap.md).

## Index

| Record | Scope | Status |
|---|---|---|
| [0001 · Preserve what was known at decision time](0001-forecast-availability.md) | Historical replay and leakage prevention | Established project rule, documented retrospectively |

| [0002 · Verify faithful provider data display](0002-provider-fidelity.md) | Provider capture, rendering and offline release evidence | Accepted December 22, 2026 |
| [0003 · Dual-layer archive retention and live/historical tier separation](0003-archive-retention.md) | Append-only private archive, WN3 `-2w → +15d` guardrails, open-data licences and offline-first auto-sync | Proposed December 24, 2026 under #902 |
| [0004 · Score backfilled forecasts as a labelled research reconstruction](0004-research-reconstruction-backtest.md) | Assumed availability delays, scored hours and reconstruction-only backtest | Proposed December 24, 2026 under #947 |

[Planning guide](../planning.md) · [Open technical proposal](../rfc/0001-replay.md)

## Record template

Save as `NNNN-short-name.md`.

- **Title and date** — What was decided and when?
- **Status** — Proposed, accepted or superseded. Link a successor if applicable.
- **Context** — Which user decision or constraint motivates the choice?
- **Options** — Compare alternatives under the same accuracy, latency, cost and privacy criteria.
- **Decision** — State the choice, evidence, unresolved risks and consequences.
- **Review trigger** — Which measurement or change would reopen it?
