# Local observing-trip comparison

Issue #36 provides a standalone, synthetic comparison for the [observing-trip proposal](../../prd/0001-observing-trip.md). Open `index.html` directly in a browser. It needs no server, dependencies or internet connection. The prototype does not claim field validation or measured forecast skill.

The fixture uses the same January 9, 2027 local evening, cutoff and timing constants as #211. Home and immediate departure each yield 20 minutes. Departure 15 minutes later yields five minutes. Every option intersects the same 22:00–22:20 clear interval. The access selector demonstrates confirmation and ineligibility, and an earlier return deadline removes the away opportunity. Unknown access has an em dash for usable time and an explicit confirmation label. Synthetic open access establishes only conditional fixture success. The aurora section gives the separate 70-minute timing mismatch without an arrival-time probability.

The time and bearing evidence comes from [the retained Jupiter track](../18-jupiter-track/tracks.csv). All local times use America/St_Johns. The demonstration site conditions remain synthetic. The page includes a prose timeline and exact minute labels as text equivalents for #37. Colour carries no unique information. Select controls, disclosure controls, a skip link and visible keyboard focus use native browser semantics.

## Verification

With an existing Playwright Core and Chrome installation, run from the repository root.

```sh
PLAYWRIGHT_CORE=/absolute/path/to/playwright-core node docs/experiments/36-trip-prototype/check-browser.cjs
```

`CHROME_PATH` can select another installed Chrome executable. No dependency installation is required by the page. The test checks the three minute counts, no horizontal overflow at 320, 375 and 1280 pixels, keyboard focus order and disclosure activation, access changes, deadline sensitivity and aurora wording. The integrated #211 expected trace must exist alongside this experiment. The test reads its trace envelope and verifies the fixture minute counts and delay/deadline parity. UI values are deliberately frozen local examples, so the page does not fetch a changing trace.

## Agent walkthrough recorded 2026-12-21

This was a designer agent walkthrough and automated Chrome inspection. There was no independent human participant, screen-reader study or field observation. Task answers below are the agent's observations.

| Reader task | Observed answer |
|---|---|
| Identify the goal | Ten uninterrupted minutes of Jupiter through a telescope |
| Choose a departure time | Immediate departure at 20:30 is the only nominal away option meeting the goal |
| Find the best alternative | Staying home has the same 20 minutes and avoids 150 minutes driving |
| Explain the limiting factor | Later setup at 22:15 leaves five minutes before the shared clear gap ends |
| Identify whether a value is measured | Prominent synthetic banner and per-card illustrative-site label identify example values |
| Explain aurora timing | 22:00 forecast target precedes 23:10 readiness by 70 minutes |

A wording review found the initial pointing guidance lacked a concrete bearing. It was revised to include retained true-north bearings and separate local clearance uncertainty. Chrome assertions passed for the stated viewport sizes and states. Native select key handling depended on the browser popup, so state assertions use Playwright selection while keyboard checks independently verify focus and Enter activation of disclosures. Human comprehension and assistive-technology usability remain unmeasured.

This prototype is integrated with the #211 synthetic replay. Panorama field validation is deferred and no real sightline accuracy is established. These demonstration-site conditions remain explicitly synthetic.

Independent review found that the original headline remained unchanged when access or the return deadline changed. The revision updates both the headline and the polite live status for all six control combinations. The status explicitly announces access, usable time and goal outcomes, and retains the earlier-deadline explanation even when access is unknown or closed. Browser regression checks exercise all six combinations. This is an agent review correction, with human comprehension still unmeasured.

Visual review added a compact three-option summary before the controls for phone readers. It updates with every access and deadline state. An original decorative inline SVG adds a Jupiter motif on desktop and is hidden at phone widths and from assistive technology. Aurora wording now describes the forecast target time, and unavailable access no longer appends departure-delay advice.
