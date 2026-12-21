# ADR 0001 · Preserve what was known at decision time

**Status** · Existing project rule, documented retrospectively. [Original planning changes](https://github.com/TusharSariya/advancedWeather/pull/45) established the rule in the [repository guidance](../../AGENTS.md) and [architecture](../architecture.md). This record does not approve the proposed replay implementation.

## Context

Someone decides whether to leave at 20:30. A forecast for 22:00 arrives at 20:40, although the model started running at 20:00. Using the new forecast when evaluating the original choice would give the backtest information that person never had.

## Decision

Keep the decision instant, source issue and release information, actual availability to the system and the time being predicted as distinct concepts. Retain snapshot identity and the selected versions. Replay a decision with only the information available then. An update creates a new decision. A later observation may label the outcome but cannot influence the earlier prediction.

## Alternatives considered in this record

- Keeping only the newest value for each target hour is cheap but discards the original forecast.
- Selecting solely by initialization time permits forecasts still processing at departure.
- Retaining versioned availability requires more metadata and storage. It allows the original advice to be audited and late data to be identified.

## Consequences and limits

We must preserve timing and revision metadata even when a provider restricts storing its payload. Some past decisions cannot be reconstructed faithfully. Mark these as incomplete or research reconstructions and explain why. A perfectly reproducible replay still needs an independent test of forecast skill.

[Issue 16](https://github.com/TusharSariya/advancedWeather/issues/16) proposes field names, tie-breaking and missing-time handling. [RFC 0001](../rfc/0001-replay.md) proposes how to compare scenarios. Both remain open. This decision selects no cloud provider, storage engine, collection schedule or spending limit.

## Revisit when

A provider changes its publication semantics, retention terms prevent audit or a new policy changes what counts as available. Preserve a late-arrival test in any successor and link this record when superseding it.
