"""Offline assembly checks, with an opt-in read-only retained-cache rerun."""

from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from fractions import Fraction as F
import json
import os
from socket import socket
import sqlite3
from struct import pack
from unittest import TestCase
from unittest.mock import patch

from m4.wn3.expanded import ExpandedIndex
from m4.wn3.trajectories import MEMBERS

from .event_geometry import EventSpec, PUBLIC_SITES, utc
from .test_object_geometry import FIELD, MID, RECEIPT
from .test_v4_detection import VISUAL, episode
from .v4_decision import EventEvidence, NativeCloud, Plan, ReplayCase, ReplayWorld, replay_decision
from .v4_detection import Object
from .v4_error import FIXED_SUITE, PayoffRange, SamplingPlan
from .v4_exposures import Margin, Segment, Session, Window
from .v4_margins import Burden, MassRange
from .v4_paths import PathModel
from .v4_worlds import Unknown, WorldKey


def settings(mode="continuous"):
    return {"version": 1,
            "timing": {"minimumContinuousSeconds": 600, "maxOutboundDriveSeconds": 3600, "mode": mode},
            "preferences": {"preferredDriveHours": 1, "switchHurdle": .15,
                            "prices": {"drive": .08, "excess": 0, "wait": 0, "regret": 0},
                            "legacySensitivity": {"strictness": 1, "goalMinutes": 20, "delayWeight": 0}},
            "assumptions": {"pathModels": ["stationary"]}}


def plans_for(event):
    def at(minutes):
        return event.start + timedelta(minutes=minutes)

    return (
        Plan("home", "st-johns", Session(Window(at(4), at(26)), 60, 60), at(4), at(60), 0, 0,
             access=True, exposure=at(9)),
        Plan("drive", "whitbourne", Session(Window(at(34), at(56)), 60, 60), at(4), at(90),
             1800, 1800, access=True, exposure=at(39)),
    )


def gap_request(lower=0, upper=1):
    start, cutoff = utc(MID), utc(RECEIPT)

    def at(minutes):
        return start + timedelta(minutes=minutes)

    event = Window(at(0), at(60))
    plans = plans_for(event)
    worlds = []
    for draw, first, last in (("early", 9, 21), ("late", 39, 51)):
        evidence = {}
        for plan in plans:
            site = PUBLIC_SITES[plan.site]
            spec = EventSpec(FIELD.identity.id, site, cutoff.isoformat(),
                             event.start.isoformat(), event.end.isoformat())
            intervals = []
            for left, right, value in ((0, first, -1), (first, last, 1), (last, 60, -1)):
                margin = Margin(value, value)
                intervals.append(Segment(Window(at(left), at(right)), margin, margin))
            captures = tuple(episode(spec, Window(at(begin), at(begin + 10)), "field", scenario=draw)
                             for begin in (9, 39))
            evidence[plan.id] = EventEvidence(spec, Object(FIELD, "field"), VISUAL, tuple(intervals), captures)
        worlds.append(ReplayWorld("one", draw, F(1, 2), evidence))
    run = cutoff - timedelta(hours=1)
    late = WorldKey(f"{run.isoformat()}/fixture", "joint", "one", "late", "absent")
    source = ReplayCase(tuple(worlds), {"one": 1}, (MassRange((late,), lower, upper),), reversal_draw="late")
    return dict(version=1, settings=settings(), run=run, revision="fixture", cutoff=cutoff,
                event=event, plans=plans, home="home", scenarios={"stationary": source})


def comparison(result, left="drive", right="home"):
    return next(row for row in result["comparisons"] if (row["candidate"], row["rival"]) == (left, right))


def native_result(index, *, run, revision, full_receipt, cell_ids, first, masses, early=None):
    cutoff = early or full_receipt
    event = Window(run + timedelta(hours=first), run + timedelta(hours=first + 1))
    native = NativeCloud(index, tuple(cell_ids), event, masses, {"stationary": PathModel("stationary")},
                         assume_cell_union=True)
    return replay_decision(version=1, settings=settings(), run=run, revision=revision,
                           cutoff=cutoff, event=event, plans=plans_for(event), home="home", native=native)


class DecisionTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(socket, "connect", side_effect=AssertionError("offline replay")))

    def test_gap_phase_is_calculated_from_timing_and_detection(self):
        result = replay_decision(**gap_request())
        self.assertEqual(result["status"], "abstain")
        self.assertEqual(comparison(result)["utility"], [-1.08, .92])
        self.assertEqual(result["reversals"][0]["massAtTie"], .54)
        bounded = replay_decision(**gap_request(F(3, 5), F(4, 5)))
        self.assertEqual(comparison(bounded)["utility"], [.12, .52])
        self.assertEqual((bounded["winner"], bounded["limitingRival"]), ("drive", "home"))
        self.assertFalse(bounded["clearsSwitchHurdle"])
        self.assertEqual(bounded["cases"]["stationary"]["missingMass"], 0)
        self.assertEqual({(r["outcome"], r["reason"], r["mode"])
                          for r in bounded["cases"]["stationary"]["detections"]},
                         {("pass", "criteria-met", "visual")})
        json.dumps(bounded, allow_nan=False)

    def test_simultaneous_sampling_allowance_removes_winner(self):
        request = gap_request(F(3, 5), F(4, 5))
        request["settings"]["preferences"]["preferredDriveHours"] = .75
        request["settings"]["preferences"]["prices"]["excess"] = .04
        estimates = {("stationary", vertex, a, b): payoff
                     for vertex, drive in (("lower", F(11, 100)), ("upper", F(51, 100)))
                     for a, b, payoff in (("drive", "home", drive), ("home", "drive", -drive))}
        plan = SamplingPlan(tuple(PayoffRange(key, F(-109, 100) if key[2] == "drive" else F(-91, 100),
                                               F(91, 100) if key[2] == "drive" else F(109, 100))
                                  for key in estimates), 500, F(1, 20), FIXED_SUITE)
        result = replay_decision(**request, sampling=(plan, [estimates] * 500))
        self.assertEqual(result["status"], "abstain")
        self.assertAlmostEqual(result["samplingAllowance"], .1324, places=4)
        self.assertLess(comparison(result)["adjustedLower"], 0)
        self.assertEqual(comparison(result)["utility"], [.11, .51])
        self.assertEqual(replay_decision(**request)["winner"], "drive")

    def test_same_trace_with_fixed_delayed_and_unavailable_episodes(self):
        request = gap_request(F(3, 5), F(4, 5))
        request["settings"] = settings("scheduled")
        source = request["scenarios"]["stationary"]
        home, drive = request["plans"]
        delayed = replace(drive, id="delayed", depart=drive.depart + timedelta(minutes=1),
                          outbound_seconds=1740, wait_seconds=60)
        drive = replace(drive, exposure=drive.exposure - timedelta(minutes=5))
        request["plans"] = (home, drive, delayed)
        worlds = []
        for row in source.worlds:
            evidence = row.evidence["drive"]
            if row.draw == "early":
                evidence = replace(evidence, episodes=())
            worlds.append(replace(row, evidence={**row.evidence, "delayed": evidence}))
        request["scenarios"]["stationary"] = replace(source, worlds=tuple(worlds))
        result = replay_decision(**request)
        self.assertEqual(result["winner"], "delayed")
        self.assertEqual(comparison(result, "delayed", "drive")["utility"],
                         [.6013333333333334, .8013333333333333])
        self.assertIn("schedule-or-clearance-failed", {r["reason"] for r in
                      result["cases"]["stationary"]["outcomeReasons"] if r["policy"] == "drive"})

        # Moving the start before certified setup fails even with a clear path.
        other = replace(delayed, session=Session(delayed.session.window, 360, 60))
        request["plans"] = (home, drive, other)
        self.assertEqual(replay_decision(**request)["winner"], "home")
        request["plans"] = (home, drive, replace(delayed, return_deadline=delayed.session.window.end))
        self.assertEqual(replay_decision(**request)["policies"]["delayed"], "return-deadline")

        # The qualifying late episode remains unknown when its optical inputs are unavailable.
        late = worlds[1]
        evidence = late.evidence["delayed"]
        late_episodes = tuple(replace(capture, segments=()) for capture in evidence.episodes)
        worlds[1] = replace(late, evidence={**late.evidence, "delayed": replace(evidence, episodes=late_episodes)})
        request["plans"] = (home, drive, delayed)
        request["scenarios"]["stationary"] = replace(source, worlds=tuple(worlds))
        missing = replay_decision(**request)
        self.assertIsNone(missing["winner"])
        self.assertEqual(missing["cases"]["stationary"]["policyMissingMass"]["delayed"], .5)
        self.assertIn("missing-optical-interval", {r["reason"] for r in
                      missing["cases"]["stationary"]["detections"]})

    def test_wrong_event_identity_is_rejected_before_known_timing_failure(self):
        request = gap_request()
        home, drive = request["plans"]
        request["plans"] = (home, replace(drive, exposure=drive.session.window.start))
        request["settings"] = settings("scheduled")
        source = request["scenarios"]["stationary"]
        early, late = source.worlds
        evidence = early.evidence["drive"]
        for spec in (replace(evidence.spec, cutoff_utc=evidence.spec.start_utc),
                     replace(evidence.spec, site=PUBLIC_SITES[home.site])):
            altered = replace(early, evidence={**early.evidence, "drive": replace(evidence, spec=spec)})
            request["scenarios"]["stationary"] = replace(source, worlds=(altered, late))
            with self.assertRaisesRegex(ValueError, "differs from the frozen schedule"):
                replay_decision(**request)

    def test_adaptive_complete_outcomes_keep_a_shared_unknown(self):
        request = gap_request()
        home, away = request["plans"]
        request["plans"] = (replace(home, adaptive=True), replace(away, adaptive=True))
        world = ReplayWorld("one", "one", 1, adaptive_outcomes={
            "home": (Unknown("shared"), Burden(0)), "drive": (Unknown("shared"), Burden(1)),
        })
        request["scenarios"]["stationary"] = ReplayCase((world,), {"one": 1}, domains={"shared": (0, 1)})
        result = replay_decision(**request)
        self.assertEqual(result["winner"], "home")
        self.assertEqual(comparison(result)["utility"], [-.08, -.08])
        self.assertEqual(result["cases"]["stationary"]["missingMass"], 1)

    def test_settings_replay_rechecks_the_whole_candidate_set(self):
        request = gap_request(.6, .8)
        request["settings"]["timing"]["maxOutboundDriveSeconds"] = 1200
        limited = replay_decision(**request)
        self.assertEqual(limited["policies"]["drive"], "outbound-cap")
        self.assertIsNone(limited["winner"])
        request["settings"]["timing"]["maxOutboundDriveSeconds"] = 3600
        self.assertEqual(replay_decision(**request)["winner"], "drive")
        request["settings"]["assumptions"]["pathModels"].append("strips")
        self.assertIsNone(replay_decision(**request)["winner"])


class NativeDecisionTests(TestCase):
    def test_native_adapter_synthetic_cutoff_and_expiry(self):
        from . import test_v4_cloud_inputs as fixture

        case = fixture.CloudInputTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        args = dict(run=fixture.RUN, revision=fixture.LONG, full_receipt=utc(fixture.lead(4)),
                    cell_ids=[cell["id"] for cell in case.cells], first=24, masses={0: F(1, 2), 63: F(1, 2)})
        with ExpandedIndex(case.path) as index:
            result = native_result(index, **args)
            self.assertEqual(result["support"]["pairedInputMass"], .5)
            self.assertEqual(result["support"]["frames"]["impossible"], 1)
            self.assertEqual(result["cases"]["stationary"]["missingMass"], 1)
            early = native_result(index, **args, early=utc(fixture.lead(3)))
            self.assertEqual(early["support"]["pairedInputMass"], 0)
            self.assertEqual(early["support"]["frames"]["missing"], 4)
            with self.assertRaisesRegex(ValueError, "strictly future"):
                native_result(index, **(args | {"first": 3}))
        case.metadata["expires"] = fixture.lead(6)
        case.set_metadata()
        with ExpandedIndex(case.path) as index:
            expired = native_result(index, **args)
        self.assertEqual(expired["support"]["frames"]["missing"], 8)
        self.assertEqual(expired["support"]["fieldGaps"], {"expired_parent": 32})
        self.assertIsNone(expired["winner"])

    def test_native_column_gate_feeds_detect_on_the_same_draw(self):
        from . import test_v4_cloud_inputs as fixture

        case = fixture.CloudInputTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        # Give the first member a compatible clear column at both towns and both hours.
        with closing(sqlite3.connect(case.path)) as db, db:
            for lead, field_name, values in db.execute(
                "SELECT lead, field, payload FROM samples WHERE lead IN (24, 25)"
            ).fetchall():
                db.execute("UPDATE samples SET payload=? WHERE lead=? AND field=?",
                           (pack("<2f", 0, 0) + values[8:], lead, field_name))
        start, end, cutoff = map(utc, (fixture.lead(24), fixture.lead(25), fixture.lead(4)))
        event = Window(start, end)
        field = replace(FIELD, epoch_utc=event.start.isoformat(), provenance=replace(
            FIELD.provenance, valid_start_utc=event.start.isoformat(),
            valid_end_utc=event.end.isoformat(), complete_receipt_utc=cutoff.isoformat(),
        ))
        plans = plans_for(event)

        def build_evidence(draw, draw_id, sites, candidates):
            self.assertEqual(draw.parent.member, 0)
            self.assertEqual(tuple(site.name for site in sites), tuple(p.site for p in candidates))
            result = {}
            for plan in candidates:
                spec = EventSpec(field.identity.id, PUBLIC_SITES[plan.site], cutoff.isoformat(),
                                 start.isoformat(), end.isoformat())
                capture = Window(plan.exposure, plan.exposure + timedelta(minutes=10))
                clear = Segment(event, Margin(1, 1), Margin(1, 1))
                result[plan.id] = EventEvidence(spec, Object(field, "field"), VISUAL, (clear,),
                                               (episode(spec, capture, "field", scenario=draw_id),))
            return result

        with ExpandedIndex(case.path) as index:
            native = NativeCloud(index, tuple(cell["id"] for cell in case.cells), event,
                                 {0: F(1, 2), 63: F(1, 2)}, {"stationary": PathModel("stationary")},
                                 assume_cell_union=True, evidence=build_evidence)
            result = replay_decision(version=1, settings=settings("scheduled"), run=fixture.RUN,
                                     revision=fixture.LONG, cutoff=cutoff, event=event,
                                     plans=plans, home="home", native=native)
        self.assertEqual(result["cases"]["stationary"]["missingMass"], .5)
        self.assertEqual(result["support"]["stationary"]["syntheticColumnMeanMass"],
                         {"pass": .5, "fail": 0, "unknown": .5})
        self.assertEqual({(row["policy"], row["reason"]) for row in result["cases"]["stationary"]["detections"]},
                         {("home", "criteria-met"), ("drive", "criteria-met")})

    def test_retained_full_pin(self):
        if os.environ.get("AVALON_CHECK_RETAINED") != "1":
            self.skipTest("opt-in read-only cache verification")
        with ExpandedIndex() as index:
            full, = [s for s in index.snapshots() if len(s["available_leads"]) == 360]
            args = dict(run=utc(full["run"]), revision=full["revision"], full_receipt=utc(full["receipt"]),
                        cell_ids=[cell["id"] for cell in full["cells"]], first=17,
                        masses=dict.fromkeys(MEMBERS, F(1, 64)))
            result = native_result(index, **args)
            self.assertEqual(result["support"]["pairedInputMass"], 36 / 64)
            self.assertEqual(result["support"]["pairedMissingMass"], 28 / 64)
            self.assertGreater(result["support"]["frames"]["impossible"], 0)
            self.assertEqual(result["cases"]["stationary"]["missingMass"], 1)
            self.assertIsNone(result["winner"])
            early = native_result(index, **args, early=args["run"])
            self.assertEqual(early["support"]["frames"]["missing"], 256)
            self.assertEqual(early["support"]["pairedMissingMass"], 1)
