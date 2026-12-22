"""Local-only accounting proof; never opens the retained store for writing."""
from pathlib import Path
import copy, hashlib, json, platform, shutil, socket, statistics, sys, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from poc.map.server.m3.packages import PackageStore
HERE = Path(__file__).parent

def audit(m, now):
    events = m['requests']
    if len(events) > 12:
        raise ValueError('Request cap exceeded')
    if any(type(e['bytes']) is not int or e['bytes'] < 0 for e in events):
        raise ValueError('Invalid byte count')
    total = sum(e['bytes'] for e in events)
    if total > 33554432:
        raise ValueError('Byte cap exceeded')
    if total != m['bytes']:
        raise ValueError('Byte total mismatch')
    if any(not isinstance(e['elapsed_seconds'], (int, float)) or
           not 0 <= e['elapsed_seconds'] <= 180 for e in events) or sum(e['elapsed_seconds'] for e in events) > 180:
        raise ValueError('HTTP elapsed cap exceeded')
    if len(events) != 6 or [e['purpose'] for e in events] != ['terms', 'terms'] + ['TCDC'] * 4:
        raise ValueError('Unexplained request or purpose')
    if any(e['status'] != 200 or e['outcome'] != 'complete' for e in events):
        raise ValueError('Incomplete or failed request')
    if m['rights']['retention_permitted'] is not True:
        raise ValueError('Unverified rights')
    if type(m['providerCost']) not in (int, float) or m['providerCost'] != 0:
        raise ValueError('Unverified price')
    if m['expires_at'] and datetime.fromisoformat(m['expires_at'].replace('Z','+00:00')) <= now:
        raise ValueError('Expired artifact')
    # Pin the reviewed metadata independently of the mutable input fixture.
    actual = hashlib.sha256(json.dumps(m, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if actual != '448f2e975054aa69b84542b2e2f652cb340277c3f87ae413f61c0e734e4b0388':
        raise ValueError('Reviewed evidence mismatch')

def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}

def main():
    m = json.loads((HERE / 'ledger.json').read_text())
    now = datetime.now(timezone.utc)
    audit(m, now)
    cases = []
    def case(reason, change):
        bad = copy.deepcopy(m); change(bad); cases.append((reason, bad))
    case('Request cap exceeded', lambda x: x.update(requests=x['requests'] * 3))
    case('Byte cap exceeded', lambda x: x['requests'][0].update(bytes=33554433))
    case('Byte total mismatch', lambda x: x.update(bytes=1))
    case('HTTP elapsed cap exceeded', lambda x: x['requests'][0].update(elapsed_seconds=181))
    case('Unexplained request or purpose', lambda x: x['requests'][0].update(purpose='discovery'))
    case('Incomplete or failed request', lambda x: x['requests'][0].update(status=404))
    case('Incomplete or failed request', lambda x: x['requests'][0].update(outcome='partial'))
    case('Unverified price', lambda x: x.update(providerCost=None))
    case('Unverified price', lambda x: x.update(providerCost=1))
    case('Expired artifact', lambda x: x.update(expires_at='2000-01-01T00:00:00Z'))
    case('Unverified rights', lambda x: x.update(rights={'retention_permitted': False}))
    case('Reviewed evidence mismatch', lambda x: x['requests'][0].update(url='https://example.invalid'))
    for reason, bad in cases:
        try: audit(bad, now)
        except ValueError as error: assert str(error) == reason, (reason, str(error))
        else: raise AssertionError(reason)
    if '--real' not in sys.argv:
        print('PASS: reviewed ledger and 12 reason-specific synthetic rejection cases'); return
    calls = []
    def denied(*a, **k):
        calls.append(True); raise RuntimeError('Offline only')
    socket.socket = socket.create_connection = denied
    original = Path.home() / '.advancedWeather/m3'
    before = snapshot(original)
    cold, warm = [], []
    with tempfile.TemporaryDirectory(prefix='m3-ledger-') as tmp:
        root = Path(tmp)
        for i in range(3):
            target = root / str(i)
            shutil.copytree(original, target)
            start = time.perf_counter()
            store = PackageStore(target)
            candidates = [p for p in store.catalogue() if p['manifest'].get('synthetic') is False]
            assert len(candidates) == 1
            p = store.get(candidates[0]['id'])
            cold.append(time.perf_counter() - start)
            audit(p['manifest'], now)
            start = time.perf_counter(); q = store.get(p['id'])
            warm.append(time.perf_counter() - start)
            assert p == q
        retained = sum(o['size'] for o in p['objects'].values())
        sentinel = target / 'unrelated.txt'; sentinel.write_text('keep')
        assert store.delete(p['id']) and not store.delete(p['id'])
        assert not store.catalogue() and not list(store.blobs.iterdir())
        assert sentinel.read_text() == 'keep'
    assert not root.exists() and snapshot(original) == before and not calls
    print(json.dumps({'environment': platform.platform(), 'python': platform.python_version(),
      'cold_seconds': cold, 'warm_seconds': warm,
      'cold_median': statistics.median(cold), 'cold_max': max(cold),
      'warm_median': statistics.median(warm), 'warm_max': max(warm),
      'retained_object_bytes': retained, 'store_bytes': sum(p.stat().st_size for p in original.rglob('*') if p.is_file()),
      'replay_requests': len(calls), 'replay_response_bytes': 0,
      'avoided_recapture_response_bytes': m['bytes'], 'provider_cost_usd': 0,
      'original_unchanged': True, 'scoped_copy_deletion': True}, indent=2))
if __name__ == '__main__': main()
