# Computed Jupiter adapter

Import `createTrackAdapter`, `TargetRecord`, and `TrackResult` from this directory.
Use the shared `Selection` and `LatestRequest` from `../api`: clear previous angles
before loading, render unavailable distinctly from request errors, and dispose
LatestRequest on panel close. No requests or duplicate panel run on activation.
Pass `context.getSelection()`; never invent a second clock. The adapter passes the
AbortSignal through fetch and preserves the full selection envelope. Default target
is Jupiter only when no target is selected. Unsupported pins receive no sample.

The registered server GET `/api/extensions/v1/track/sample` accepts `site`,
`validUTC`, and optional `target=jupiter`. Result is `{status, reason, record}`.
Exact UTC instants only; 01:15Z returns unavailable, never 01:30Z. Frame 6 at
01:30Z is 22:00 in America/St_Johns. Display angles in degrees. AIRLESS altitude
is not terrain clearance or atmospheric seeing. Release and historical availability
remain unknown (`null`); receipt time must not be treated as either. Cutoff is
preserved in the client envelope but this computed reference is not an as-issued
forecast and makes no historical availability claim.

Consumers #276–279 and #284 may use the typed record directly. For deterministic
fixtures obtain records with the server's `lookup(site, validUTC)` helper; the retained
source contains both sites and 11 samples each. No synthetic angles are included.
See the server README for evidence and reproduction.
