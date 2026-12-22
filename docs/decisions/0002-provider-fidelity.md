# ADR 0002 · Verify faithful provider data display

Accepted December 22, 2026 under #602, part of #455.

The application accepts documented provider products and verifies its handling of them. Release evidence must trace source records through capture, retained cache, decoding, API and rendering, with a repeatable offline replay. Comparing a forecast to later weather, organizing paired observations or calibrating trip outcomes is optional research. These activities do not gate product release.

Keep source identity, release, actual receipt, validity, units, coordinates, quality masks, freshness and member identity intact. Preserve the [decision-time rule](0001-forecast-availability.md), including exclusion of information received after a historical decision. Exercise missing, stale and invalid input. A required real capture remains open when absent. A fixture, catalogue entry or working control cannot supply that evidence.

Provider-issued probabilities and percentages may be displayed with attribution and their documented meaning. Label local calculations and simulations. Cloud cover of 80% describes coverage. A fraction of ensemble members meeting a criterion describes those members. Neither establishes an 80% probability of a successful observing trip. Optional research may support additional claims later.

## Acceptance examples

The [M3 walkthrough](../experiments/m3/walkthrough/README.md) retains the HRDPS comparison for December 22, 2026 at 21:30 NST. Total cloud is 98.975% at the St. John's anchor and 82.775% at Whitbourne. Correct handling preserves the corresponding UTC instant, source, position and percentage units through the API and display. Later weather does not determine whether this integration passes.

For a negative software fixture, replace that field's unit with an unsupported unit, remove its valid time or mark its pixel invalid. The application must reject or mark the value unavailable with the cause visible. It must never show zero cloud for that record or silently choose a different hour. These examples specify acceptance behavior and do not claim a new capture or test execution.

## Consequences and verification

Existing experiments and original audit dates remain historical evidence. #11, #13, #35 and #39 remain optional research. Native instrument calibration, provider quality flags and checks of our transformations continue to apply. Required real WeatherNext and HRDPS coverage, privacy, access rights and budget controls remain release requirements. This decision grants no spending, collection, deployment or change to the approval process.

The documentation review covers the vision, roadmap, architecture, PRD, RFC, research overview and domain notes, source intake, experiment guide and planning template. Active release criteria follow this decision. Their retained modelling proposals and studies are optional. Verification for this documentation change consists of relative-link existence, CSV column consistency, whitespace checks and review of the scientific-check diff in AGENTS.md. No application behavior changes in this task.

#474 should demonstrate the integrated provider comparison. #475 should reconcile actual captures, faithful rendering, invalid-input handling, cost and disconnected replay. Revisit this decision if the product promises measured forecast skill or calibrated trip-success probabilities. Such a promise requires its own approved scope and supporting evidence.
