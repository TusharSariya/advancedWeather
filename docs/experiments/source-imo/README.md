# IMO calendar interface research

Checked 2026-12-21 for #72 and parent #50. Recommend a reviewed, edition-pinned extract of the annual calendar for #19. The [web calendar](https://www.imo.net/calendar/) links the [2027 PDF](https://www.imo.net/files/data/calendar/cal2027.pdf). No supported structured calendar API or SDK was established from the calendar, [software directory](https://www.imo.net/resources/software/) and [database directory](https://www.imo.net/resources/databases/). This package supplies a local extract schema and reader. Publications are human-reviewed inputs. There is no fabricated OpenAPI service.

| Route | Shape and use | Limit |
|---|---|---|
| Web calendar | HTML shower cards and prose, anonymous access | Mutable page, incomplete edition metadata and no stable machine schema |
| Annual PDF | Edition, named shower, active dates, maximum, solar longitude, radiant, drift reference, velocity, population index and ZHR | Human extraction needed, corrections may follow |
| Structured export | No calendar export verified | Observation database exports cannot establish calendar edition parity |
| Local reviewed record | [Schema](record.schema.json), [synthetic fixture](fixture.json), [reader](proof.py) | Requires review against original edition and receipt evidence |

The 2027 PDF's Quadrantids entry gives a maximum in UT and solar longitude, with radiant and rate information. UT must be preserved verbatim until its precise time convention and conversion are established. A radiant needs its coordinate epoch and drift convention. A missing epoch remains unknown. The PDF describes revisions and uncertainties. There is no request pagination for a single document. Edition cadence is annual with possible corrections, while latency, immutable archive guarantees, HTTP headers, status/body errors and request quotas are unverified. Missing pages or an unavailable document prevent new extraction. Retain a compatible reviewed edition or abstain. Retry limits must be set before an adapter is implemented.

The synthetic record uses Quadrantids as its name but every timing, rate and angle is invented for tests. Its midnight interval is unrelated to a real maximum. Required local properties are edition, shower, start/end text, time scale, solar longitude, radiant epoch, ZHR and receipt. Null means unknown for metadata that cannot be established. Angles use degrees. ZHR is a reference rate. Local expected counts remain absent. No site-dependent quantity is inferred from the calendar.

| Client | Evidence and recommendation |
|---|---|
| Provider SDK | None established in the linked IMO calendar and software pages |
| imo-vmdb, Python | [2.1.0 documentation](https://imo-vmdb.readthedocs.io/en/stable/about.html) describes observation import and derived properties, REST and CSV. Calendar-edition preservation is unverified. Its licence, release maintenance and calendar compatibility need checking before adoption |
| Local Python json reader | Standard library, Python Software Foundation maintenance and licence. Reads the reviewed sidecar with json.loads. No authentication or network behavior |
| PDF extraction libraries | Could assist transcription, but no automatic table parser or maintained calendar-specific client was verified |

Use a normal browser to obtain a permitted publication, review its fields, then read the local record. The committed reader tests that last step only. A future extraction tool must retain original text and page references and reject ambiguous column alignment. No SDK was installed or executed.

[IMO use guidance](https://www.imo.net/about/using-imo-data/), checked on the audit date, permits credited data use subject to conditions. Whole-publication and full-dataset republication require contacting IMO. Retention and rights for the selected representation need review. Public browsing is the simplest candidate. No registered calendar tier, paid calendar API or ongoing free API allowance was verified. Do not infer an unrestricted automation service from accessible documents.

For one lookup assume one page of H bytes and one PDF of P bytes, with both unmeasured. Two requests return H+P bytes. Thirty daily lookups without caching require 60 requests and 30(H+P) bytes. Seven-day daily retention uses 7(H+P), reduced by identical-content deduplication. Server bytes read are unknown. Local extraction CPU and review time are unmeasured. Egress, storage currency/rates and any overage trigger depend on hosting and remain unknown. No provider charge was established and no spend occurred. A cached edition can eliminate repeat transfers while requiring a separate correction check.

For #16 preserve edition as product version, shower as target identity, original maximum and activity as validity evidence, original time scale and source page. Issue and publication times are unknown unless independently evidenced. First receipt is adapter-generated UTC and distinct from publication. Revision order requires evidence. Member and geographic grid are inapplicable to this global calendar context, requiring an explicit extension of the weather proposal. Preserve ZHR units and uncertainty flags. No local count or measured accuracy is asserted.

Run `python3 -B docs/experiments/source-imo/proof.py`. Validate the fixture using Draft202012Validator and record.schema.json in a JSON Schema environment. Expected and observed offline results pass midnight preservation, named shower, unknown time scale, unknown receipt, late correction, unavailable primary fallback and reversed interval rejection. No native PDF parsing or live behavior was tested. A documented calendar export with edition fidelity could change the recommendation.

The [availability review](availability.md) recommends keeping edition-pinned PDF context, retaining web discovery as fallback and deferring structured ingestion. The [route dispositions](dispositions.csv) and expanded [offline proof](proof.py) distinguish future event timing from local visibility and exact historical replay.
