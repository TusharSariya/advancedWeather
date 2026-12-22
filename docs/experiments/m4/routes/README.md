# Routes and access (#472)

2026-12-22 offline experiment. The interactive Routes and access panel compares home, leave now and wait against one return deadline, with departure, setup, complete exit and return times displayed in America/St_Johns. UTC arithmetic starts at the M3 reference, December 22 at 21:30 NST. Durations and gate cases are explicitly fictional. Real access remains unknown.

Retained dated evidence is reused from [access research](../../32-access-evidence/README.md) and [trip comparison](../../33-trip-options/README.md), the inputs for parent #10. Their historical audit dates are unchanged. Building hours, year-round grounds and stargazing designation cannot establish nighttime gate, parking or road permission. No actual sailing, traffic estimate, camera frame or route was retrieved. No provider onboarding occurs.

Compared with the earlier offline scripts, this adds a discoverable interactive panel and shared deadline control. Gate closure before complete exit makes both away options ineligible; missing, stale and malformed evidence yield unknown, including home rather than assuming permission. An impossible deadline excludes all three options. Setup, observation and packing durations are visible assumptions. This does not calculate weather skill or continuous travel safety.

Reproduce from repository root:

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
PYTHONPATH=poc/map/server python3 -B -m unittest m4.routes.test_routes -v
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49578
# Separate terminal, installed Chrome:
node poc/map/e2e/m4/routes/check.mjs
```

Three unit checks pass; production TypeScript/Vite build passes with the existing bundle warning. Browser check exercises 320/1280 widths, missing evidence and gate exclusion. The browser opens `/?offline=1`; external requests are blocked and zero external attempts are asserted across startup and route interaction. Python 3.14.3, Node 26.5.0, locked frontend dependencies. No remote bytes, credentials, private coordinates, camera frames, cloud operations or campaign writes. Cost $0. Only source code and synthetic tests are retained indefinitely in Git.

## Open gaps

This offline delivery leaves real source captures and visit-specific permission unverified. No acquisition was performed in this work package. The new component does not claim to satisfy real capture acceptance. #458 Cache is not instantiated: there are no provider payloads or qualifying complete-receipt records to cache, and inventing meteorological initialization/validity keys for static documentation would misrepresent provenance. Repeated local comparison is deterministic and never fetches a provider. Cache reuse for future qualified route payloads remains unverified. Provider release and complete receipt are null, never inferred from the audit date. Ferry cutoffs, parking capacity and traffic routing remain unknown. No new official documentation retrieval was needed for these preserved audit statements.

The panel now includes concrete retained #32 examples: Cape Spear grounds open year-round, with 2027 building hours explicitly separated from unverified gate hours, night parking and winter surface; and Sandy Pond stargazing designation with unresolved endpoint, gate, walk and telescope permissions. Both remain UNKNOWN_ACCESS. Their source modification dates (2026-11-19 and 2025-03-10 respectively) and 2026-12-21 audit date are displayed separately. These are retained documentation facts, not current access observations.

## Selected trip date and retained access reference

The comparison now follows the selected provider hour. All three fictional options
share that departure basis and return deadline. The retained Parks Canada reference
from #32 is shown with its original checked and modified dates, local visit date,
listed building season and unresolved gate/parking/exit permission. Dates inside
the listed season remain unknown for actual access. Exact receipt and historical
availability are unknown, so this reference cannot authorize a past departure.

Four route tests pass, including summer/winter boundaries, offset rejection,
gate exclusion and the common deadline. The build and Chrome checks at 320 and
1280 pixels pass for provider-hour changes, keyboard comparison, layout and zero
external requests. Run the existing routes check with BASE_URL and the standard
local server. No provider requests or spending occurred.

Keep #472 open for missing actual route, sailing, camera and dated access captures.
#474 and #475 own combined navigation and release evidence.
