# Map-first design study

22 December 2026 · baseline `af263b0463b9984b3439d235f6bf44a699c5e48a`

This approved design direction starts on Map, with one default forecast model and explicit per-variable overrides. Map, Compare and Trip share town, time and layers. A blank sample remains missing; changing a model must not silently substitute another source. This is a disposable design prototype, not application implementation or evidence that every workflow passes review.

Keep date, Newfoundland time, UTC equivalent, units and model visible. Use one continuous colour field, paired wind vectors where available, and sparse labels for other quantities. Preserve overrides when the default changes. Compare the same towns at the same hours. Trip is an illustrative observing window, without an access or travel recommendation. Other imagery, terrain, lighting and sky views keep their own dated evidence.

[The 92-view register](views.md) records proposed groups and rationale. These are existing panel identities, not the source-inventory count. [Seven shared workflows](workflows.md) define review scope. [Browser findings](findings.md) describe observed results and limitations. [All 99 recommendations](decisions.md) map the results to the registered views and workflows. Screenshots and local records remain excluded.

## Run locally

From this directory:

```sh
python3 -B prototype/server.py
```

Open `http://127.0.0.1:8779/?variant=A`. Compare and Trip are available in the navigation. All features opens the portable searchable register. To avoid an occupied port, use `--port 8789`. The server uses Python's standard library only.

An existing local replay on port 8767 can supply the December 22 initialization and four native hours. Use `--replay-port PORT` for another local replay. No database or forecast values are bundled. The adapter discovers the HRDPS package and receipt cutoff from the local catalogue; it never downloads provider data or opens a database. It reads only fixed extension routes, disables proxies and redirects, and binds only to loopback. Host checks require browsing with `127.0.0.1`, not `localhost`.

Without compatible replay records, the design remains navigable and explicitly shows unavailable samples. Expired or unsupported records remain gaps. Only Map's subset of cloud, wind, humidity and temperature is wired; precipitation is an explicit gap. B01 adds a retained Map background and Satellite controls with explicit sample availability. Search for arbitrary locations, playback, persistence and production integration are not implemented. Reload resets the prototype. No synthetic forecast values substitute for missing records.

The existing application is unchanged. Use its own startup instructions and the local replay's `/?offline=1&forecast=1` route for comparison. Neither this package nor the feature register authorizes new work, spending, publication of local data, deployment or closure of data requirements.

B01 adds retained Avalon backgrounds and cloud opacity. See [background sources and limitations](prototype/BASEMAPS.md).

The [weather display controls](prototype/DISPLAY.md) separate model selection from wind arrows, numbers and scalar shading.
