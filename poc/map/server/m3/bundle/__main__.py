"""Copy the read-only real capture, freeze, export and restore entirely offline."""
from pathlib import Path
import json
import shutil
import socket
import tempfile
from ..packages import PackageStore
from ..cutoff import CutoffStore
from . import export_bundle, restore_bundle

def denied(*args, **kwargs):
    raise RuntimeError('Network denied during replay')

socket.socket = denied
socket.create_connection = denied
with tempfile.TemporaryDirectory(prefix='m3-bundle-') as temp:
    root = Path(temp).resolve()
    shutil.copytree(Path.home() / '.advancedWeather/m3', root / 'copy')
    source = PackageStore(root / 'copy')
    candidates = [p for p in source.catalogue() if p['manifest'].get('synthetic') is False]
    if len(candidates) != 1:
        raise RuntimeError('Expected exactly one real capture; explicitly select if ambiguous')
    p = source.get(candidates[0]['id'])
    selector = {k: v for k, v in p['identity'].items() if k != 'revision'}
    cutoff = p['manifest']['fullReceiptUtc']
    selection = CutoffStore(source).freeze(cutoff, 'bundle-verification-v1', selector)
    assert selection['selected']['packageId'] == p['id']
    export_bundle(source, selection['selected']['packageId'], root / 'bundle')
    target = PackageStore(root / 'restored')
    restored = restore_bundle(root / 'bundle', target)
    assert restored == p
    replay = CutoffStore(target).freeze(cutoff, 'bundle-verification-v1', selector)
    assert replay['selected'] == selection['selected']
    values = []
    for frame in restored['manifest']['frames']:
        cells = {cell['index']: cell for cell in json.loads(restored['files'][frame['file']])}
        values.extend(cells[index]['value'] for index in frame['sites'].values())
    assert len(values) == 8
    print(json.dumps({'matchedValues': len(values), 'objects': len(p['objects']),
                      'retainedObjectBytes': sum(x['size'] for x in p['objects'].values()),
                      'expires_at': p['manifest']['expires_at'], 'networkRequests': 0,
                      'cost': 0, 'receiptAndBytesEqual': True}))
