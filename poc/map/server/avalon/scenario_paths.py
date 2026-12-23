"""Build fixed-weight total-cloud paths from one pinned Avalon input manifest."""

from collections import defaultdict
from copy import deepcopy
from math import fsum

from .scenario_inputs import SCHEMA_VERSION as MANIFEST_VERSION

SCHEMA_VERSION = 1
PATH_STATISTICS = {'member', 'deterministic'}
OUTCOMES = ('pass', 'fail', 'unknown')


def _path(source, track, points, window, threshold):
    by_point = {series['point']: series for series in source['series']}
    if len(by_point) != len(source['series']) or set(by_point) != set(points):
        raise ValueError('Source must use the manifest points exactly once')

    result = {}
    for point in points:
        series = by_point[point]
        slots = {slot['valid']: slot for slot in series['slots']}
        if len(slots) != len(series['slots']) or set(slots) != {step['valid'] for step in window}:
            raise ValueError('Source must use the manifest window exactly once')
        samples = []
        for step in window:
            slot = slots[step['valid']]
            if slot['interval'] != step['interval']:
                raise ValueError('Slot interval differs from manifest window')
            sample = (dict(slot['tracks'][track]) if slot['status'] == 'present'
                      else {'status': slot['status'], 'value': None})
            if 'nativeInterval' in slot:
                sample['nativeInterval'] = slot['nativeInterval']
            outcome = 'unknown'
            if sample['status'] == 'value':
                value = sample['value']
                if type(value) not in (int, float) or not 0 <= value <= 1:
                    raise ValueError('Expected a normalized cloud fraction')
                outcome = 'pass' if value <= threshold else 'fail'
            samples.append({**sample, **step, 'outcome': outcome})
        if any(sample['outcome'] == 'fail' for sample in samples):
            outcome = 'fail'
        elif all(sample['outcome'] == 'pass' for sample in samples):
            outcome = 'pass'
        else:
            outcome = 'unknown'
        result[point] = dict(position=series['position'], samples=samples, outcome=outcome)
    return result


def _mass(outcomes):
    outcomes = list(outcomes)
    return {state: fsum(weight for outcome, weight in outcomes if outcome == state)
            for state in OUTCOMES}


def _comparison(weighted_paths, points, window):
    return {
        point: {
            'slots': [dict(valid=step['valid'], mass=_mass(
                (path['points'][point]['samples'][index]['outcome'], weight)
                for path, weight in weighted_paths))
                for index, step in enumerate(window)],
            'wholeWindow': _mass((path['points'][point]['outcome'], weight)
                                 for path, weight in weighted_paths),
        }
        for point in points
    }


def build_paths(manifest, *, assignments, clear_at_or_below):
    """Apply family assumptions to a single frozen cloud manifest.

    Assignments map source IDs to canonical provider and family labels.
    Aliases must agree on their pinned run and overlapping path data. Family
    labels are sensitivity assumptions, supplied again for each sensitivity run.
    """
    if manifest['schemaVersion'] != MANIFEST_VERSION:
        raise ValueError('Unsupported scenario input manifest version')
    field = manifest['field']
    if (field['meaning'], field['layer'], field['units']) != ('cloud_cover', 'total', '1'):
        raise ValueError('Expected normalized total cloud')
    if type(clear_at_or_below) not in (int, float) or not 0 <= clear_at_or_below <= 1:
        raise ValueError('Invalid cloud threshold')

    points, window = manifest['points'], manifest['window']
    paths, model_runs, source_results, paths_by_source = {}, {}, {}, {}
    for source in sorted(manifest['sources'], key=lambda row: row['source']):
        name = source['source']
        if name in source_results:
            raise ValueError('Duplicate source in manifest')
        statistic = source.get('statistic')
        source_results[name] = dict(status=source['status'], statistic=statistic)
        if source['status'] != 'pinned' or statistic not in PATH_STATISTICS:
            if source['status'] == 'pinned':
                source_results[name]['status'] = 'withheld_summary'
            continue

        provider, family = (assignments[name][key] for key in ('provider', 'family'))
        if not provider or not family:
            raise ValueError('Expected canonical provider and family')
        run = source['run']
        model_key = provider, run['model']
        initialization, revision = run['initialization'], run['revision']
        version = family, initialization, revision, statistic
        if model_runs.setdefault(model_key, version) != version:
            raise ValueError('Model aliases disagree on family, run, revision or track type')
        tracks = source['trackIds']
        if (not tracks or len(set(tracks)) != len(tracks)
                or (statistic == 'deterministic' and len(tracks) != 1)):
            raise ValueError('Invalid track roster')

        paths_by_source[name] = []
        for track in sorted(tracks):
            key = (*model_key, initialization, revision, track)
            series = _path(source, track, points, window, clear_at_or_below)
            identity = dict(family=family, provider=provider, model=run['model'],
                            initialization=initialization, revision=revision,
                            statistic=statistic, trackId=track)
            path = paths.setdefault(key, dict(identity=identity, points=series, records=[]))
            if path['points'] != series:
                raise ValueError('Duplicate path has conflicting samples or positions')
            path['records'].append(dict(source=name, run=run, gridVersion=source['gridVersion'],
                                        nativeField=source['nativeField']))
            paths_by_source[name].append(path)

    groups = defaultdict(lambda: defaultdict(list))
    for path in paths.values():
        identity = path['identity']
        groups[identity['family']][identity['provider'], identity['model']].append(path)
    families = {}
    for family, models in sorted(groups.items()):
        conditional = []
        for members in models.values():
            weight = 1 / (len(models) * len(members))
            for path in members:
                path['weight'] = weight / len(groups)
                conditional.append((path, weight))
        families[family] = _comparison(conditional, points, window)

    for name, member_paths in paths_by_source.items():
        source_results[name]['comparison'] = _comparison(
            [(path, 1 / len(member_paths)) for path in member_paths], points, window)

    ordered = [paths[key] for key in sorted(paths)]
    mixture = dict(status='withheld_no_paths')
    if ordered:
        mixture = dict(status='available', comparison=_comparison(
            [(path, path['weight']) for path in ordered], points, window))
    return deepcopy(dict(schemaVersion=SCHEMA_VERSION, inputSchemaVersion=MANIFEST_VERSION,
                         evidence=manifest['evidence'], cutoff=manifest['cutoff'], now=manifest['now'],
                         field=field, clearAtOrBelow=clear_at_or_below, window=window, points=points,
                         paths=ordered, sources=source_results, families=families, mixture=mixture))
