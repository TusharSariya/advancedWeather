"""Offline reference cases for the public Discussion #682 v4 proposal.

Each case models a synthetic world with disclosed assumptions. None uses
provider data or the Trip runtime. Run this module to emit a JSON replay.
"""

from collections import Counter
from fractions import Fraction
from itertools import product
import json
import math

from .v4_overlap import column_score_bounds, overlap_candidates


F = Fraction


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
        raise ValueError("expected a finite numeric value")
    try:
        return F(str(value)) if isinstance(value, float) else F(value)
    except ValueError as error:
        raise ValueError("expected a finite numeric value") from error


def _probability(value):
    result = _number(value)
    if not 0 <= result <= 1:
        raise ValueError("probabilities must be between zero and one")
    return result


def moving_tile_survival(clear_fraction, width_metres, distance_metres):
    """Average clear survival for a uniform start and IID tiles along one row."""
    clear = _probability(clear_fraction)
    width, distance = map(_number, (width_metres, distance_metres))
    if width <= 0 or distance < 0:
        raise ValueError("tile width must be positive and distance nonnegative")
    crossings, remainder = divmod(distance / width, 1)
    return (1 - remainder) * clear ** (crossings + 1) + remainder * clear ** (crossings + 2)


def simultaneous_allowance(comparisons, payoff_width, alpha, replications):
    """One-sided Hoeffding allowance with a union bound over fixed contrasts."""
    if any(type(count) is not int or count <= 0 for count in (comparisons, replications)):
        raise ValueError("comparison and replication counts must be positive integers")
    width, alpha = _number(payoff_width), _probability(alpha)
    if width < 0 or not 0 < alpha < 1:
        raise ValueError("expected nonnegative payoff width and alpha strictly between zero and one")
    log_ratio = math.log(comparisons) + math.log(alpha.denominator) - math.log(alpha.numerator)
    return float(width) * math.sqrt(log_ratio / (2 * replications))


def overlap():
    """Compare fixed three-layer optical scores with the feasible column bounds."""
    def scores(depths):
        return tuple(
            int(math.exp(-sum(depth for bit, depth in zip((1, 2, 4), depths) if mask & bit)) >= .5)
            for mask in range(8)
        )

    result = {}
    for name, depths, home, covers, total in (
        ("equal_depth", (.5, .5, .5), F(1, 2), (.5, .5, .5), .75),
        ("only_low_passes", (.1, 1, 1), F(2, 5), (.5, .5, .5), .75),
        ("low_middle_overlap", (.4, .4, .1), F(14, 25), (.5, .5, .5), .75),
        ("interior_breakpoint", (.1, 1, 1), F(47, 100), (.4, .5, .5), .8),
    ):
        bounds = column_score_bounds(covers, total, scores(depths))
        result[name] = {
            "home": home, "bounds": [bounds.minimum.value, bounds.maximum.value],
            "witnesses": [bounds.minimum.masses, bounds.maximum.masses],
        }

    triples = (F(0), F(3, 16), F(3, 8))
    # For equal half-cover marginals and union 3/4, total singleton mass equals
    # triple mass and the symmetric laws divide it equally.
    result["only_low_passes"]["symmetric_trials"] = [F(1, 4) + t / 3 for t in triples]
    result["low_middle_overlap"]["symmetric_trials"] = [F(3, 4) - t / 3 for t in triples]
    result["interior_breakpoint"]["endpoint_and_midpoint_maxima"] = [
        F(3, 5) - t - 2 * max(0, F(1, 10) - t)
        for t in (F(0), F(3, 20), F(3, 10))
    ]
    return result


def _conditional_hit(conditional_covers):
    """Superseded binary64 root calculation, retained for comparison only."""
    low, high = 0., 1.
    for _ in range(60):
        z = (low + high) / 2
        if 1 - math.prod(1 - z * a for a in conditional_covers) > z:
            low = z
        else:
            high = z
    return high


def overlap_precision():
    """Reproduce cancellation and audit the superseded law on coarse inputs."""
    total = F(1, 2) - F(1, 2**32)
    root = _conditional_hit((.25 / float(total), .25 / float(total), 0.))
    binary64 = sum(map(F.from_float, (.1, .2))) - F.from_float(.3)
    compatible_cases = 0
    max_error = 0.
    for low, middle, high, union in product(range(11), repeat=4):
        covers = (low, middle, high)
        if not max(covers) <= union <= sum(covers):
            continue
        compatible_cases += 1
        if union == sum(covers):
            # Disjoint layers, including the wholly clear case.
            continue
        z = _conditional_hit(tuple(cover / union for cover in covers))
        scaled = tuple(z * (cover / union) for cover in covers)
        masses = [1 - union / 10] + [
            (union / 10) / z * math.prod(
                p if mask & bit else 1 - p for bit, p in zip((1, 2, 4), scaled)
            )
            for mask in range(1, 8)
        ]
        recovered_covers = (
            sum(mass for mask, mass in enumerate(masses) if mask & bit)
            for bit in (1, 2, 4)
        )
        max_error = max(
            max_error, abs(sum(masses[1:]) - union / 10),
            *(abs(actual - expected / 10) for actual, expected in zip(recovered_covers, covers)),
        )
    return {
        "exact_pair": overlap_candidates((F(1, 4), F(1, 4), 0), total)[0][3],
        "superseded_bisection_pair": root / (16 * float(total)),
        "decimal_pair": F(".1") + F(".2") - F(".3"),
        "stored_binary64_pair": binary64,
        "compatible_tenths_cases": compatible_cases,
        "conditional_law_max_tenths_error": max_error,
    }


def _intersection_minutes(window, gap):
    return max(0, min(window[1], gap[1]) - max(window[0], gap[0]))


def gap_phase():
    """Paired strip paths have equal cover and cloudy endpoints in each example."""
    def strip_case(windows, gaps):
        return {
            "usable_minutes": [[_intersection_minutes(window, gap) for window in windows] for gap in gaps],
            "hourly_cloud_cover": [1 - F(end - start, 60) for start, end in gaps],
            "cloudy_endpoints": [0 < start < end < 60 for start, end in gaps],
        }

    home, drive = (5, 25), (35, 55)
    final = strip_case((home, drive), ((9, 21), (39, 51)))
    early, late = [
        int(drive_minutes >= 10) - int(home_minutes >= 10) - F(".08")
        for home_minutes, drive_minutes in final["usable_minutes"]
    ]

    def margin(weight_late):
        return (1 - weight_late) * early + weight_late * late

    final.update(
        full_margin=[early, late],
        conditional_margin=[margin(F(".60")), margin(F(".80"))],
        tie_weight=-early / (late - early),
        lower_margins_with_allowances=[margin(F(".60") - error) for error in (F(".05"), F(".06"))],
        switch_hurdle=F(".15"),
        minutes_after_center_shifts=[_intersection_minutes(home, (9 + delay, 21 + delay)) for delay in (6, 7)],
    )
    return {
        "final": final,
        "round_two_shorter_strip": strip_case(((0, 20), (30, 50)), ((5, 16), (35, 46))),
    }


def motion():
    clear = F(".80")
    # The strip-crossing ray sees uniformly distributed depths on [0, 2].
    # The parallel ray is wholly clear or cloudy with equal probability.
    transmission_cloudy = math.exp(-2)
    mean_crossing_transmission = (1 - transmission_cloudy) / 2
    mean_parallel_transmission = (1 + transmission_cloudy) / 2
    return {
        "home_stationary": F(".60"),
        "inland_1km": moving_tile_survival(clear, 1000, 10 * 600),
        "inland_12km": moving_tile_survival(clear, 12000, 10 * 600),
        "same_centroid_hit": F(1, 2) * (1 + F(1, 2)),
        "same_centroid_disagreement": F(1, 2),
        "collapsed_centroid_disagreement": 0,
        "strip_mean_depth": (1 + (0 + 2) / 2) / 2,
        "full_depth_per_hit": 2 * F(3, 4),
        "strip_mean_transmission": (mean_crossing_transmission + mean_parallel_transmission) / 2,
        "full_depth_per_hit_transmission": 1 / 4 + 3 / 4 * transmission_cloudy,
        "zenith_hit": F(".90"),
        "superseded_zenith_hit": 1 - (1 - .90) ** .1,
        "superseded_half_layers_hit": 1 - math.sqrt(.1),
        "ou_one_correlation_time_survival": math.asin(math.exp(-1)) / math.pi,
    }


def ridge_timing():
    """Analytic roots for the two indistinguishable subsecond ridge paths."""
    duration, exposure = 1200, 600
    centers = (F("300.5"), F("900.5"))
    half_width = F(".1")
    blocked = [(center - half_width, center + half_width) for center in centers]

    def longest_run(obstructions):
        starts, ends = zip((0, 0), *obstructions, (duration, duration))
        return max(start - end for end, start in zip(ends, starts[1:]))

    longest = [longest_run([interval]) for interval in blocked]
    common = longest_run(blocked)
    return {
        "integer_samples_all_pass": all(
            abs(time - center) >= half_width for time in range(duration + 1) for center in centers
        ),
        "blocked_seconds_per_path": [end - start for start, end in blocked],
        "contact_pass": [abs(centers[0] - center) >= half_width for center in centers],
        "longest_recordings_seconds": longest,
        "recording_pass": [length >= exposure for length in longest],
        "common_longest_seconds": common,
        "fixed_start_zero_pass": [start >= exposure for start, _ in blocked],
        "best_fixed_pass_mass": F(1, 2) if common < exposure <= max(longest) else int(common >= exposure),
        # The blocked intervals never intersect. A path-switching envelope
        # would therefore look clear from the first instant to the last.
        "stitched_seconds": duration - max(0, blocked[0][1] - blocked[1][0]),
    }


def rare_fog():
    probability = F(".001")
    clear_gain = 1 - F(".90") - F(".0995")
    draws = 512
    miss = float(1 - probability) ** draws
    return {
        "exact_gain": clear_gain - probability,
        "no_fog_gain": clear_gain,
        "one_batch_miss_mass": miss,
        "two_independent_batches_miss_mass": miss**2,
        "upper_fog_mass_zero_cases": 1 - .05 ** (1 / draws),
        "model_gain_bounds": [clear_gain - probability, clear_gain - F(".0002")],
    }


def update_dependence():
    """Enumerate outcome mass within each equally weighted pair of forecasts."""
    forecasts = tuple(product((F(1, 4), F(3, 4)), repeat=2))
    outcomes = tuple(product((0, 1), repeat=2))
    result = []
    for conditionals in (
        ((0,), (1, 2), (1, 2), (3,)),
        ((0, 3), (1,), (2,), (0, 3)),
    ):
        by_outcome, success, signal_mass = Counter(), Counter(), Counter()
        brier = [F(0), F(0)]
        adaptive_value = joint_brier = F(0)
        for forecast, conditional in zip(forecasts, conditionals):
            weight = F(1, len(forecasts) * len(conditional))
            predicted_joint = [
                math.prod(p if actual else 1 - p for p, actual in zip(forecast, outcome))
                for outcome in outcomes
            ]
            for actual_index in conditional:
                actual = outcomes[actual_index]
                by_outcome[actual_index] += weight
                for site, (p, observed) in enumerate(zip(forecast, actual)):
                    success[site, p] += weight * observed
                    signal_mass[site, p] += weight
                    brier[site] += weight * (p - observed)**2
                joint_brier += weight * sum(
                    (p - (index == actual_index))**2 for index, p in enumerate(predicted_joint)
                )
                decision = int(forecast[1] > forecast[0])
                adaptive_value += weight * actual[decision]
        fixed_values = [
            sum(weight for key, weight in success.items() if key[0] == site)
            for site in range(2)
        ]
        gain = adaptive_value - max(fixed_values)
        result.append({
            "calibrated_at_each_site_and_level": all(
                success[site, forecast] / mass == forecast
                for (site, forecast), mass in signal_mass.items()
            ),
            "outcome_masses": [by_outcome[index] for index in range(4)],
            "marginal_brier": brier,
            "joint_brier": joint_brier,
            "fixed_values": fixed_values,
            "information_gain": gain,
            "net_waiting_gain": gain - F(".10"),
        })
    return result


def regret():
    def advantage(away, shared, coefficient, cost):
        rows = (
            (F(".4"), F(".2"), F(".8")), (F(".3"), F(".9"), F(".5")),
            (F(".2"), F(".6"), away), (F(".1"), shared, shared),
        )
        return sum(
            mass * (drive - home - coefficient * max(0, home - drive))
            for mass, home, drive in rows
        ) - cost

    coefficient, cost = F(".5"), F(".08")
    bounds = [advantage(away, 0, coefficient, cost) for away in (0, 1)]
    return {
        "bounds": bounds,
        "shared_unknown_cancels": all(
            advantage(away, 1, coefficient, cost) == margin for away, margin in zip((0, 1), bounds)
        ),
        "at_quality_point_seven": advantage(F(".7"), 0, coefficient, cost),
        "without_regret_at_point_four": advantage(F(".4"), 0, 0, cost),
        # Two fair binary marginals can be identical or fully anticorrelated.
        "fair_binary_bounds": [bounds[0] - F(".1") * coefficient / 2, bounds[1]],
        "bounds_with_higher_cost": [advantage(away, 0, coefficient, F(".15")) for away in (0, 1)],
    }


def handoff():
    """Evaluate each complete rule over the same red/blue histories in both models."""
    fallback = F(".4")
    models = [(1, 0), (0, 1)]
    rules = {
        (False, False): "fallback",
        (True, True): "risky",
        (True, False): "red_only",
        (False, True): "blue_only",
    }
    payoffs = {
        name: [
            sum(risk if take else fallback for take, risk in zip(rule, model)) / F(2)
            for model in models
        ]
        for rule, name in rules.items()
    }
    maximin = max(payoffs, key=lambda name: min(payoffs[name]))
    conditional_rule = tuple(min(risks) > fallback for risks in zip(*models))
    return {
        "payoffs": payoffs,
        "committed_maximin": maximin,
        "reoptimization_payoffs": payoffs[rules[conditional_rule]],
        "strict_pairwise_winners": [
            name for name, values in payoffs.items()
            if all(
                all(left > right for left, right in zip(values, other_values))
                for other, other_values in payoffs.items() if other != name
            )
        ],
    }


def error_bounds():
    lower_lead = gap_phase()["final"]["conditional_margin"][0]
    allowance = simultaneous_allowance(4, 2, .05, 500)
    return {
        "allowance": allowance,
        "lower_lead": lower_lead,
        "adjusted_lower_lead": float(lower_lead) - allowance,
    }


def cod_flags():
    """Evaluate only the three non-fill synthetic flags cited by v4."""
    return {
        value: {
            "day": (value & 1) == 0,
            "night": (value & 2) == 0,
            "good": (value & 4) == 0,
            "accepted_by_zero_only": value == 0,
        }
        for value in (1, 2, 21)
    }


def run_benchmarks():
    return {
        "evidence": "synthetic",
        **{case.__name__: case() for case in (
            overlap, overlap_precision, gap_phase, motion, ridge_timing, rare_fog,
            update_dependence, regret, handoff, error_bounds, cod_flags,
        )},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), default=str, indent=2, sort_keys=True, allow_nan=False))
