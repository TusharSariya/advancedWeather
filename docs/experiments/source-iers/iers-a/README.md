# File interface

Checked 2026-12-21. [Astropy constants](https://github.com/astropy/astropy-iers-data/blob/main/astropy_iers_data/__init__.py) give these exact URLs. [Reader source](https://docs.astropy.org/en/stable/_modules/astropy/utils/iers/iers.html) documents local parsing. [Spec](openapi.json), [examples](examples.json), [recipes](recipes.py).

GET uses the exact path in the spec without query or body. No auth or mandatory custom headers are documented. Whole-file retrieval has no pagination. text/plain is an untested MIME assumption. The synthetic 200 example is a header-only envelope that must fail native validation. The default error body is illustrative. Real errors, headers, rate limits, quotas, retries and latency remain unverified. Bound retries and retain a compatible snapshot on failure.

A uses fixed-width finals2000A, B uses eopc04 and leap files contain effective MJD/date and TAI−UTC seconds. A/B columns include MJD, UT1−UTC seconds, polar-motion angles and quality/uncertainty. Missing values remain masked. Precise layouts and current B edition need validation against their versioned ReadMe. SDK output is a quantity-aware table, not a JSON wire object. The local structured sidecar is tested separately.

Recipes require an explicit local file, execute nothing on import and disable downloading. Astropy is the recommended reader. Installed SDK execution remains unverified. Consult the landing report for dry costs, licensing, retention and fallback. No paid tier or free allowance was established. USNO and IANA mirrors are documented alternatives, but mirror format parity and their live endpoints remain outside these selected operations.
