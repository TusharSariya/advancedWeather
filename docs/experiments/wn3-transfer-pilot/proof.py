"""Offline transport model only; no network implementation or credentials."""
import copy
import csv
import io
import json
import math
from pathlib import Path

ROOT = Path(__file__).parent


def run(plan, responses, ledger):
    """Reserve the entire plan before consuming a synthetic response."""
    def require(ok, reason):
        if not ok:
            raise ValueError(reason)

    require(plan.get('authorized') is True, 'absent simulation authorization')
    for key in ('price_request', 'price_byte', 'max_bytes', 'max_requests', 'max_usd'):
        v = plan.get(key)
        require(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0,
                'unknown or invalid ' + key)
    requests = plan['requests']
    for r in requests:
        require(isinstance(r.get('size'), int) and r['size'] > 0, 'missing size')
        require(isinstance(r.get('start'), int) and isinstance(r.get('end'), int)
                and 0 <= r['start'] <= r['end'] < r['size'], 'invalid range')
        require(bool(r.get('generation')), 'missing generation')
    # Exactly one retry is reserved per stage. No SDK retries exist here.
    count = 2 * len(requests)
    total = 2 * sum(r['end'] - r['start'] + 1 for r in requests)
    cost = count * plan['price_request'] + total * plan['price_byte']
    require(count <= plan['max_requests'] and total <= plan['max_bytes']
            and cost <= plan['max_usd'], 'reservation exceeds ceiling')
    stream = iter(responses)
    for r in requests:
        length = r['end'] - r['start'] + 1
        for attempt in (1, 2):
            response = next(stream)
            n = response['bytes']
            ledger.append(dict(request=r['id'], attempt=attempt,
                               status=response['status'], request_bytes=0,
                               response_bytes=n,
                               estimated_usd=plan['price_request'] + n * plan['price_byte']))
            require(isinstance(n, int) and 0 <= n <= length, 'body cap exceeded')
            require(response['generation'] == r['generation'], 'stale generation')
            if response['status'] == 503:
                require(attempt < 2, 'retry exhausted')
                continue
            require(response['status'] == 206, 'ignored range or unexpected status')
            require(response['range'] == [r['start'], r['end'], r['size']], 'invalid content range')
            require(n == length, 'truncated response')
            break
    return {'reserved_requests': count, 'reserved_bytes': total, 'reserved_usd': cost,
            'actual_calls': len(ledger), 'actual_response_bytes': sum(x['response_bytes'] for x in ledger)}


def main():
    fixture = json.loads((ROOT / 'fixture.json').read_text())
    p, responses = fixture['plan'], fixture['responses']
    ledger = []
    result = run(p, responses, ledger)
    assert result['actual_calls'] == 4 and result['actual_response_bytes'] == 140
    assert result['reserved_bytes'] == 280 and result['reserved_requests'] == 6
    cases = 0
    def reject(plan, data, expected_calls):
        nonlocal cases
        rows = []
        try:
            run(plan, data, rows)
        except ValueError:
            assert len(rows) == expected_calls, rows
        else:
            raise AssertionError('expected refusal')
        cases += 1
    for key, value in [('authorized', False), ('price_byte', None), ('size', None),
                       ('max_bytes', 279), ('max_requests', 5), ('max_usd', 0),
                       ('price_request', float('nan')), ('start', -1)]:
        q = copy.deepcopy(p)
        if key in ('size', 'start'):
            q['requests'][0][key] = value
        else:
            q[key] = value
        reject(q, responses, 0)
    for field, value in [('status', 200), ('bytes', 39), ('generation', 'changed'),
                         ('range', [0, 38, 100]), ('bytes', 41)]:
        data = copy.deepcopy(responses)
        data[0][field] = value
        reject(p, data, 1)
    data = copy.deepcopy(responses)
    data[2] = copy.deepcopy(data[1])
    reject(p, data, 3)
    # Exact dollar ceiling, not rounded display precision.
    q = copy.deepcopy(p)
    q['max_usd'] = result['reserved_usd']
    assert run(q, responses, []) == result
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(ledger[0]))
    writer.writeheader()
    writer.writerows(ledger)
    expected = (ROOT / 'ledger.csv').read_text()
    assert list(csv.reader(io.StringIO(output.getvalue()))) == list(csv.reader(io.StringIO(expected)))
    print(json.dumps(result, sort_keys=True))
    print(f'PASS: reconciliation, exact limits, {cases} refusal cases, committed ledger')


if __name__ == '__main__':
    main()
