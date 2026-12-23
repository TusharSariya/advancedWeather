# Avalon trip preference replay

The [synthetic fixture](fixture.json) uses the grouped 20:15 local decision from #732 and the departure comparison introduced in the [#36 prototype](../36-trip-prototype/README.md). The fixture has one shared visual Jupiter scenario with 10, 20 and 60 usable minutes at Home, Nearby and Farther. It stipulates zero setup, timed access and departures 0, 20 and 60 driving minutes from Home. The standard example uses total cloud fractions of 0.35, 0.05 and 0.00. All joins use UTC and the panel displays Newfoundland local time.

| Preset | Goal scale (min) | Cloud power | Delay weight per hour | Drive cost per hour | Home net | Nearby net | Farther net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Quick | 15 | 1.5 | 0.10 | 0.35 | 0.294864 | **0.569135** | 0.538265 |
| Long | 60 | 5 | 0 | 0.15 | 0.019152 | 0.177348 | **0.482121** |

The expected values are 0.295/0.569/0.538 and 0.019/0.177/0.482 within 0.001. Quick favors Nearby by 0.030870 over Farther. Long gives more weight to usable time and cloud, and lowers the drive cost. It favors Farther by 0.104487 over waiting 15 minutes and then driving to Farther, and by 0.304772 over leaving now for Nearby. Driving minutes are shown for both legs. Only the labelled 20:15 example charges outbound effort alone. The default outbound cap is 60 minutes and the default regret weight is zero.

The separate binary event requires ten uninterrupted minutes. Waiting 15 minutes before driving to Nearby leaves 20:50–20:55 (five minutes) and fails this goal. The delay can still have a positive v3 preference score. Removing Home evidence suppresses both usable-time and paired preference gain claims. Expired traces and traces received after the cutoff are rejected before scoring. Closing Nearby access excludes it. Lowering the outbound cap to 30 minutes excludes Farther with the same ingested snapshot.

Run from the repository root.

```sh
node --test poc/map/server/avalon/test_trip_{windows,options,limits,quality,ranking,view}.mjs
```

The component joins the [trip options](options/README.md), [hard limits](limits/README.md), [synthetic quality](quality/README.md) and [paired ranking](ranking/README.md). The test compares exact binary continuity and preset outcomes, checks both driving legs and replay identity across edits, and verifies access exclusions, cap exclusions, and stale, late and missing evidence.

V3 cloud-power scores are synthetic preferences. V4 decision claims require qualified paired logistics and instrument-specific observing evidence. Comparing this fixture establishes neither optical transmission nor observed forecast skill. Real access, multi-site continuity and matched home and away event evidence remain open. The immutable cache replay, API/browser integration, local edit timings and redacted screenshots are pending integration.
