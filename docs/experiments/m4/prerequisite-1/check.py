"""Offline predecessor proof; writes only trace.json beside this script."""
import importlib.util
import json
import runpy
import shutil
import socket
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
sys.path.insert(0, str(EXP / '15-ensemble-reader'))
sys.path.insert(0, str(EXP / "14-weather-read-budget"))

from reader import BASE, FIELDS, Reader, fixture
import zarr


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')) as network:
    for relative in ['14-weather-read-budget/checks.py', 'wn3-summary-comparison/proof.py', 'wn3-transfer-pilot/proof.py']:
        runpy.run_path(str(EXP / relative), run_name='__main__')
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Original reader checks regenerate an example: isolate that write outside Git.
        shutil.copytree(EXP / '15-ensemble-reader', root / 'reader-check')
        runpy.run_path(str(root / 'reader-check/check.py'), run_name='__main__')
        fixture(root / 'store')
        reader = Reader(root / 'store')
        # 72 hourly positions, [decision, decision+72h); excludes upper endpoint.
        decision = BASE + timedelta(hours=15)
        valid = [decision + timedelta(hours=h) for h in range(72)]
        request = dict(sites={'home': (47.56, -52.71), 'away': (47.42, -53.55)}, as_of=decision, valid_hours=valid)
        estimate = 2 * 72 * len(FIELDS) * 64 * 3 * 4
        rows = reader.read(**request, byte_limit=estimate)
        assert len(rows) == 27648
        success_reads = reader.payload_reads
        assert success_reads == 432
        assert {r['run'] for r in rows} == {BASE.isoformat()}
        keyed = {(r['sample'], r['valid'], r['quantity'], r['site']): r for r in rows}
        assert len(keyed) == len(rows)
        for member in range(64):
            for time in valid:
                for quantity, unit in FIELDS.items():
                    a, b = (keyed[member, time.isoformat(), quantity, site] for site in ('home', 'away'))
                    assert a['run'] == b['run'] and a['units'] == b['units'] == unit
                    assert a['release'] <= a['available'] <= decision.isoformat()
                    assert not a['missing'] and not b['missing']
        outcomes = []
        def reject(label, message, ceiling):
            before = reader.payload_reads
            try:
                reader.read(**request, byte_limit=ceiling)
            except ValueError as exc:
                assert message in str(exc)
                outcomes.append({'case': label, 'expected': message, 'actual': str(exc), 'additional_payload_reads': reader.payload_reads - before})
            else:
                raise AssertionError(label)
            assert reader.payload_reads == before
        reject('same crop reduced ceiling', 'budget', estimate - 1)
        g = zarr.open_group(str(root / 'store'), mode='a')
        g['is_processed'][0] = False
        reader = Reader(root / 'store')
        reject('no eligible long run', 'coverage', estimate)
        g.attrs['available_hours'] = [None, 8, 14]
        reader = Reader(root / 'store')
        reject('insufficient availability evidence', 'availability', estimate)
        budget = load('budget', EXP / '14-weather-read-budget/calculator.py')
        calls = []
        try:
            budget.preflight(None, 1, 0, 100, 10, 1, lambda: calls.append(1))
        except ValueError:
            pass
        else:
            raise AssertionError('unknown transfer bound accepted')
        assert not calls
        trace = dict(classification='synthetic fixture execution, not provider observation', decision_utc=decision.isoformat(), window='72 hourly positions, start inclusive, end exclusive', last_valid_utc=valid[-1].isoformat(), selected_run=BASE.isoformat(), rows=len(rows), paired_consumer_keys=len(rows)//2, decoded_chunk_work_bytes=estimate, payload_reads_success=success_reads, failures=outcomes, unknown_transfer_bound_callback_calls=len(calls), example=[rows[0], keyed[0, valid[0].isoformat(), 'total_cloud_cover', 'away']], socket_connect_calls=network.call_count)
    assert network.call_count == 0
(HERE / 'trace.json').write_text(json.dumps(trace, indent=2) + '\n')
print('PASS: combined predecessor proof; 27648 rows, 13824 paired keys; three reader refusals before payload')
