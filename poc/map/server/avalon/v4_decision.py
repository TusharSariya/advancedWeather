"""Offline, server-side assembly of pinned v4 observing decisions."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from itertools import permutations
from math import prod

from .timeline_index import stamp
from .v4_cloud_inputs import read_cloud_inputs
from .v4_detection import Episode, detect
from .v4_error import evaluate_exact, evaluate_sample
from .v4_exposures import Outcome, Session, Trigger, Window, choose_exposure, clearance, score_exposure, score_recording
from .v4_margins import Burden, Case, MassRange, Prices, compare_margins
from .v4_worlds import PolicyOutcome, Unknown, World, WorldKey, join_worlds


MODEL_KINDS = {
    "stationary": "stationary", "advected": "advected",
    "advected-wide": "advected", "strips": "strips",
}
MAX_COMPLETIONS = 1024


@dataclass(frozen=True)
class Plan:
    """Browser-qualified schedule, containing only opaque IDs and timing summaries."""

    id: str
    site: str
    session: Session
    depart: datetime
    return_deadline: datetime
    outbound_seconds: int
    return_seconds: int
    wait_seconds: int = 0
    access: bool | None = None
    exposure: object = None
    adaptive: bool = False


@dataclass(frozen=True)
class EventEvidence:
    """Server-qualified evidence for one policy on one path."""

    spec: object
    goal: object
    equipment: object
    segments: tuple
    episodes: tuple[Episode, ...]
    contacts: tuple = ()
    recording_complete: bool = False
    observations: tuple = ()
    shared_unknown: str | None = None


@dataclass(frozen=True, repr=False)
class ReplayWorld:
    member: str
    draw: str
    mass: object
    evidence: dict[str, EventEvidence] = field(default_factory=dict)
    signal: str = "absent"
    adaptive_outcomes: dict[str, tuple[object, Burden]] = field(default_factory=dict)
    cloud_checks: dict = field(default_factory=dict)


@dataclass(frozen=True, repr=False)
class ReplayCase:
    worlds: tuple[ReplayWorld, ...]
    member_weights: dict
    mass_ranges: tuple[MassRange, ...] | None = None
    domains: dict = field(default_factory=dict)
    compatible: tuple | None = None
    reversal_draw: str | None = None


@dataclass(frozen=True, repr=False)
class NativeCloud:
    index: object
    cell_ids: tuple
    bracket: Window
    member_masses: dict
    models: dict
    assume_cell_union: bool = False
    seed: int = 794
    replicates: int = 1
    evidence: object = None


def _amount(value, *, positive=False):
    if type(value) not in (int, float, Fraction):
        raise ValueError("expected a finite nonnegative amount")
    amount = Fraction(str(value))
    if amount < 0 or (positive and amount == 0):
        raise ValueError("expected a nonnegative amount, positive where required")
    return amount


def _settings(settings):
    if type(settings["version"]) is not int or settings["version"] != 1:
        raise ValueError("unsupported observer settings version")
    timing = settings["timing"]
    preferences = settings["preferences"]
    mode = timing["mode"]
    if mode not in ("continuous", "scheduled"):
        raise ValueError("unsupported observing timing mode")
    models = tuple(settings["assumptions"]["pathModels"])
    if not models or len(set(models)) != len(models) or set(models) - MODEL_KINDS.keys():
        raise ValueError("expected distinct supported model IDs")
    preferred = _amount(preferences["preferredDriveHours"])
    raw = preferences["prices"]
    prices = None if raw is None else Prices(
        preferred, **{key: _amount(raw[key]) for key in ("drive", "excess", "wait", "regret")},
    )
    return (mode, _amount(timing["minimumContinuousSeconds"], positive=True),
            _amount(timing["maxOutboundDriveSeconds"]), models, preferred, prices,
            _amount(preferences["switchHurdle"]))


def _plan_status(plan, event, cutoff, cap):
    if plan.access is not None and type(plan.access) is not bool:
        raise ValueError("expected three-state plan access")
    if type(plan.adaptive) is not bool:
        raise ValueError("expected an explicit adaptive policy flag")
    if plan.adaptive:
        # #747 qualifies the full schedule and burden separately for each branch.
        return "feasible" if plan.access is True else ("excluded" if plan.access is False else "unresolved")
    times = (plan.outbound_seconds, plan.return_seconds, plan.wait_seconds)
    if any(type(seconds) is not int or seconds < 0 for seconds in times):
        raise ValueError("expected nonnegative whole schedule seconds")
    depart, deadline = _utc(plan.depart), _utc(plan.return_deadline)
    arrive = depart + timedelta(seconds=plan.outbound_seconds)
    home_again = plan.session.window.end + timedelta(seconds=plan.return_seconds)
    if plan.access is False:
        return "access-denied"
    if plan.outbound_seconds > cap:
        return "outbound-cap"
    if depart < cutoff or arrive > plan.session.window.start:
        return "outbound-schedule"
    if isinstance(plan.exposure, Trigger) and any(at < depart for at in plan.exposure.checks):
        return "trigger-before-policy-start"
    if home_again > deadline:
        return "return-deadline"
    if not event.start <= plan.session.window.start < plan.session.window.end <= event.end:
        return "outside-event"
    return "feasible" if plan.access else "unresolved"


def _utc(value):
    if isinstance(value, datetime):
        value = value.isoformat()
    return stamp(value)


def _score(plan, world, event, cutoff, mode, duration):
    if plan.adaptive:
        if plan.id not in world.adaptive_outcomes:
            raise ValueError("adaptive replay requires a complete qualified outcome and burden per world")
        quality, burden = world.adaptive_outcomes[plan.id]
        return quality, burden, "adaptive-outcome", ()
    burden = Burden(Fraction(plan.outbound_seconds + plan.return_seconds, 3600),
                    Fraction(plan.wait_seconds, 3600))
    evidence = world.evidence.get(plan.id)
    if evidence is not None:
        spec = evidence.spec
        if (_utc(spec.start_utc), _utc(spec.end_utc), _utc(spec.cutoff_utc), spec.site.id) != (
            event.start, event.end, cutoff, plan.site,
        ):
            raise ValueError("event evidence differs from the frozen schedule")
    clear = clearance(event, (evidence.segments if evidence else (),),
                      contacts=evidence.contacts if evidence else ())
    coverage = score_recording(clear, plan.session, duration)
    if mode == "scheduled" and plan.exposure is None:
        return None, burden, "exposure-rule-unavailable", ()
    if mode == "scheduled":
        choice = choose_exposure(event, plan.exposure, evidence.observations if evidence else ())
        state = score_exposure(clear, plan.session, duration, choice)
        candidates = () if choice.start is None else (choice.start,)
    else:
        state = coverage.outcome
        candidates = None
    if state == Outcome.FAIL:
        return 0, burden, "schedule-or-clearance-failed", ()
    if evidence is None:
        return None, burden, "event-evidence-unavailable", ()
    records = []
    for episode in evidence.episodes:
        if episode.scenario_id != world.draw or episode.site_id != plan.site:
            raise ValueError("episode differs from its pinned world or policy site")
        offset = _seconds(episode.window.start - event.start)
        if episode.window.seconds != duration or (candidates is not None and offset not in candidates):
            continue
        timing = score_exposure(clear, plan.session, duration, choose_exposure(event, episode.window.start))
        if timing == Outcome.FAIL:
            continue
        result = detect(spec, evidence.goal, episode, evidence.equipment, clear, now=cutoff)
        outcome, reason = result.outcome, result.reason
        cloud = world.cloud_checks.get((plan.id, episode.window))
        if outcome != Outcome.FAIL and cloud in (Outcome.FAIL, Outcome.UNKNOWN):
            outcome, reason = cloud, "conditional-cloud-" + cloud.value
        records.append((outcome, reason, result.mode))
        if outcome == Outcome.PASS and timing == Outcome.PASS:
            return 1, burden, "detected", tuple(records)
    complete = evidence.recording_complete if candidates is None else bool(records)
    if complete and all(outcome == Outcome.FAIL for outcome, _, _ in records):
        return 0, burden, "event-detection-failed", tuple(records)
    return None, burden, "event-detection-unresolved", tuple(records)


def _seconds(delta):
    return Fraction(delta // timedelta(microseconds=1), 1_000_000)


def _native_cases(native, run, revision, cutoff, event, selected, plans):
    bracket = native.bracket
    if type(native.seed) is not int or type(native.replicates) is not int or native.replicates <= 0:
        raise ValueError("expected an integer seed and positive replicate count")
    if not cutoff < bracket.start <= event.start < event.end <= bracket.end:
        raise ValueError("native hourly bracket must be strictly future and cover the event")
    if bracket.end - bracket.start != timedelta(hours=1):
        raise ValueError("native regional replay requires two adjacent hourly frames")
    batch = read_cloud_inputs(
        native.index, run=run.isoformat(), revision=revision, cutoff=cutoff.isoformat(),
        cell_ids=native.cell_ids, start=bracket.start.isoformat(), end=bracket.end.isoformat(),
        member_masses=native.member_masses, assume_cell_union=native.assume_cell_union,
    )
    paired = Counter(frame.member for frame in batch.frames if frame.status == "eligible")
    mass = sum(member.mass for member in batch.members if paired[member.member] == 4)
    gaps = Counter(reason for frame in batch.frames for reason in frame.field_gaps if reason)
    support = {"frames": batch.counts(), "fieldGaps": dict(gaps), "pairedInputMass": float(mass),
               "pairedMissingMass": float(1 - mass)}
    if batch.receipt is None:
        support["availability"] = "unavailable-at-cutoff-or-expired"
    retention_expired = batch.expires is not None and _utc(batch.expires) <= max(
        event.end, datetime.now(timezone.utc),
    )
    if retention_expired:
        support["availability"] = "expires-before-event-completes"
        mass = 0
    cases = {}
    for model in selected:
        if model not in native.models:
            continue
        model_spec = native.models[model]
        if model_spec.kind != MODEL_KINDS[model]:
            raise ValueError("path model differs from its selected model ID")
        rows = []
        member_weights = {str(m.member): m.mass for m in batch.members}
        cloud = Counter()
        if retention_expired:
            rows = [ReplayWorld(member, f"{member}/{replicate}", weight / native.replicates)
                    for member, weight in member_weights.items() for replicate in range(native.replicates)]
        for draw in () if retention_expired else batch.paths(model_spec, seed=native.seed, replicates=native.replicates):
            member = draw.parent.member
            draw_id = f"{member}/{draw.replicate}"
            evidence, checks = {}, {}
            if mass and paired[member] == 4:
                for site in batch.sites:
                    status = draw.clear_window(site.name, event.start.isoformat(), event.end.isoformat(),
                                               site.center_km, site.center_km)
                    cloud[status] += draw.mass
                if native.evidence is not None:
                    evidence = native.evidence(draw, draw_id, batch.sites, plans)
                    sites = {site.name: site for site in batch.sites}
                    for plan in plans:
                        if plan.id not in evidence:
                            continue
                        site = sites.get(plan.site)
                        for episode in evidence[plan.id].episodes:
                            checks[plan.id, episode.window] = Outcome.UNKNOWN if site is None else Outcome(
                                draw.clear_window(site.name, episode.window.start.isoformat(),
                                                  episode.window.end.isoformat(), site.center_km, site.center_km),
                            )
            rows.append(ReplayWorld(str(member), draw_id, draw.mass, evidence, cloud_checks=checks))
        support[model] = {
            "parameters": {"kind": model_spec.kind, "widthKm": float(model_spec.width_km),
                           "velocityKmPerSecond": list(map(float, model_spec.velocity_km_s)),
                           "stripNormal": list(map(float, model_spec.strip_normal)),
                           "seed": native.seed, "replicates": native.replicates},
            "syntheticColumnMeanMass": {
                outcome.value: float(cloud[outcome.value] / 2 + (1 - mass if outcome is Outcome.UNKNOWN else 0))
                for outcome in Outcome
            },
        }
        cases[model] = ReplayCase(tuple(rows), member_weights)
    return cases, support


def _join(snapshot, source, plans, event, cutoff, mode, duration):
    weights, outcomes, burdens = [], [], {}
    domains = dict(source.domains)
    reasons, detections = Counter(), Counter()
    for i, row in enumerate(source.worlds):
        key = WorldKey(snapshot, "joint", row.member, row.draw, row.signal)
        weights.append(World(key, row.mass))
        for plan in plans:
            quality, burden, reason, trace = _score(plan, row, event, cutoff, mode, duration)
            if quality is None:
                evidence = row.evidence.get(plan.id)
                shared = evidence.shared_unknown if evidence else None
                if shared is not None and (not shared or shared.startswith("missing/")):
                    raise ValueError("shared unknown requires a nonempty ID outside the missing/ namespace")
                name = shared or f"missing/{i}/{plan.id}"
                domains.setdefault(name, (0, 1))
                quality = Unknown(name)
            outcomes.append(PolicyOutcome(key, plan.id, quality))
            burdens[key, plan.id] = burden
            reasons[plan.id, reason] += 1
            for outcome, detail, method in trace:
                detections[plan.id, outcome.value, detail, method] += 1
    worlds = join_worlds(snapshot, tuple(p.id for p in plans), weights, outcomes,
                         source.member_weights, domains, compatible=source.compatible)
    evidence = {
        "worlds": len(weights),
        "missingMass": float(worlds.unknown_weight()),
        "policyMissingMass": {p.id: float(worlds.unknown_weight(p.id)) for p in plans},
        "pairMissingMass": [{"candidate": a, "rival": b, "mass": float(worlds.unknown_weight(a, b))}
                            for a, b in permutations(worlds.policies, 2)],
        "outcomeReasons": [{"policy": p, "reason": r, "count": n} for (p, r), n in reasons.items()],
        "detections": [{"policy": p, "outcome": o, "reason": r, "mode": m, "count": n}
                       for (p, o, r, m), n in detections.items()],
    }
    count = len(source.compatible) if source.compatible is not None else prod(map(len, domains.values()))
    return Case(worlds, burdens, source.mass_ranges), evidence, count


def _bounds(value):
    return None if value is None else [float(value.low.value), float(value.high.value)]


def _reversals(cases, sources, home, prices):
    """Two-world affine mass threshold, while holding the world payoffs fixed."""
    if prices is None:
        return []
    results = []
    for name, case in cases.items():
        draw = sources[name].reversal_draw
        rows = case.worlds.worlds
        if (draw is None or len(rows) != 2 or len({row.key.member for row in rows}) != 1
                or any(isinstance(q, Unknown) for row in rows for q in row.qualities)):
            continue
        group = tuple(row.key for row in rows if row.key.latent_draw == draw)
        if len(group) != 1:
            raise ValueError("reversal draw must select exactly one of the two worlds")
        endpoints = [
            compare_margins({name: Case(case.worlds, case.burdens, (MassRange(group, w, w),))},
                            home=home, prices=prices)
            for w in (0, 1)
        ]
        for pair, comparison in endpoints[0].comparisons.items():
            a = comparison.utility.low.value
            b = endpoints[1].comparisons[pair].utility.low.value
            if a != b and 0 <= (threshold := -a / (b - a)) <= 1:
                results.append({"case": name, "candidate": pair[0], "rival": pair[1],
                                "massAtTie": float(threshold),
                                "positiveAbove": b > a})
    return results


def replay_decision(*, version, settings, run, revision, cutoff, event, plans, home,
                    scenarios=None, native=None, numerical_error=0, sampling=None):
    """Compose the merged solvers and emit aggregate, JSON-safe decision evidence."""
    if type(version) is not int or version != 1 or (native is None) == (scenarios is None):
        raise ValueError("expected decision version 1 and one scenario source")
    run, cutoff = _utc(run), _utc(cutoff)
    if not run <= cutoff < event.start or not isinstance(revision, str) or not revision.strip():
        raise ValueError("expected a pinned run, decision cutoff and strictly future event")
    mode, duration, cap, selected, preferred, prices, hurdle = _settings(settings)
    numerical = _amount(numerical_error)
    plans = tuple(plans)
    if any(not isinstance(p.id, str) or not p.id.strip() for p in plans):
        raise ValueError("expected opaque policy IDs")
    if len({p.id for p in plans}) != len(plans) or home not in {p.id for p in plans}:
        raise ValueError("expected distinct policies including home")
    statuses = {p.id: _plan_status(p, event, cutoff, cap) for p in plans}
    eligible = tuple(p for p in plans if statuses[p.id] == "feasible")
    unresolved = [f"policy/{p.id}" for p in plans if statuses[p.id] == "unresolved"]
    evidence = {}
    if native is not None:
        scenarios, evidence = _native_cases(native, run, revision, cutoff, event, selected, eligible)
    result = {"version": 1, "status": "abstain", "evidenceScope": (
        "conditional-native-cloud-simulation" if native is not None else "declared-finite-scenarios"),
        "policies": statuses, "support": evidence, "cases": {}, "comparisons": [],
        "winner": None, "limitingRival": None, "adjustedMargin": None, "switchHurdle": float(hurdle),
        "clearsSwitchHurdle": None, "numericalAllowance": float(numerical),
        "samplingAllowance": 0, "reversals": [], "abstentions": unresolved,
        "frontier": [], "expected": {}, "bottlenecks": {}}
    if statuses[home] != "feasible":
        unresolved.append("home-policy-unavailable")
        return result
    cases = {}
    for name in selected:
        if name not in scenarios:
            unresolved.append(f"uncovered-model/{name}")
            continue
        case, stats, completions = _join(f"{run.isoformat()}/{revision}", scenarios[name],
                                         eligible, event, cutoff, mode, duration)
        result["cases"][name] = stats
        if completions > MAX_COMPLETIONS:
            unresolved.append(f"completion-budget/{name}")
            continue
        cases[name] = case
    evaluation = evaluate_exact(cases, home=home, prices=prices, preferred_drive=preferred,
                                switch_hurdle=hurdle, numerical_error=numerical,
                                unresolved=tuple(unresolved))
    margins = evaluation.margins
    allowance = Fraction(0)
    if sampling is not None:
        sampling_plan, rows = sampling
        sampled = evaluate_sample(sampling_plan, rows, numerical_error=numerical)
        expected = {(name, *pair) for name in cases for pair in permutations((p.id for p in eligible), 2)}
        if prices is None or {(key[0], *key[2:]) for key in sampled} != expected or not expected:
            raise ValueError("sampling must cover every priced case and directed comparison")
        # The finite baseline must be no higher than the sampled vertex means.
        for name, case in cases.items():
            local = compare_margins({name: case}, home=home, prices=prices, preferred_drive=preferred)
            if not local.comparisons:
                raise ValueError("sampling requires a feasible finite comparison library")
            for (label, _, left, right), estimate in sampled.items():
                if label == name and estimate.mean < local.comparisons[left, right].utility.low.value:
                    raise ValueError("sample mean is below the finite reference lower margin")
        allowance = max(estimate.simulation_allowance for estimate in sampled.values())
        margins = compare_margins(cases, home=home, prices=prices, preferred_drive=preferred, switch_hurdle=hurdle,
                                  error_allowance=numerical + allowance, unresolved=tuple(unresolved))
    result.update(status=margins.status, winner=margins.winner, limitingRival=margins.limiting_rival,
                  adjustedMargin=None if margins.adjusted_margin is None else float(margins.adjusted_margin),
                  clearsSwitchHurdle=margins.clears_switch_hurdle, samplingAllowance=float(allowance),
                  frontier=list(margins.frontier), reversals=_reversals(cases, scenarios, home, prices))
    result["expected"] = {
        policy: {**{metric: _bounds(bound) for metric, bound in components.items()},
                 "maximumDriveHours": float(margins.maximum_drive[policy].value)}
        for policy, components in margins.expected.items()
    }
    if margins.reason and margins.reason not in unresolved:
        unresolved.append(margins.reason)
    for (left, right), comparison in margins.comparisons.items():
        utility = comparison.utility
        adjusted = utility.low.value - numerical - allowance if utility is not None else None
        previous = result["bottlenecks"].get(left)
        if adjusted is not None and (previous is None or float(adjusted) < previous["adjustedLower"]):
            result["bottlenecks"][left] = {"rival": right, "adjustedLower": float(adjusted)}
        result["comparisons"].append({
            "candidate": left, "rival": right, "utility": _bounds(utility),
            "adjustedLower": None if adjusted is None else float(adjusted),
            "limitingCase": None if utility is None else utility.low.witness.case,
            "qualityGain": _bounds(comparison.quality_gain), "qualityLoss": _bounds(comparison.quality_loss),
            "components": {key: _bounds(value) for key, value in comparison.components.items()},
        })
    return result
