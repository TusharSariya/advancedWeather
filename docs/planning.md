# How to plan a change

Start with the smallest record that answers the question. The observer, the engineer and the reviewer need different information. A change to a spelling mistake or a broken feed URL can go straight to an issue and a pull request.

| When you need to… | Write or update | What the next person should learn |
|---|---|---|
| Explore competing hypotheses | [Discussion](https://github.com/TusharSariya/advancedWeather/discussions) | What is uncertain, which observations would distinguish the options and where to take the conclusion |
| Change what the observer can expect | [Product requirements document (PRD)](prd/0001-observing-trip.md) | Who makes the decision, what counts as success, what must be shown, what is excluded and how to accept the result |
| Compare consequential implementation approaches | [Request for comments (RFC)](rfc/0001-replay.md) | Options, example inputs and outputs, trade-offs, risks, experiments and unanswered questions |
| Commission a bounded result | [Issue](https://github.com/TusharSariya/advancedWeather/issues/16) | Why the work matters, starting data, procedure, deliverable, test cases, dependencies and stop conditions |
| Report a measurement | [Experiment note](experiments/README.md) | What actually ran, on which data and dates, with what result and limitations |
| Preserve a settled choice | [Architecture decision record (ADR)](decisions/0001-forecast-availability.md) | The choice, reasons, alternatives, consequences, evidence and conditions for reconsideration |
| Deliver a change | [Pull request](../.github/PULL_REQUEST_TEMPLATE.md) | What changed, how to reproduce it and what remains unknown |

## One example through the process

An observer sees an aurora alert and asks whether the display will still be visible after a two-hour drive.

1. **PRD** · Require a clear distinction between conditions now and evidence that covers setup. The observer needs to know when to recheck. An expired map cannot justify a precise arrival-time percentage.
2. **RFC** · Compare holding the last map, suppressing unsupported forecasts and falling back to coarse planning guidance. Test each against the provider's actual forecast time and the time the observer can start.
3. **Issue** · [#28](https://github.com/TusharSariya/advancedWeather/issues/28) owns a short drive, a long drive and a zero-lead fallback. With a 21:00 decision, a 22:00 forecast target and setup complete at 23:10, the map targets a time 70 minutes too early.
4. **Evidence** · Attach dated provider records, test results and a case where the source lacks reliable times. Test the wording with [#36](https://github.com/TusharSariya/advancedWeather/issues/36).
5. **Decision** · If the team settles a reusable fallback policy, record it in a new ADR with a link to the evidence. The existing availability rule only establishes what was knowable at decision time. It does not settle how long a product remains useful.

## Who decides and what to update

The product owner resolves user-visible trade-offs in the PRD. The person proposing a technical change opens the RFC and asks affected issue owners to review concrete cases. A maintainer records disposition and rationale in the PR or linked discussion. A merged research note alone does not approve the proposal.

- **PRD** · Draft → agreed → revised or retired. Keep one living document per outcome. Record a change when the promise, scope or acceptance test changes.
- **RFC** · Draft → in review → accepted, declined or deferred. Give unresolved questions an owner or an issue. Preserve rejected options and link the resulting ADR if a durable choice is made.
- **ADR** · Record the decision once it is made. If the choice changes, add a successor and mark the original superseded. Routine reversible implementation details can stay in the PR.
- **Issue** · Copy the necessary constraints and examples into the body. A link is useful for provenance. An assignee should be able to explain the job without opening it. Update affected tickets when a decision changes.
- **Experiment** · Record failed hypotheses, missing inputs and negative results. Link evidence back to the issue before closing it. Use [ADR 0002](decisions/0002-provider-fidelity.md) for provider release checks. Required captures stay open until verified. Field studies belong to optional research.

## Owner approval for delegated work

An accepted design describes what should be built. The [orchestrator](orchestration.md) still needs a separate start decision for each issue and a separate merge decision for the reviewed commit. Scope increases, spending and deployments have their own decisions. Keep the owner conversation private. Track evidence and blockers in GitHub.

## Handoff test

Give the issue alone to someone unfamiliar with the conversation. They should be able to identify the observer's problem, choose a first input, name the output, predict at least one correct and one unacceptable result, and explain when they must stop. If any answer depends on private chat history, add it to the ticket.

Use the [task template](../.github/ISSUE_TEMPLATE/task.md) for individual deliverables and the [epic template](../.github/ISSUE_TEMPLATE/epic.md) for the integration test across tasks. Check GitHub's actual blockers before assigning parallel work. Keep issue-specific evidence in separate folders and coordinate changes to shared contracts in a review.

## Starting the next document

Use the next available four-digit number within each folder and a short descriptive filename. Link the new record from the issue that raised it.

**For a PRD** in `docs/prd/`, write the observer's question, the situation that motivates it, inputs, examples of actions the observer can take, measurable outcomes, unacceptable failure cases, scope limits and unresolved product trade-offs. Give each requirement an ID. For example, an aurora trip might require separate visual and photographic results with a warning if the forecast expires during setup.

**For an RFC** in `docs/rfc/`, identify the requirement IDs, the technical decision requested, a realistic example, the current baseline, credible alternatives, failure modes, cost, privacy, tests, rollout or fallback and the reviewer questions. Record the disposition in the same file. One RFC can cover several related issues.

**For an ADR** in `docs/decisions/`, use the [record template](decisions/README.md). Capture the durable choice and its consequence once, then link the experiments and RFC that informed it. A small settled decision can go directly to an ADR without a prior RFC.
