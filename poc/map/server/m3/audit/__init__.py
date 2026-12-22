"""Redacted offline replay comparison; retained payloads never enter the report."""
import json
from contextlib import contextmanager
from unittest.mock import patch
from ..packages import canonical, digest

@contextmanager
def network_guard():
    attempts = []
    def denied(*args, **kwargs):
        attempts.append('blocked')
        raise RuntimeError('network attempt blocked')
    with patch('socket.socket', denied), patch('socket.create_connection', denied), patch('socket.getaddrinfo', denied):
        yield attempts


def snapshot(package):
    m = package['manifest']
    frames = []
    for frame in m['frames']:
        cells = json.loads(package['files'][frame['file']])
        indices = [c['index'] for c in cells]
        if len(set(indices)) != len(indices):
            raise ValueError('duplicate cell integrity failure')
        by_id = {c['index']: c for c in cells}
        frames.append(dict(validUtc=frame['validUtc'], indices=indices,
                           mask=[c['value'] is None for c in cells],
                           values=[c['value'] for c in cells],
                           towns={name: by_id[index]['value'] for name, index in frame['sites'].items()}))
    return dict(inputId=package['id'], identity=package['identity'],
                timestamps={k: m[k] for k in ('runUtc', 'issueUtc', 'releaseUtc', 'fullReceiptUtc')},
                units=m['units'], frames=frames,
                receiptHash=digest(canonical({k:v for k,v in package.items() if k != 'files'}).encode()))


def differences(expected, actual):
    """Return category names only, never raw coordinates, values or receipts."""
    result = []
    for key in ('units', 'timestamps', 'identity', 'inputId', 'receiptHash'):
        if expected[key] != actual[key]:
            result.append(key + ' integrity failure')
    if len(expected['frames']) != len(actual['frames']):
        result.append('frame count integrity failure')
    for a, b in zip(expected['frames'], actual['frames']):
        for key in ('indices', 'mask', 'values', 'towns', 'validUtc'):
            if a[key] != b[key]:
                result.append(key + ' integrity failure')
    return sorted(set(result))
