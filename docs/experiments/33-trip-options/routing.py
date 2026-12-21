"""Synthetic UTC routing experiment. No network or navigation capability."""
from datetime import datetime, timedelta
from math import isfinite
from zoneinfo import ZoneInfo
import json
from pathlib import Path


def instant(value):
    if not isinstance(value, str) or not value.endswith('Z'):
        raise ValueError('UTC Z timestamp required')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def stamp(value):
    return value.isoformat().replace('+00:00', 'Z')


def minutes(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
        raise ValueError('finite nonnegative minutes required')
    return timedelta(minutes=value)


def intervals(values):
    result = []
    for a, b in sorted((instant(a), instant(b)) for a, b in values):
        if b <= a:
            raise ValueError('positive half-open interval required')
        if result and a <= result[-1][1]:
            result[-1][1] = max(b, result[-1][1])
        else:
            result.append([a, b])
    return result


def evaluate(option, scenario, cutoff, return_by):
    """Scenario contains per-site visibility and shared delay, access and provenance."""
    decision, deadline = instant(cutoff), instant(return_by)
    if deadline <= decision:
        raise ValueError('return must follow decision')
    available = instant(scenario['receipt_utc']) <= decision and instant(scenario['release_utc']) <= decision
    if instant(scenario['release_utc']) > instant(scenario['receipt_utc']):
        raise ValueError('receipt precedes release')
    site = option['site']
    depart = decision + minutes(option['depart_after'])
    ready = depart
    for phase in ('outbound', 'waiting', 'parking', 'walking', 'setup', 'cooldown'):
        ready += minutes(option[phase])
    if available:
        ready += minutes(scenario['drive_delay'] if option['outbound'] else 0)
    latest = deadline - minutes(option['packing']) - minutes(option['return_drive']) - minutes(option['return_walk'])
    reason, success, usable = 'goal_failed', False, []
    access = scenario['access'][site] if available else 'unknown'
    if access not in ('open', 'closed', 'unknown', 'stale'):
        raise ValueError('invalid access')
    if not available:
        reason, success = 'scenario_unavailable', None
    elif access == 'closed':
        reason = 'ineligible'
    elif access != 'open':
        reason, success = 'confirmation_required', None
    elif scenario['visible'][site] is None:
        reason, success = 'visibility_unknown', None
    else:
        for a, b in intervals(scenario['visible'][site]):
            start, end = max(a, ready), min(b, latest)
            if end > start:
                usable.append([start, end])
        success = any((b-a) >= minutes(option['goal_minutes']) for a, b in usable)
        reason = 'goal_met' if success else ('return_constraint' if latest <= ready else 'insufficient_continuous_time')
    return dict(option=option['id'], scenario=scenario['id'], weight=scenario['weight'], synthetic=True,
                depart_utc=stamp(depart), ready_utc=stamp(ready), latest_end_utc=stamp(latest),
                ready_local=ready.astimezone(ZoneInfo('America/St_Johns')).isoformat(),
                usable_intervals=[[stamp(a), stamp(b)] for a,b in usable],
                usable_minutes=sum((b-a).total_seconds()/60 for a,b in usable), success=success,
                reason=reason, access=access, receipt_utc=scenario['receipt_utc'], release_utc=scenario['release_utc'])


def replay(fixture):
    if len({o['id'] for o in fixture['options']}) != len(fixture['options']):
        raise ValueError('duplicate option')
    scenarios = fixture['scenarios']
    if len({s['id'] for s in scenarios}) != len(scenarios):
        raise ValueError('duplicate scenario')
    for s in scenarios:
        if isinstance(s['weight'], bool) or not isinstance(s['weight'], (int,float)) or not isfinite(s['weight']) or s['weight'] <= 0:
            raise ValueError('positive finite scenario weight required')
    rows = [evaluate(o,s,fixture['cutoff'],fixture['return_by']) for s in scenarios for o in fixture['options']]
    summary = {}
    for o in fixture['options']:
        selected = sorted((r for r in rows if r['option']==o['id']), key=lambda r:r['ready_utc'])
        total = sum(r['weight'] for r in selected)
        def quantile(q):
            cumulative = 0
            for r in selected:
                cumulative += r['weight']
                if cumulative >= total*q:
                    return r['ready_utc']
        summary[o['id']] = dict(p50_ready_utc=quantile(.5), p90_ready_utc=quantile(.9), total_weight=total,
                                success_weight=sum(r['weight'] for r in selected if r['success'] is True),
                                unknown_weight=sum(r['weight'] for r in selected if r['success'] is None))
    pairs = []
    for s in scenarios:
        outcomes = {r['option']:r['success'] for r in rows if r['scenario']==s['id']}
        pairs.append(dict(scenario=s['id'],weight=s['weight'],outcomes=outcomes))
    return dict(synthetic=True, rows=rows, summary=summary, paired=pairs)


def fallback(option, scenario, switch_utc, return_by, original):
    """A new decision at the switch. option.outbound is the second drive."""
    return dict(original=original, switch_utc=switch_utc, updated=evaluate(option,scenario,switch_utc,return_by))


if __name__ == '__main__':
    print(json.dumps(replay(json.loads(Path(__file__).with_name('fixture.json').read_text())), indent=2, sort_keys=True))
