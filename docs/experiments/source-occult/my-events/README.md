# My Events selected contract

[OpenAPI](openapi.json), [examples](examples.json), [recipe](recipes.py). Checked 2026-12-21 against [provider documentation](https://www.occultwatcher.net/help/my-events-api.html).

Three GET operations use OW-ApiKey authentication and JSON responses. No body or pagination is documented. Elements require the personal GUID. Station coordinates may be null. UTC strings omit a zone suffix. Arrays may be empty. Examples are synthetic selected profiles. Unknown fields remain preserved and optionality beyond this subset needs validation.

Use announced stations only. The provider prohibits scripted general search and recommends a few fetches daily. Summary values concern the nearest station. Details preserve station applicability. Elements contain opaque strings requiring an Occult parser. Error bodies beyond the documented invalid-id case remain unspecified. On 401 stop. On 404 abstain. Transient retry and quota rules remain unverified.

Validate with `python -B scripts/source_contracts/validate.py docs/experiments/source-occult/my-events`. Native nested fields outside the selected schema, numeric element positions, XML export and live interoperability remain incomplete. The recipe reads a local fixture. A future Requests client would call Session.get with the documented header, raise_for_status, then json. No remote recipe executes here.
