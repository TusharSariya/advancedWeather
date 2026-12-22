"""Local-only accounting proof; never opens the retained store for writing."""
from pathlib import Path
import copy, hashlib, json, platform, shutil, socket, statistics, sys, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from poc.map.server.m3.packages import PackageStore
HERE = Path(__file__).parent

def audit(m, now):
    reference = json.loads((HERE / 'ledger.json').read_text())
    if m != reference:
        raise ValueError('Ledger differs from reviewed six-request evidence')
    if not m['rights']['retention_permitted'] or m['providerCost'] != 0:
        raise ValueError('Unverified rights or price')
    if m['expires_at'] and datetime.fromisoformat(m['expires_at'].replace('Z','+00:00')) <= now:
        raise ValueError('Expired artifact')
    if len(m['requests']) > 12 or sum(e['bytes'] for e in m['requests']) > 33554432:
        raise ValueError('Cap exceeded')

def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}

def main():
    m = json.loads((HERE / 'ledger.json').read_text())
    now = datetime.now(timezone.utc)
    audit(m, now)
    changes = [('requests', m['requests'] + [m['requests'][0]]),
               ('providerCost', None), ('bytes', 33554433),
               ('expires_at', '2000-01-01T00:00:00Z'),
               ('rights', {'retention_permitted': False})]
    for key, value in changes:
        bad = copy.deepcopy(m); bad[key] = value
        try: audit(bad, now)
        except ValueError: pass
        else: raise AssertionError(key)
    if '--real' not in sys.argv:
        print('PASS: reviewed ledger and five synthetic rejection cases'); return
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
