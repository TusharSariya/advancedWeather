# EOG authentication subset

[OpenAPI](openapi.json), [bound examples](examples.json), [offline recipe](recipes.py).

Derived from [EOG registration guidance](https://eogdata.mines.edu/products/register/), checked 2026-12-21. Form POST to the documented token URL requires client_id, client_secret, username, password and grant_type=password. Requests serializes the dictionary with `data=form`. The documented JSON response supplies access_token. Additional response properties remain unconstrained. Credentials are placeholders in examples.

The returned token is used as an Authorization Bearer header on a separately chosen download URL. No file route is invented from the provider's placeholder URL. The provider documents a five-minute token duration. Paid subscription is required for programmatic access. Quota, error status/body shapes and refresh flow are unverified, so the default error response has no fabricated body. No pagination applies to this exchange. There is no live recipe or credential loading. Running recipes.py checks only a synthetic dictionary.
