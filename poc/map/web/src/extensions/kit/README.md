# Evidence kit

Display → Evidence guide is registered in the real extension shell. All gallery
values are illustrative. Verified metadata describes the local gallery structure,
not source coverage, observations or forecast skill. The active clock comes from
`context.subscribe`; unavailable frames never retain a valid time in this panel.

Import helpers from `extensions/kit/primitives` (avoids registration side effects):

```ts
import { panel, statusRow, disclosure, legend } from '../kit/primitives';
const view = panel('Cloud evidence', 'Synthetic fixture only');
view.append(statusRow('simulated', 'Cloud amount', 0));
view.append(statusRow('unknown', 'Missing estimate', null));
view.append(disclosure('Legend', legend([
  { state: 'simulated', text: 'Invented input; not an observation.' },
])));
host.append(view);
```

`panel(title, description)` returns a named section with h2. `statusRow(state,
label, value)` renders a badge, label and value; null has explicit unknown text,
and zero remains zero. Callers must supply null for missing data, not substitute
zero. `evidenceBadge(state)` and `evidenceLabels` expose the seven stable labels.
`disclosure(title, content)` uses native details/summary keyboard behavior.
`legend(entries)` uses a semantic list. `textElement(tag, text, className)` uses
textContent, never HTML interpretation. Helpers own no listeners. Return any
subscription disposer from the consuming panel's mount.

Classes: `kit-panel`, `kit-muted`, `kit-time`, `kit-warning`, `kit-status`,
`kit-badge`, `kit-disclosure`, `kit-legend`, and `kit-control` for native controls.
`data-evidence` values are simulated, computed, verified, unknown, loading, stale,
failed. Each badge has visible text and a distinct border pattern. No animation.
Tokens inherited inside the shell: `--kit-surface`, `--kit-raised`, `--kit-text`,
`--kit-muted`, `--kit-border`, `--kit-focus`, `--kit-space`, `--kit-radius`.
The layout extension may override `--kit-shell-top` and `--kit-shell-height`;
only those placement declarations need !important to supersede bridge inline
styles. No sibling map, timeline or controls selectors are changed.

From the repository root:

```sh
npm ci --prefix poc/map/web
npm --prefix poc/map/web run build
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/kit/playwright.config.ts
git diff --check
```

Results: build passed; three real-shell Chrome tests passed at 320, 375 and 1280
CSS pixels, height 900. Tests block external requests, open `?offline=1`, inspect
all seven states and distinct zero/unknown text, exercise forced colors, reduced
motion, a long warning, keyboard disclosure activation and visible focus, verify
navigation does not overlap either town marker, Fit/zoom or timeline, and close/reopen the gallery.
No horizontal document overflow. Negative case: absent local API produces an
unavailable active-time message while the gallery remains usable (Vite logs a
local proxy connection refusal). The initial test config used an incorrect cwd;
this was corrected before the passing run. No CSV files or relative links.

Limits: synthetic UI evidence only. No live provider, calibration, screen-reader
session or claim of complete accessibility conformance. Current automated clock
coverage exercises the unavailable state, not a successful server frame. Narrow
screens deliberately scroll the gallery within a bounded panel. Layout placement
is a baseline for the subsequent layout module, not a full responsive redesign.
