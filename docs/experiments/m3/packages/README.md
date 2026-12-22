# Offline package store (#366)

Synthetic evidence recorded 2026-12-22. Python 3.15.2, standard-library SQLite.
No external requests, downloaded bytes or spend ($0). No forecast skill claim.

Run from repository root:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m3/packages -v
```

Eight tests pass: two revisions sharing a filename reopen with their original
bytes under denied sockets; repeated import deduplicates; restart preserves the
complete receipt; three competing processes call the producer exactly once;
corruption and expired retention fail closed; interrupted staging publishes no
catalogue entry; deletion leaves the other revision readable. Shared objects survive deletion until
the final reference is removed; expiry purge preserves indefinite packages and
unrelated files. A concurrent reader completes before deletion unlinks its bytes.

## Consumer API

Import `PackageStore, PackageError` from `m3.packages`. Construct with a persistent
local directory outside any git checkout. `put(identity, manifest, files)` accepts
JSON metadata and a mapping of logical filenames to bytes. Identity requires
provider, run, leads (nonempty list of nonnegative numbers), field, level, member, grid and revision. Additional
identity keys are significant. Manifest requires
`rights: {retention_permitted: true}`; `expires_at` is an optional timezone-aware
ISO timestamp. Absent/null expiry means indefinite permitted derived retention.
Raw files are optional and never needed to reopen a derived crop.

`get(id)` returns the immutable receipt plus `files` bytes; receipt fields include
id, identity, manifest, objects (filename to SHA-256 and size), created_at.
`catalogue()` inspects receipt metadata without opening bytes. `delete(id)` removes
that entry and its unshared objects, returning whether it existed.
`purge_expired()` removes expired entries and unshared objects, returning the count.
Both serialize with producers and scan current references before unlinking.
Unrelated files are untouched; physical unlink is not secure erasure.
`get_or_create(identity, factory)` returns the same structure. The zero-argument
factory returns `(manifest, files)` and is skipped on persistent hits. A corrupt
or expired hit raises instead of falling back or silently replacing it.

SQLite BEGIN IMMEDIATE serializes producers across processes (240-second lock
wait). Factory work holds the writer lock for the entire store: callers should
bound factory runtime and must not recursively write this store. Hash-verified
files are staged, flushed, renamed and directory-flushed before the transaction
publishes the receipt. Failed publication can leave unreferenced immutable files;
these are never automatically opened. Receipt integrity and binding to the catalogue ID and identity are verified on open.
Swapping another valid receipt into a row fails closed; empty identities are rejected.

## Limits

These fixtures do not establish provider rights, real GRIB coverage, real field
validation, calibration or power-loss behavior on every filesystem. Local trusted
storage is assumed; this is integrity checking, not an authenticated security
boundary. No remote/network filesystem support is claimed. Expiry prevents reads;
crash-orphan garbage collection remains unimplemented.
Source availability and scientific schema validation belong to upstream consumers.
