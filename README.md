# Advanced Weather

Current release requirements follow [ADR 0002](docs/decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

**Would driving inland give you a better chance of seeing Jupiter tonight?**

Advanced Weather is a proposed observing trip planner for eastern Newfoundland. It compares where and when to observe a specific target, including the option to stay home. The comparison accounts for the drive, setup, sightline, local weather and what the observer hopes to see.

**Stage · Planning and research.** The examples illustrate the proposed model. There is no live prediction service or validated success percentage yet.

## First milestone

Replay a Jupiter trip from St. John's toward Whitbourne with illustrative travel times. Compare the same sky at both locations, show how setup changes the usable window and explain when the evidence cannot support a recommendation.

Read the [product requirements](docs/prd/0001-observing-trip.md) for the walkthrough and the [technical proposal](docs/rfc/0001-replay.md) for the alternatives. Both are drafts. The [planning guide](docs/planning.md) explains how to move from an open question to a tested decision.

## Start here

| To explore | Start with |
|---|---|
| What counts as a successful trip | [Vision and first test](docs/vision.md) |
| How to compare two sites fairly | [Worked Jupiter example](docs/research/README.md) |
| What to collect | [Source guide](docs/data-sources/README.md) · [53-entry inventory](docs/research/sources.csv) · [Station audit](docs/research/station-audit.csv) |
| How the pieces fit together | [Proposed architecture](docs/architecture.md) · [Decision records](docs/decisions/README.md) |
| What to work on | [Public roadmap](docs/roadmap.md) · [Issues](https://github.com/TusharSariya/advancedWeather/issues) |
| How to test an idea | [Experiment plan](docs/experiments/README.md) · [Discussions](https://github.com/TusharSariya/advancedWeather/discussions) |

## Working with agents

Read [AGENTS.md](AGENTS.md) and the [orchestration runbook](docs/orchestration.md). The owner approves each issue before a worker starts and each PR revision before merge. Each worker uses an isolated worktree and publishes findings in a single PR referencing its task. The orchestrator checks the evidence before requesting approval and handles issue closure after merge. The [read-only issue check](scripts/check_issue.py) can identify scheduling conflicts. It cannot grant permission.

## Contributing

Pick an issue from the [first five investigations](docs/roadmap.md) or open a discussion about a research question. Use the [task](.github/ISSUE_TEMPLATE/task.md) or [epic](.github/ISSUE_TEMPLATE/epic.md) template for new work. Branch from `master`, link the issue in a pull request and explain how to reproduce the check. Resolve review conversations before squash merging.

This is a public repository. Keep credentials, personal routes, precise private observing locations, raw imagery and restricted forecasts out of commits and issue attachments. Use placeholders in `.env.example` and a local `.env` for your own secrets.

## Run the app

Follow [local setup](poc/map/README.md), then run `python3 poc/map/run.py`. The forecast map, source explorer and illustrative trip walkthrough share one local server. Existing private forecast records and retained basemaps remain outside the repository. Without them, the explorer still offers the labelled synthetic examples and the map explains missing coverage.
