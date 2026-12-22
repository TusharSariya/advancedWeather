# Offline forecast bundle (#391)

On 2026-12-22, the locally retained #370 real HRDPS package was copied to a
private temporary directory, selected with #389 at its complete receipt UTC,
exported, and restored into a second clean directory. The original store was
read only. The six objects totalled **854,659 bytes**. All eight site/time values,
all object bytes, package ID, creation timestamp, source timestamps, attribution,
terms documents, terms hashes and provenance were identical after restoration.
The restored selection referenced the same run and four frame hashes.

The manifest grants retention and has `expires_at: null`: no scheduled deletion
date is imposed by this retained permission record. This is reconciliation with
the capture's retained terms evidence, not a fresh legal review. The minimal
forecast derivative comprises four decoded frame JSON objects; the remaining two
objects retain reviewed source terms. The bundle preserves all six, avoiding loss
of the evidence required to interpret the derivative. No raw forecast download
or new provider request is performed. Bundle index overhead is additional to the
854,659 retained object bytes. Local storage is temporary for this verification.
Requests: 0. Provider cost: $0. No accuracy or calibration claim follows.

Run from a clean checkout with Python 3 (standard library only):

```sh
python3 -B -m unittest poc.map.server.m3.bundle.test_bundle -v
python3 -B -m poc.map.server.m3.bundle
```

The second command requires the original permitted capture in
`~/.advancedWeather/m3`. It first copies that directory outside Git, and refuses
ambiguous real capture selection. Python socket creation is disabled before
opening the copy. The verification creates and removes its temporary export and
restore directories. It prints only aggregate counts. Real payloads stay private.
A checkout alone can run synthetic failure tests; it cannot manufacture the real
capture if that private input is missing.

For reusable exports, call `export_bundle(store, package_id, destination)` using
`CutoffStore(store).freeze(decision_utc, revision, identity_without_revision)`'s
selected package ID. Store the returned decision UTC, revision and selector with
the private operational handoff. Restore with `restore_bundle(path, clean_store)`
and freeze the same inputs in that clean store. This reproduces the selected
record; it does not preserve excluded alternative candidates or claim the bundle
contains the complete historical catalogue.

Format version 1 stores the exact receipt and SHA-256 named relative objects.
Restoration validates the receipt ID, every size and hash, retention permission,
expiry, safe object names and paths before inserting the original receipt.
It refuses symlinks, missing objects, changed hashes, unsafe names, expired or
absent permission and conflicting immutable identities. There is no remote
repair. Hash checks detect corruption, not malicious replacement of an entire
bundle by an untrusted party; obtain bundles through a trusted private channel.
Synthetic tests cover roundtrip, idempotent restore and those failure classes.
The real replay passed with the current retained input; future rights changes or
missing private inputs can block replay. The socket guard covers this Python
process, not an operating-system network namespace.
