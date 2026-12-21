# Google Routes research

Checked 2026-12-21 for #94 and #50, handing off to #33. Recommend the official Routes client for a bounded driving comparison once billing and retention rights are confirmed. [Contract](routes/README.md), [routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) contain the documentation-derived subset and synthetic checks. No provider data was requested.

[Billing guidance](https://developers.google.com/maps/documentation/routes/usage-and-billing) distinguishes a charge per route request from a charge per matrix element. Ordinary use requires billing and authentication. It also describes a limited demo key for computeRoutes. Demo eligibility, daily allowance and traffic support require confirmation. It does not establish a free matrix route. Free allowances and trials cannot be assumed to cover chosen features. Traffic preferences change the applicable SKU and interpretation. Anonymous and self-hosted Google service equivalents are not established. Legacy Directions and Distance Matrix clients do not establish Routes v2 compatibility.

| Route | Dry workload | Limit |
|---|---|---|
| computeRoutes | One origin/destination per request, four requests for four pairs | Returns route geometry and nested legs |
| computeRouteMatrix | One request, two origins times two destinations equals four elements | Individual failures and streamed order must be preserved |
| Demo computeRoutes | Limited prototype access | Eligibility and limits unverified |
| Retained result | Local read after permitted acquisition | Retention rights and historical coverage unresolved |

Let B be matrix response bytes, Q request bytes and p the applicable price per thousand elements. One lookup has four billable candidate elements and estimated service charge 4p/1000 before allowances. Thirty daily lookups have 30 requests and 120 elements, Q*30 outbound bytes and B*30 returned bytes. Seven retained responses would occupy 7B plus metadata if permitted. Provider internal read bytes, compute, egress/storage prices and SDK serialization overhead are unknown. Currency, current SKU price, allowance reset, quota allocation and overage threshold must be verified before an operational request. No account was inspected and no spending occurred.

The [client guide](https://developers.google.com/maps/documentation/routes/client-libraries) links provider-maintained Python, Java, Go, Node and .NET libraries. Prefer Python google-maps-routing with google.maps.routing_v2 for this experiment. ADC is documented for client authentication. Current docs demonstrate maintained generated methods, while exact release pin, package licence and runtime fidelity remain unverified. Standard JSON is sufficient for the offline reader. No raw HTTP implementation is proposed.

[Policy guidance](https://developers.google.com/maps/documentation/routes/policies) restricts content storage and requires attribution. A seven-day budget is only a calculation, with no permission implied. Historical replay needs explicit rights and retained request settings. Current queries cannot reconstruct an earlier traffic forecast. On unavailable or over-quota access, abstain unless a separately permitted and temporally suitable result is established.

For #16, preserve request departureTime as intended validity, coordinates and input order as site identity, and traffic preference/field mask as request provenance. Native issue, publication and graph revision are unavailable in this profile. First receipt is adapter-generated UTC. Member is inapplicable. Preserve duration separately from staticDuration and all status/fallback fields. Unknown receipt stays unknown. Synthetic revision received at 00:10 cannot affect the 00:00 decision for the 02:00 trip. This is a service estimate, with no measured travel or forecast skill.

Run `python3 -B docs/experiments/source-google-routes/proof.py`. Expected and observed checks pass four pairs, distinct traffic/baseline values, failed-element unknown, late and missing receipt, outage abstention, duplicates and incomplete results. Validate with `python -B scripts/source_contracts/validate.py docs/experiments/source-google-routes/routes`. Native wire fidelity, full schema coverage, SDK execution, traffic coverage, actual prices and legal retention remain unresolved.
