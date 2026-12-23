"""Synthetic clearance and exposure fixtures for issue #742."""

from datetime import datetime, timedelta, timezone
from fractions import Fraction
from unittest import TestCase
from zoneinfo import ZoneInfo

from .v4_exposures import (
    Margin,
    Observation,
    Outcome,
    Segment,
    Session,
    Trigger,
    Window,
    choose_exposure,
    clearance,
    score_exposure,
    score_recording,
)


START = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)


def at(seconds):
    return START + timedelta(seconds=seconds)


def segment(start, end, lower_start, lower_end, upper_start=None, upper_end=None):
    return Segment(
        Window(at(start), at(end)),
        Margin(lower_start, lower_start if upper_start is None else upper_start),
        Margin(lower_end, lower_end if upper_end is None else upper_end),
    )


def ridge(center):
    tip = Fraction(-1, 10)
    return (
        segment(0, center, Fraction(str(center)) + tip, tip),
        segment(center, 1200, tip, 1200 - Fraction(str(center)) + tip),
    )


class ExposureTest(TestCase):
    def setUp(self):
        self.event = Window(at(0), at(1200))
        self.session = Session(self.event)

    def test_ridges_distinguish_continuous_recording_from_one_fixed_exposure(self):
        first, second = ridge(300.5), ridge(900.5)
        self.assertTrue(all(
            abs(i - center) >= 0.1
            for i in range(1201) for center in (300.5, 900.5)
        ))
        paths = [clearance(self.event, (path,)) for path in (first, second)]
        results = [score_recording(path, self.session, 600) for path in paths]
        self.assertEqual([result.outcome for result in results], [Outcome.PASS] * 2)
        self.assertEqual(
            [result.guaranteed_seconds for result in results],
            [Fraction("899.4"), Fraction("900.4")],
        )
        self.assertTrue(all(result.guaranteed_seconds == result.possible_seconds for result in results))

        common = score_recording(clearance(self.event, (first, second)), self.session, 600)
        self.assertEqual(common.guaranteed_seconds, Fraction("599.8"))
        self.assertEqual(common.possible_seconds, Fraction("599.8"))
        self.assertEqual(common.outcome, Outcome.FAIL)
        choice = choose_exposure(self.event, at(0))
        self.assertEqual(
            [score_exposure(path, self.session, 600, choice) for path in paths],
            [Outcome.FAIL, Outcome.PASS],
        )

    def test_contacts_are_evaluated_exactly_and_split_intervals(self):
        first, second = ridge(300.5), ridge(900.5)
        paths = [clearance(self.event, (path,), contacts=(at(300.5),)) for path in (first, second)]
        self.assertEqual([path.contacts[0][1] for path in paths], [Outcome.FAIL, Outcome.PASS])
        self.assertTrue(all(Fraction("300.5") in [span.end for span in path.intervals] for path in paths))
        self.assertEqual(
            [score_recording(path, self.session, 600).outcome for path in paths],
            [Outcome.FAIL, Outcome.PASS],
        )

        crossing = clearance(self.event, (first,), contacts=(at(300.4),))
        self.assertEqual(crossing.contacts[0][1], Outcome.PASS)
        outside = choose_exposure(self.event, at(900))
        self.assertEqual(score_exposure(paths[1], self.session, 100, outside), Outcome.FAIL)

    def test_mask_and_bounded_threshold_do_not_certify_continuity(self):
        path = clearance(
            self.event, ((segment(0, 590, 1, 1), segment(610, 1200, 1, 1)),)
        )
        result = score_recording(path, self.session, 600)
        self.assertEqual((result.guaranteed_seconds, result.possible_seconds), (590, 1200))
        self.assertEqual(result.outcome, Outcome.UNKNOWN)
        start = choose_exposure(self.event, at(0))
        self.assertEqual(score_exposure(path, self.session, 600, start), Outcome.UNKNOWN)
        self.assertEqual(score_exposure(path, self.session, 590, start), Outcome.PASS)

        bounded = clearance(self.event, ((segment(0, 1200, -1, 1, 1, 1),),))
        result = score_recording(bounded, self.session, 601)
        self.assertEqual((result.guaranteed_seconds, result.possible_seconds), (600, 1200))
        self.assertEqual(result.outcome, Outcome.UNKNOWN)

        masked_contact = clearance(self.event, ((),), contacts=(at(5),))
        self.assertEqual(masked_contact.contacts[0][1], Outcome.UNKNOWN)
        self.assertEqual(score_recording(masked_contact, self.session, 600).outcome, Outcome.UNKNOWN)

    def test_operational_window_and_exact_dated_join(self):
        path = clearance(self.event, ((segment(0, 1200, 1, 1),),))
        local = at(100).astimezone(ZoneInfo("America/St_Johns"))
        self.assertEqual(local.date().isoformat(), "2026-12-22")
        session = Session(Window(local, at(1100)), 100, 200)
        self.assertEqual(score_recording(path, session, 701).outcome, Outcome.FAIL)
        start = choose_exposure(self.event, at(200))
        self.assertEqual(score_exposure(path, session, 700, start), Outcome.PASS)
        self.assertEqual(score_exposure(path, session, 701, start), Outcome.FAIL)
        self.assertEqual(score_exposure(path, session, 700, choose_exposure(self.event, local)), Outcome.FAIL)
        no_time = Session(self.event, 600, 601)
        self.assertEqual(score_recording(path, no_time, 1).outcome, Outcome.FAIL)

    def test_observed_history_controls_trigger_even_when_hidden_paths_differ(self):
        policy = Trigger((at(0), at(300.5)), "start", 1, at(305))
        late_first = Observation("start", at(10), at(301), at(1000))
        late_second = Observation("wait", at(12), at(302), at(1000))
        first = choose_exposure(self.event, policy, (late_first,))
        second = choose_exposure(self.event, policy, (late_second,))
        self.assertEqual(first, second)
        self.assertEqual(first.start, 305)
        self.assertEqual(first.reason, "fallback")
        self.assertEqual(first.checks, ((at(0), None), (at(300.5), None)))

        path_first = clearance(self.event, (ridge(300.5),))
        path_second = clearance(self.event, (ridge(900.5),))
        self.assertEqual(score_exposure(path_first, self.session, 600, first), Outcome.PASS)
        self.assertEqual(score_exposure(path_second, self.session, 600, second), Outcome.FAIL)

        stale = Observation("start", at(10), at(20), at(300.5))
        self.assertEqual(choose_exposure(self.event, policy, (stale,)), first)
        fresh = Observation("start", at(300), at(300.5), at(400))
        triggered = choose_exposure(self.event, policy, (late_second, fresh))
        self.assertEqual(triggered.start, Fraction("301.5"))
        self.assertEqual(triggered.reason, "triggered")
        self.assertEqual(triggered.checks[-1][1], fresh)
        no_fallback = choose_exposure(self.event, Trigger((at(0),), "start"))
        self.assertEqual(score_exposure(path_first, self.session, 600, no_fallback), Outcome.FAIL)

    def test_rejects_malformed_inputs(self):
        invalid = (
            lambda: Window(at(1), at(0)),
            lambda: Window(datetime(2026, 12, 23), at(100)),
            lambda: Margin(1, 0),
            lambda: Margin(float("nan"), 0),
            lambda: Margin(0, True),
            lambda: clearance(self.event, ()),
            lambda: clearance(self.event, ((segment(-1, 10, 1, 1),),)),
            lambda: clearance(self.event, ((segment(0, 10, 1, 1), segment(9, 11, 1, 1)),)),
            lambda: clearance(self.event, ((),), contacts=(at(20), at(10))),
            lambda: clearance(self.event, ((),), contacts=(at(1200),)),
            lambda: Session(self.event, -1),
            lambda: score_recording(clearance(self.event, ((),)), self.session, 0),
            lambda: Trigger((at(1), at(1)), "start"),
            lambda: Trigger((at(1),), "start", fallback=at(0)),
            lambda: Observation("start", at(10), at(0), at(20)),
        )
        for case in invalid:
            with self.subTest(case=case), self.assertRaises(ValueError):
                case()
