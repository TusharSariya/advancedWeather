# Local scene server (#252)

Read-only FastAPI/Uvicorn service for the [synthetic scene](../scene/README.md).
No provider, database, credentials or cloud calls. The CLI binds only to
`127.0.0.1:8000`. Setup and the pinned lock are verified with Python 3.14. Use Python 3.14 for these commands.

From the repository root:

```sh
python3.14 -m venv poc/map/server/.venv
poc/map/server/.venv/bin/python -m pip install -r poc/map/server/requirements.lock
python3.14 -B poc/map/scene/generate.py poc/map/scene/output
poc/map/server/.venv/bin/python -B -m poc.map.server.app --scene-dir poc/map/scene/output
```

Dependency setup requires the package index, or a previously populated wheelhouse:
`pip download -r poc/map/server/requirements.lock -d /tmp/weather-wheels` on an
online machine with the same Python/platform, then install offline with
`pip install --no-index --find-links /tmp/weather-wheels -r poc/map/server/requirements.lock`.
The lock pins runtime and test dependencies. No network is used by the server or tests.

`WEATHER_SCENE_DIR` also configures the scene directory; `--scene-dir` takes
precedence. The default is `poc/map/scene/output`. Generation is an explicit
setup step and never runs during a request. The server compares the loaded
manifest to [the frozen v1 example](../scene/manifest.example.json), including
canonical URLs, then validates the requested frame's size, channels and digest.
The manifest response preserves the file's exact bytes. It does not eagerly read
all frames: a missing frame is reported when that frame URL is requested.

When present, `poc/map/web/dist/index.html` is served at `/`, and existing build
assets at their same-origin paths. Missing paths return JSON 404, never an HTML
fallback. `--api-only` disables static serving. For tests, `create_app(scene_dir,
api_only=True)` avoids a build; `web_dir=` permits a local stub build.

## Wire contract and smoke

```sh
curl --fail http://127.0.0.1:8000/api/v1/scenes/newfoundland-evening
curl --fail -D /tmp/frame.headers -o /tmp/frame.bin http://127.0.0.1:8000/api/v1/scenes/newfoundland-evening-v1/frames/6
wc -c /tmp/frame.bin
shasum -a 256 /tmp/frame.bin
```

The manifest body is the complete linked frozen example. Clients follow its
`frames[].url` directly. Frame 6 returns these semantic headers (HTTP header
names are case-insensitive; Date and Server headers vary):

```http
HTTP/1.1 200 OK
Content-Type: application/octet-stream
Content-Length: 131072
X-Scene-Id: newfoundland-evening-v1
X-Frame-Index: 6
X-Valid-UTC: 2027-01-10T01:30:00Z
ETag: "9b6dff5c82fcc1712d432ac4a31cdf3c073dfb3f9cc09846d6899827cb22f7bc"
```

The body has 65,536 cloud bytes then 65,536 fog bytes. Expected SHA-256 is
`9b6dff5c82fcc1712d432ac4a31cdf3c073dfb3f9cc09846d6899827cb22f7bc`.
Cloud/fog at column 234,row 198 is 80/1; column 209,row 204 is 20/0.
Cloud cells 1 and 2 in row 0 are respectively 0 (clear) and 255 (unknown).
ETag identifies validated bytes; conditional requests are not implemented.

Errors always use `application/json` and the following exact shapes:

| Status | Body | Meaning |
| --- | --- | --- |
| 404 | `{"error":{"code":"NOT_FOUND"}}` | Unknown scene, index, filename or route |
| 405 | `{"error":{"code":"METHOD_NOT_ALLOWED"}}` | Unsupported request method |
| 503 | `{"error":{"code":"INVALID_MANIFEST"}}` | Missing, unreadable, malformed or changed manifest |
| 503 | `{"error":{"code":"FRAME_UNAVAILABLE"}}` | Missing or unreadable declared frame |
| 503 | `{"error":{"code":"INVALID_FRAME"}}` | Size, channel or digest mismatch, or frame symlink |

No local paths are returned. Only canonical integer strings 0 through 18 map to
files; filenames cannot be supplied. Static paths must resolve inside the build.

## Verification report

```sh
poc/map/server/.venv/bin/python -B -m unittest poc.map.server.test_server -v
git diff --check
```

Expected and actual: four tests passed. All 19 manifest URLs returned 131,072
bytes with matching digest, time, index, scene ID, ETag and binary media type.
Both frame-6 site values and distinct 0/255 values passed. Unknown scene,
indices -1/19, encoded traversal, unknown API and missing static endpoints
returned JSON 404. Missing frame returned `FRAME_UNAVAILABLE`; truncation,
illegal cloud/fog bytes and a same-length valid-range digest change returned
503 `INVALID_FRAME`. Invalid JSON and a modified canonical URL returned 503
`INVALID_MANIFEST`. Stub index served separately; API-only root returned 404.
The all-frame test blocks socket connection creation. Relative links checked;
no CSV changes. `git diff --check` passed.

Limits: synthetic fixture evidence only, no forecast skill or field validation.
Static integration uses a stub until the web build exists. A dependency emits a
Python 3.14 deprecation warning; it does not affect the tested responses. This
local POC does not provide authentication, production deployment, caching or
concurrent file-update guarantees; generate complete scenes before serving.
