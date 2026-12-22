# Map-first design study

22 December 2026 · baseline `af263b0463b9984b3439d235f6bf44a699c5e48a`

This approved design direction starts on Map, with one default forecast model and explicit per-variable overrides. Map, Compare and Trip share town, time and layers. A blank sample remains missing; changing a model must not silently substitute another source. This is a disposable design prototype, not application implementation or evidence that every workflow passes review.

Keep date, Newfoundland time, UTC equivalent, units and model visible. Use one continuous colour field, paired wind vectors where available, and sparse labels for other quantities. Preserve overrides when the default changes. Compare the same towns at the same hours. Trip is an illustrative observing window, without an access or travel recommendation. Other imagery, terrain, lighting and sky views keep their own dated evidence.

[The 92-view register](views.md) records proposed groups and rationale. These are existing panel identities, not the source-inventory count. [Seven shared workflows](workflows.md) define review scope. [Browser findings](findings.md) describe observed results and limitations. [All 99 recommendations](decisions.md) map the results to the registered views and workflows. Screenshots and local records remain excluded.

## Run locally

The implemented forecast UI now runs in the [main application](../../../poc/map/README.md). Use `python3 poc/map/run.py` from the repository root. `/avalon` opens the map and `/explorer?offline=1` opens existing source panels. The runtime and migrated tests are in `poc/map/server/avalon`.

This directory preserves the design study notes. The historical limits and commands in individual notes describe their original prototype milestones. No forecast data or private basemap files are bundled.
