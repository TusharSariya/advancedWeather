"""Replay shared synthetic moving layers and compare observation cadences."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from itertools import pairwise
import json
from random import Random

from poc.map.server.avalon.v4_exposures import (
    Margin,
    Outcome,
    Segment,
    Session,
    Window,
    choose_exposure,
    clearance,
    score_exposure,
    score_recording,
)


SEED = 727
PARENT = "synthetic/google/wn3/2030-01-01T00:00:00Z/fixture-v1/a"
PARENT_MASS = Fraction(1, 4)
DRAW_COUNT = 4
NATIVE_SECONDS = 3600
EVENT_SECONDS = 120
EXPOSURE_SECONDS = 60
CONTACT = 24
ORIGIN = datetime(2030, 1, 1, 1, tzinfo=timezone.utc)
# Synthetic along-flow offsets expressed as travel seconds at 10 m/s.
TOWNS = {"st-johns": 0, "whitbourne": 40}
CADENCES = (60, 10, 1)
DRAW_MASS = PARENT_MASS / DRAW_COUNT


def at(second):
    return ORIGIN + timedelta(seconds=second)


WINDOW = Window(at(0), at(EVENT_SECONDS))
SESSION = Session(WINDOW)
CHOICE = choose_exposure(WINDOW, ORIGIN, ())


def realization(rng, replicate):
    """Return low/high along-flow strip bounds in travel-second units."""
    if replicate == 0:
        high = rng.randrange(84, 108)
        return {"low": (23, 25), "high": (high, high + 5)}
    low = rng.randrange(12, 56)
    high = rng.randrange(54, 109)
    return {
        "low": (low, low + rng.randrange(2, 8)),
        "high": (high, high + rng.randrange(3, 10)),
    }


def is_clear(layers, second):
    return all(not left <= second < right for left, right in layers.values())


def segments(layers, cuts):
    for start, end in pairwise(sorted(cuts)):
        margin = Margin(1, 1) if is_clear(layers, start) else Margin(-1, -1)
        yield Segment(Window(at(start), at(end)), margin, margin)


def score(path):
    all_runs = clearance(WINDOW, (path,))
    with_contact = clearance(WINDOW, (path,), contacts=(at(CONTACT),))
    longest = score_recording(all_runs, SESSION, EXPOSURE_SECONDS)
    exposure = score_exposure(with_contact, SESSION, EXPOSURE_SECONDS, CHOICE)
    openings = []
    for span in all_runs.intervals:
        if span.outcome != Outcome.PASS:
            continue
        left, right = int(span.start), int(span.end)
        if openings and openings[-1][1] == left:
            openings[-1][1] = right
        else:
            openings.append([left, right])
    return {
        "clear_runs_s": openings,
        "longest_guaranteed_s": int(longest.guaranteed_seconds),
        "longest_possible_s": int(longest.possible_seconds),
        "contact": with_contact.contacts[0][1].value,
        "exposure": exposure.value,
    }


def town_trace(layers, delay):
    layers = {name: (left + delay, right + delay) for name, (left, right) in layers.items()}
    model_cuts = {0, EVENT_SECONDS}
    model_cuts.update(
        edge for strip in layers.values() for edge in strip if 0 < edge < EVENT_SECONDS
    )
    trace = {"exact_model": score(tuple(segments(layers, model_cuts)))}
    # Native snapshots alone cover no spans. The initial sample is clear
    # in every fixture, and the positive-duration goal remains unknown.
    assert is_clear(layers, 0)
    trace["native_points"] = score(())
    trace["native_points"]["snapshots"] = {
        str(second): is_clear(layers, second) for second in (0, NATIVE_SECONDS)
    }
    trace["native_persistence"] = score(tuple(segments(layers, (0, EVENT_SECONDS))))
    for cadence in CADENCES:
        cuts = range(0, EVENT_SECONDS + 1, cadence)
        trace[f"{cadence}s"] = score(tuple(segments(layers, cuts)))
    modes = ("native_persistence", *(f"{cadence}s" for cadence in CADENCES), "exact_model")
    trace["sensitivity"] = {
        field: "unresolved" if len({trace[mode][field] for mode in modes}) > 1 else "stable"
        for field in ("contact", "exposure")
    }
    return trace


def conditional_survival(tile_km):
    # A 10 m/s flow moves 6 km in 600 s. Uniform starting phase gives
    # probabilities 1-r and r for crossing k and k+1 boundaries.
    clear = Fraction(4, 5)
    distance = Fraction(6, tile_km)
    whole = int(distance)
    remainder = distance - whole
    return clear ** (whole + 1) * (1 - remainder + remainder * clear)


def run(seed):
    rng = Random(seed)
    draws = []
    for replicate in range(DRAW_COUNT):
        layers = realization(rng, replicate)
        towns = {town: town_trace(layers, delay) for town, delay in TOWNS.items()}
        draws.append({
            "id": f"{PARENT}/draw-{replicate}",
            "mass": float(DRAW_MASS),
            "moving_strips": layers,
            "towns": towns,
        })

    summary = {}
    for mode in ("native_points", "native_persistence", "60s", "10s", "1s", "exact_model"):
        joint = {field: defaultdict(Fraction) for field in ("contact", "exposure")}
        longest = {town: [] for town in TOWNS}
        for draw in draws:
            sites = [trace[mode] for trace in draw["towns"].values()]
            for field, masses in joint.items():
                masses["/".join(site[field] for site in sites)] += DRAW_MASS
            for town, site in zip(TOWNS, sites):
                longest[town].append(site["longest_guaranteed_s"])
        summary[mode] = {field: dict(masses) for field, masses in joint.items()}
        summary[mode]["longest_guaranteed_s"] = longest
    unresolved = {field: defaultdict(Fraction) for field in ("contact", "exposure")}
    for draw in draws:
        for field, masses in unresolved.items():
            pattern = "/".join(site["sensitivity"][field] for site in draw["towns"].values())
            masses[pattern] += DRAW_MASS
    return {
        "evidence": "synthetic",
        "seed": seed,
        "utc_start": ORIGIN.isoformat(),
        "town_order": list(TOWNS),
        "native_cadence_s": NATIVE_SECONDS,
        "event_s": EVENT_SECONDS,
        "required_exposure_s": [0, EXPOSURE_SECONDS],
        "required_contact_s": CONTACT,
        "parent_id": PARENT,
        "parent_mass": float(PARENT_MASS),
        "draws": draws,
        "summaries": summary,
        "joint_resolution": unresolved,
        "conditional_tile_survival": {
            f"{width}_km": conditional_survival(width) for width in (1, 12)
        },
    }


def verify(result):
    assert result == run(SEED)
    assert result["draws"] != run(SEED + 1)["draws"]
    assert all(draw["mass"] == 0.0625 for draw in result["draws"])
    assert sum(draw["mass"] for draw in result["draws"]) == result["parent_mass"]
    for entry in result["summaries"].values():
        assert sum(entry["contact"].values()) == PARENT_MASS
        assert sum(entry["exposure"].values()) == PARENT_MASS
    first = result["draws"][0]["towns"]
    home = first["st-johns"]
    inland = first["whitbourne"]
    assert home["native_points"]["exposure"] == "unknown"
    for mode in ("native_persistence", "60s", "10s"):
        assert home[mode]["exposure"] == home[mode]["contact"] == "pass"
    assert home["1s"] == home["exact_model"]
    assert home["1s"]["clear_runs_s"][0][1] == 23
    assert home["1s"]["clear_runs_s"][1][0] == 25
    assert home["1s"]["exposure"] == home["1s"]["contact"] == "fail"
    assert home["sensitivity"] == {"exposure": "unresolved", "contact": "unresolved"}
    assert inland["1s"]["clear_runs_s"][:2] == [[0, 63], [65, 120]]
    assert inland["1s"]["exposure"] == inland["1s"]["contact"] == "pass"
    assert result["conditional_tile_survival"] == {
        "1_km": Fraction("0.2097152"),
        "12_km": Fraction("0.72"),
    }


if __name__ == "__main__":
    result = run(SEED)
    verify(result)
    print(json.dumps(result, default=float, indent=2))
