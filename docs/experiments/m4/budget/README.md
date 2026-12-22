# M4 shared budget (#457)

Offline fixture evidence, 2026-12-22. No provider requests, retained provider
payloads, credentials, infrastructure or costs. Python standard-library SQLite.

Run from the repository root:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest m4.budget.test_budget -v
```

Six tests passed: four actual spawned processes competing for 2000 USD minor
units admit exactly one 1500-unit reservation; aggregate bytes stop at 2 GiB;
restart preserves outstanding allocations; repeats coalesce; unknown billing,
malformed integers, expired sessions and enlarged/reopened caps are rejected.
Audits contain hashed identifiers, never request URLs. Overshoots are recorded
as losses and permanently stop admission. Rejected responses retain reservations.

Unlike the M3 in-memory sequential gate, `m4.budget.Ledger(path)` serializes
reservations with SQLite BEGIN IMMEDIATE and FULL synchronous commits. All
workers must use the same persistent local file, backed up and retained for the
entire M4 campaign. There is no reset or automatic expiry/refund operation.
One product session persists across restarts, with at most 32 attempts, 256 MiB
and 180 wall-clock seconds; callers can choose smaller caps. Discovery and retry
attempts each need distinct reservation keys. Cached reuse needs no reservation.

Call `open_product(product)` then `reserve(product,key,bytes_limit,cost_minor)`.
The four keyword attestations `price_verified`, `permission_verified`,
`taxes_verified`, `conversion_verified` default false and must all be true.
Currency must explicitly agree with USD accounting. True means this caller owns
the reservation; False means an existing operation owns it and must never cause
another fetch. Reconcile only known final totals using `reconcile`; crashes and
unknown outcomes remain charged at their full reservation indefinitely.
`headroom()` exposes remaining bytes/minor units and stopped state; `audit()`
returns redacted accounting events. `reject_response(key)` stops admission
without refund for redirects, unexpected full responses or uncertain failures.

Limitations: this module performs no network operation and cannot itself enforce
stream size, redirect policy, socket deadlines, or verify external price/rights
attestations. The future controller must stop reads at the reserved size, disable
redirects, enforce the remaining session deadline, and invoke reject_response on
violations. USD is the explicit accounting denomination; other currencies fail
closed. No paid operation has been authorized or demonstrated. Wall-clock rollback
before session start fails closed; clock integrity and local-file integrity are
operator prerequisites. Deleting/replacing the file defeats persistence and is
outside the API. SQLite on shared network filesystems is not qualified. No live
source or forecast skill claim follows from these fixtures. Reconciliation is a
trusted operator/controller action, not evidence inferred from elapsed time.

Review hardening: production callers use `campaign_ledger()` at the fixed private
`~/.local/state/advancedWeather/m4-budget.sqlite` location, never a worktree path.
An explicit once-only `campaign_ledger(bootstrap=True)` initializes it with a
persistent marker. Missing, replaced, corrupt or incorrectly versioned/schema
files fail closed on reopening. The marker and inode check guard accidental
replacement, not a malicious local administrator. Direct `Ledger(path)` remains
the isolated fixture constructor. No campaign file was created in this work.
`remaining_seconds(product)` supplies the transport deadline bound and rejects
clock rollback before session start. `guard_response` checks status, length and
exact requested range before consumption; redirects, unknown length and malformed
or oversized responses latch the stop. Streaming enforcement remains necessary.
Updated verification: 15 tests passed under Python 3.15.2, including retained
unreconciled reservation reopen, deletion/replacement and rollback negatives.
