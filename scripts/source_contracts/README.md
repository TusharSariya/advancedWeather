# Shared offline source-contract tools

These tools validate selected OpenAPI 3.1.0 **body examples**, not live services, credentials, billing, scientific correctness or every provider semantic rule. No source registry or global output directory exists. Each caller supplies its own folder/documents. WN3-specific paths, operations, required SQL overlay, recipes and fixtures stay in [its folder](../../docs/experiments/source-wn3/README.md).

## Setup and commands

Use a disposable virtual environment outside the repository. Example from a shell with Python 3.10+:

```sh
contract_env_dir="$(mktemp -d "${TMPDIR:-/tmp}/source-contracts.XXXXXX")"
python3 -m venv "$contract_env_dir/venv"
. "$contract_env_dir/venv/bin/activate"
python -m pip install openapi-spec-validator==0.9.0 jsonschema==4.26.0 referencing==0.37.0
python -B scripts/source_contracts/validate.py PATH_TO_SERVICE_FOLDER
python -B -m unittest discover -s scripts/source_contracts -v
```

Package installation needs network access; validation itself is offline. Tools use modern `referencing.Registry`; they reject remote references and nested `$id` before invoking structural validation. Supported schema references are local JSON pointers. Resolve/bundle an external-reference source separately before using this intentionally restricted profile. Unsupported syntax is an error, never fetched silently.

## Add another source without changing shared files

1. In your approved source folder, add `openapi.json` and `examples.json`. Keep your notes, provenance, fixtures and generator beside them. Every selected operation must have a unique operationId.
2. Use the manifest format below. Each body sample targets one operation, exact HTTP method, direction, content type, and (for responses) declared response status. Name each sample uniquely within the folder.
3. Call `attach_examples(spec, samples)` from `contracts.py` in your local generator and save the returned copy. It validates before attaching and does not mutate inputs. Do not match samples by shared schema name: a provider Job schema can occur in both directions.
4. Run `validate.py YOUR_FOLDER`. Multiple folder arguments are accepted. Keep application-specific checks in your folder. No shared source list needs editing.

```json
[
  {
    "id": "create-item",
    "operationId": "addItem",
    "method": "post",
    "direction": "request",
    "mediaType": "application/json",
    "value": {"name": "pencil"}
  },
  {
    "id": "created-item",
    "operationId": "addItem",
    "method": "post",
    "direction": "response",
    "status": "201",
    "mediaType": "application/json",
    "value": {"id": 3}
  }
]
```

Request samples must not have a status. Use `"status":"default"` when targeting the spec's default error response. Body examples are embedded as named media-type examples; singular `example` is deliberately rejected to avoid untracked samples. Sidecar/embedded synchronization is bidirectional: deleted sidecar entries, extra embedded examples and changed values all fail. The validator does not infer whether two operations sharing an identical schema are semantically interchangeable; explicit bindings and your source-specific tests are still required. Parameter/header examples and binary wire payloads require source-local checks; they are not covered by the body manifest.

## Optional Google Discovery conversion

`google_discovery.convert(discovery, method_ids, title=..., checked_utc=...)` is a pure helper that consumes one already-downloaded public discovery JSON document and exact fully qualified method IDs. It returns one service spec containing only selected operations and their transitive schemas. It does not download documents, write files or select a dataset. Missing methods fail.

The caller must verify supported auth scopes, expand reserved URI templates, preserve provider-specific required/union semantics and add media/error responses. Discovery annotations/defaults are not automatically translated into JSON Schema required/default constraints; inspect official REST docs. This is a conversion aid, not a claim to support all Google APIs. Retain dated source links and Google documentation attribution in the generated artifact and source notes.

Tests use a tiny synthetic inventory API unrelated to weather. They cover successful validation, wrong/missing fields, broken/remote refs, wrong operation/method/status, request-versus-response schemas, stale embedded examples, no aliasing and a small Discovery conversion. Running a test never contacts its illustrative domain.
