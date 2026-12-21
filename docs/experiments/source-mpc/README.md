# MPC orbital interface research

Checked 2026-12-21 for #73 and #50, handing off to #19. The [orbit contract](orbits/README.md), [routes](routes.csv), [synthetic fixture](fixture.json) and [proof](proof.py) establish an envelope and replay experiment. Native orbit internals and catalogue delivery remain incomplete. No provider payload was requested and no measured skill is claimed.

The candidate baseline is one designation lookup through the [documented orbit API](https://docs.minorplanetcenter.net/mpc-ops-docs/apis/get-orb/). Current-query output does not establish historical release availability. A retained original solution with receipt evidence can support replay. Catalogue files offer bulk access but their selected edition, layout, stable delivery URL and archive guarantees require further verification. No authenticated free tier, trial or paid equivalent was verified.

The [provider tutorial](https://docs.minorplanetcenter.net/tutorials/notebooks/mpc_tutorial_api_orbits/) demonstrates Requests transport and recommends mpc-orb for local format handling. Its search returns orbital data and an empty component for a missing object. The committed synthetic examples exercise that envelope only.

| Client | Finding and limit |
|---|---|
| mpc-orb, Python, MPC | Provider-maintained parsing and validation package linked by the format guide. Retrieval coverage, release pin and licence need verification. Prefer evaluating it for full native records. |
| Requests, Python | Provider-documented transport fallback. It preserves JSON through response.json but adds no orbital validation. |
| Astroquery MPC, Python | [Astropy documentation](https://astroquery.readthedocs.io/en/latest/mpc/mpc.html) documents MPC queries. Compatibility with the current get-orb envelope and metadata fidelity remain unverified. |

No dedicated verified retrieval SDK was established from these sources. Do not adopt Astroquery solely on its provider name. The local recipe uses standard JSON structures and makes no network call. Actual package versions, maintenance cadence and redistribution licences remain open adoption checks.

For one object let B be returned JSON bytes and C local validation CPU. One lookup uses one request, B returned bytes and C compute. Thirty daily lookups use 30 requests, 30B and 30C. Seven-day retention uses 7B plus indexing. Provider internal read bytes are unknown. Bulk catalogue transfer uses F bytes per edition irrespective of the selected object's size. Price, currency, eligibility, quota reset, overage and egress/storage rates are unverified as of the audit date. Public documentation establishes no zero-cost operational guarantee. No account or billing setup was tested. Verify retention and reuse rights before collection.

For #16 retain designation and exact source record as identity. Preserve epoch and native time scale independently of UTC receipt. Frame, arc, uncertainty and revision accompany each solution. Epoch is the reference for the elements and supplies no publication timestamp. Release and publication are unknown unless separately evidenced. Receipt is adapter-generated UTC. Member and geographic site are inapplicable to the source orbit. Local pointing requires separate propagation and observer geometry. A later orbit must never replace the earlier decision's snapshot.

The fixture invents two releases for one designation with the same epoch. At 00:00 UTC revision A is selected. B first received at 00:10 becomes eligible only then. Unknown receipt is excluded. An unavailable primary can use an eligible retained revision, otherwise abstain. Neither record supplies altitude or azimuth for the 02:00 target at either illustrative site.

Run `python3 -B docs/experiments/source-mpc/proof.py` and `python -B scripts/source_contracts/validate.py docs/experiments/source-mpc/orbits` in the shared validator environment. Expected and observed checks pass revision order, epoch preservation, late/unknown receipt, outage abstention and malformed/empty envelope behavior. Remaining evidence needed includes full provider schema binding, catalogue formats, authentic frame/unit/arc values, archival revisions, SDK runtime fidelity and licence/quotas. The report supports continued research before implementation.

The [availability review](availability.md) recommends keeping single-object orbital context research, deferring catalogue adoption and retaining an evidenced-cache fallback. The [route dispositions](dispositions.csv) preserve all existing keys. No guaranteed propagation horizon, publication cadence or as-issued archive was established on 2026-12-21.
