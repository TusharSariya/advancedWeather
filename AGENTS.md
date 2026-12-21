# Advanced Weather

The project is in planning. Its goal is to compare observing trips in eastern Newfoundland with waiting or staying home. Separate proposed experiments, verified source coverage and measured forecast skill.

## Find the relevant context

- For a new goal or prioritization, read [vision](docs/vision.md) and the [roadmap](docs/roadmap.md). Follow the linked issue for scope and acceptance checks.
- For data interfaces and probability estimates, read [architecture](docs/architecture.md) and the [worked comparison](docs/research/README.md).
- For weather, imagery, aerosol or seeing changes, use [atmospheric research](docs/research/atmosphere.md). For targets, eclipses or aurora use [celestial research](docs/research/celestial.md). For access, terrain or lighting use [landscape research](docs/research/landscape.md).
- When adding or changing a provider, follow [source intake](docs/data-sources/README.md). Update the [inventory](docs/research/sources.csv) and corresponding notes with dated primary references. Preserve historical audit dates.

## Issue handoff

- Before starting an issue, read its inputs, acceptance checks, native blockers and limitations. Use one branch per work package. Keep task evidence in its named directory so parallel investigations can proceed independently.
- When writing an issue, follow the [planning guide](docs/planning.md). Give the assignee a concrete input, expected result, failure case, output path and handoff directly in the body.
- When the observer promise changes, review the [PRD](docs/prd/0001-observing-trip.md). For contested interfaces or algorithms, review the [RFC](docs/rfc/0001-replay.md). Both are proposals until their status changes. Check [decision records](docs/decisions/README.md) for established constraints.
- In the PR, distinguish fixture results from field observations. Record blockers that prevent real validation. Close an epic after its combined test has evidence.

## Scientific checks

- Preserve member identity across time and sites. Evaluate options over the same future window, including setup, access and return constraints.
- Join on UTC. Display local times using `America/St_Johns`. Store source release, actual availability and valid times separately. Test that late information cannot affect a historical decision.
- Distinguish camera, visual and telescope outcomes. Keep unknown labels separate from failures. Label simulated examples and raw scores explicitly. Report observed calibration evidence before making percentage claims.
- Test changed behaviour with reproducible fixtures, including missing or stale observations. For model changes record baselines, sample counts, held-out dates and limitations in [experiments](docs/experiments/README.md).

## Privacy, cost and changes

- Keep API keys, credentials, private coordinates, raw trip logs, camera images and restricted forecasts outside version control and public GitHub content. Use redacted or synthetic fixtures.
- Estimate requests, bytes, refresh cadence and retention for billable work. Respect the agreed budget. Use metadata and local fixtures while planning.
- Work on a branch from `master`. Link the issue and verification evidence in the PR. Resolve review threads and use squash merge. For documentation changes check relative links and CSV structure and run `git diff --check` on the change.
- Record settled design choices in [decisions](docs/decisions/README.md). Keep open hypotheses in Discussions and track work in Issues.

## AWS guidance

- Prefer the AWS MCP Server for AWS interactions. If it is unavailable, use the AWS CLI directly.
- Before starting an AWS task, check for relevant AWS skills and load the matching skill with `retrieve_skill`. Prefer its guidance over general knowledge.
- Verify uncertain parameters, permissions, limits and error codes against AWS documentation. State any remaining uncertainty.
- Prefer AWS CDK or CloudFormation for infrastructure. Keep OpenTofu or Terraform where already in use unless explicitly asked to switch.
- Follow the AWS Well-Architected Framework. Use hyphens instead of em dashes in AWS resource names and descriptions.
