"""Synthetic paired paths read exclusively through the verified package store."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from m3.packages import PackageError


def instant(text):
    value = datetime.fromisoformat(text.replace('Z', '+00:00'))
    if value.utcoffset() != timedelta(0):
        raise PackageError('UTC timestamp required')
    return value


def read_paths(store, package_ids, expected, sites, leads, decision):
    """Expected keys are (provider, run, member); counts are not probabilities.

    One package per path. Reject duplicate paths and row cells, including across
    revisions. Missing cells stay missing; no position-based member substitution.
    """
    expected = {tuple(key) for key in expected}
    leads = sorted(set(leads))
    paths = {}
    for package_id in package_ids:
        package = store.get(package_id)
        identity = package['identity']
        key = tuple(identity[k] for k in ('provider', 'run', 'member'))
        if key not in expected or key in paths:
            raise PackageError('Unexpected or duplicate member path')
        manifest = package['manifest']
        issued = instant(manifest['issued_at'])
        received = instant(manifest['complete_receipt_at'])
        if issued > received or received > instant(decision):
            raise PackageError('Path unavailable at decision')
        run = instant(identity['run'])
        cells = {}
        rows = json.loads(package['files']['rows.json'])
        for row in rows:
            cell = (row['site'], row['lead'])
            if (row['provider'], row['run'], row['member']) != key:
                raise PackageError('Row identity mismatch')
            if cell in cells:
                raise PackageError('Duplicate member/site/lead')
            if row['site'] not in sites or row['lead'] not in leads:
                raise PackageError('Unexpected site or lead')
            if row['coordinates'] != sites[row['site']]:
                raise PackageError('Coordinates changed')
            valid = instant(row['valid_at'])
            if valid != run + timedelta(hours=row['lead']):
                raise PackageError('Validity disagrees with lead')
            cells[cell] = {**row, 'local_valid_at': valid.astimezone(ZoneInfo('America/St_Johns')).isoformat()}
        if sorted(set(row['lead'] for row in rows)) != sorted(identity['leads']):
            raise PackageError('Package lead metadata mismatch')
        missing = [(site, lead) for site in sites for lead in leads if (site, lead) not in cells]
        paths[key] = {'rows': [cells[c] for c in sorted(cells)], 'missing': missing,
                      'complete': not missing, 'package_id': package_id}
    return {'expected': len(expected), 'present': len(paths),
            'complete': sum(p['complete'] for p in paths.values()), 'paths': paths,
            'absent': sorted(expected - paths.keys())}
