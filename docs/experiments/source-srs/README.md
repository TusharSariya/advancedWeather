# SRS optical archive research

Checked 2026-12-21 for #82 and parent #50. Handoff to #29 and #39. Recommend PyAuroraX for instrument discovery, archival downloads and calibration handling. [Core contract](core/README.md), [routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) supply documentation and synthetic evidence. No frame, calibration payload or live SDK call was collected.

The [provider software page](https://data.phys.ucalgary.ca/tools/software/) recommends Python PyAuroraX and IDL-AuroraX for optical instruments. [PyAuroraX reference](https://aurorax.space/docs/developer/pyaurorax) documents the PyAuroraX object and data submodule. The [release announcement](https://data.phys.ucalgary.ca/news/posts/2024-06-21-pyaurorax-idlaurorax-v1.html) establishes provider maintenance and optical archive support. Package release pin, licence and installed runtime compatibility remain adoption checks. Standard file readers alone do not select the right calibration.

| Route | Recommendation | Limit |
|---|---|---|
| Original archive | PyAuroraX data.ucalgary download/read workflow | Verify instrument-specific dataset and native image metadata |
| Skymap/calibration | Provider download_best_skymap workflow | Match camera, channel and validity interval before use |
| Latest preview | Core stream endpoint or provider viewer | Mutable display cannot establish historical receipt or scientific intensity |
| Local retained original | Preserve original file and calibration together | Rights and complete lineage still required |

The [skymap description](https://data.phys.ucalgary.ca/sort_by_project/other/documentation/skymap_file_description.pdf) is a primary layout reference, but its full text was inaccessible during this audit. Exact native arrays, dimensions, units, missing-value codes, projection and field names remain gaps. The 2×2 fixture is an invented decoded sidecar. It is neither a captured file nor a claim about a camera's resolution. Preserve exposure start/end, camera, channel, pixel values, calibration identity and validity. No assumed local station coverage is established for either Newfoundland site. A missing image gives unknown visibility.

For #16, exposure is observation validity, camera/dataset identifies the source, calibration release identifies static context, and receipt is adapter-generated UTC. Publication and first availability are unknown unless evidenced independently. Member is inapplicable. Preview update time cannot replace exposure or local receipt. A retained calibration must cover the full exposure and the same device/channel. An unavailable or over-quota source uses a previously eligible original with matching calibration or abstains. No observation may enter a decision made before its receipt.

Dry costs use M listing bytes, F frame bytes and C calibration bytes per lookup. One lookup needs at least one listing and two file reads, returning M+F+C bytes. Thirty daily lookups cost at most 30(M+F+C) transfer bytes before cache reuse, with at least 90 requests. Seven-day retention is 7(F+C) plus metadata. Server read amplification, local decode CPU, compression and request pagination are unmeasured. Provider price, currency, quota/reset, paid/free eligibility, overage, storage and egress rates remain unknown. Public documentation does not establish free operational entitlement. Verify instrument-specific data policy, citation and redistribution permission before retention. No trial or paid equivalent was verified.

Run `python3 -B docs/experiments/source-srs/proof.py`. Expected and observed checks pass camera/channel preservation, exposure ordering, season mismatch, unknown/late receipt and unavailable-source abstention. The shared validator checks the Core examples. Real binary readers, skymap selection, SDK return fidelity, archive completeness, availability lag and measured skill remain unverified.

The [availability review](availability.md) and [route dispositions](dispositions.csv) extend this audit. Keep historical observations and calibration research, use retained originals as fallback and reject mutable previews for quantitative replay. Current primary documentation confirms free anonymous downloads while restricting redistribution and commercial use. Local live coverage remains unverified.
