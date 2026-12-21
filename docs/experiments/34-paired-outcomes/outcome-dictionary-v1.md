# Proposed outcome dictionary v1

Frozen fixture version: 1; synthetic only, 2026-12-21. This is a proposed contract, not an accepted shared interface.

| Field | Definition |
|---|---|
| decision_id, rule_version | One decision, frozen before evaluating any outcome. Refresh creates a new decision. |
| as_of_utc | Information cutoff; fixture 2027-01-10T00:00:00Z, displayed as 2027-01-09 20:30 America/St_Johns. |
| option_id | home or away; fixed site alias, departure, route, access and equipment/method. |
| scenario_id, parent_id, weight | Coherent joint trajectory across options and time; nonnegative finite weight; children preserve parent weight. Not independent observations. |
| ready_utc | Departure plus drive, parking, walking, setup and cooldown. |
| event_window_utc | Common future target window, intersected with readiness, access and return constraints. |
| return_by_utc | Common deadline 2027-01-10T04:30:00Z; observing end subtracts pack and return durations per option. |
| rule | Jupiter visual detection through fixed telescope T1 for ten uninterrupted usable minutes; detection is distinct from resolved belts. |
| successful_interval | Half-open interval within eligible window with continuous evidence meeting frozen quality criteria. Merge adjoining/overlapping valid intervals, never bridge known or unobserved gaps. |
| trip_outcome | success, failure or unknown. Known travel/gear failure can establish trip failure even with unknown sky. |
| weather_outcome | success, failure or unknown for the frozen sightline/quality rule; gear failure alone cannot establish weather failure. Exclude unsupported weather labels from weather-only complete-case denominators and report excluded weight. |
| reason | travel_failure, gear_failure, insufficient_continuous_interval, unobserved_sky, or achieved. Multiple causes allowed. |
| timely_setup | ready leaves at least ten minutes before eligible end; true, false or unknown. Necessary, not sufficient for success. |
| mode | visual_detection, camera_detection or resolved_detail; never substitute one for another. |
| evidence | synthetic, observer_record or independent_record; source ID, UTC coverage, method, equipment, health, quality, assessor and recorded time. |
| cost | Travel minutes, extra kilometres and usable minutes separately, never subtracted from probability without an explicitly frozen utility. |

A taken-trip observer record includes decision/rule IDs, actual departure/readiness/return, attempts, exposure or visual protocol, sensor health, continuous intervals and failure reasons. The unchosen-site record has a separate evidence ID, independent observer or instrument, concurrent coverage and the same target and compatible method. An all-sky camera does not establish telescope detail or visual detection. Without compatible independent evidence an unchosen site is unknown, even when the trip was skipped.

Freeze target, method, equipment, quality threshold, duration, options, eligibility, timing, weights, missingness policy and code/configuration revision before inspecting results. Thresholds here are logical fixture inputs; an operational visual protocol and detail/image thresholds remain unvalidated. Keep source release, actual availability and valid times separately; forecast evidence available after as_of cannot alter the decision. Outcome evidence is collected later and must remain separate from forecast inputs.
