# Avalon point evidence navigation replay

Refs #810. On master at `9101c02`, the unchanged Direction panel, Directional replay and Sky view suites each reached Point evidence on the third Tab from the open More menu. They expected Sky positions. Member replay reported one page error when the point inspector tried to listen on the opener that member mode had removed.

More now follows the same order in Map, Compare and Trip. Jupiter example and Explorer precede Sky positions on the third Tab. Point evidence follows on the fourth Tab, then Member replay on the fifth. The point inspector mounts when its dialog and opener are both present.

## Offline verification

From the repository root, use an existing disposable [point-evidence pack](../README.md#offline-rerun), the permitted retained cache and locally installed dependencies. Set `point_pack` to the pack directory and `playwright_module` to the absolute path of the installed Playwright Core `index.mjs`.

```sh
AVALON_POINT_EVIDENCE_DIR="$point_pack" PYTHONPATH=poc/map/server:. \
  uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m uvicorn poc.map.server.app:create_app --factory --host 127.0.0.1 --port 49810
```

Run the browser suites in a second terminal with the same Playwright path.

```sh
BASE_URL=http://127.0.0.1:49810 \
  AVALON_TEST_URL=http://127.0.0.1:49810 \
  AVALON_POINT_TEST_URL=http://127.0.0.1:49810 \
  PLAYWRIGHT_MODULE="$playwright_module" \
  DIRECTION_RETAINED=1 EXPECT_RETAINED_MOON=1 AVALON_RETAINED_MEMBER_CHECK=1 \
  node --test --test-concurrency=1 poc/map/server/avalon/test_{direction_panel,directional_replay,sky_view,member_replay,point_inspector_browser}.mjs
git diff --check
```

| Suite | Desktop and phone results |
| --- | --- |
| Direction panel | Third Tab reached Sky and Enter opened it. Forecast selection and time were preserved, and January cloud context was withheld. The retained HRDPS context passed. |
| Directional replay | The simulated cloud bank, masked cell and late receipt cases replayed. The retained HRDPS cell trace passed separately. Trip replay preserved the device selection locally. |
| Sky view | The retained Moon case passed. The January display cleared for the December request without an exact sample. |
| Member replay | Zero page errors. Retained member profiles and the separately simulated gap cases passed. |
| Point inspector | Enter opened the dialog and Escape restored More focus. The retained fine terrain values cleared after crop exit and the retained C13 value cleared when the cutoff preceded receipt. The simulated device selection sent no coordinates. Evidence requests used fixed loopback resource IDs, with 26 requests at 1280 px and 25 at 390 px. |

An additional Chrome check at viewport widths of 1280 and 320 CSS pixels verified all five link boxes were vertically disjoint and each centre hit its own link in Map, Compare and Trip. The check tabbed through all five links, opened Point evidence with Enter, and restored More focus with Escape. The browser runs recorded zero external requests. Two suites timed out in the first parallel run and passed with serial execution.

## Handoff

Rebase #776 onto the header and point mount change before integration, keep its Sky work in the Sky panel, and rerun these navigation checks for #751. The replay used the existing disposable pack and its original validity and expiry limits. It checks local retained records and simulated failure cases on Chrome. It establishes no field observations or forecast skill.
