"""Local synthetic arithmetic, not a forecast model."""
import csv
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent

def score(rows):
    if any(w < 0 or a not in (0, 1, None) or h not in (0, 1, None)
           for w, a, h in rows):
        raise ValueError('invalid weight or label')
    total = sum(w for w, _, _ in rows)
    if not total:
        return None
    lower = sum(w * ((a if a is not None else 0) -
                     (h if h is not None else 1)) for w, a, h in rows) / total
    upper = sum(w * ((a if a is not None else 1) -
                     (h if h is not None else 0)) for w, a, h in rows) / total
    complete = [(w, a, h) for w, a, h in rows if a is not None and h is not None]
    observed = sum(w for w, _, _ in complete)
    rates = None if not observed else tuple(
        sum(w * value(a, h) for w, a, h in complete) / observed
        for value in (lambda a,h:a, lambda a,h:h, lambda a,h:a-h,
                      lambda a,h:a*(1-h), lambda a,h:h*(1-a)))
    return rates, observed / total, (lower, upper)

def continuous(intervals, start, end):
    merged = []
    for a, b in sorted(intervals):
        if b < a:
            raise ValueError('reversed interval')
        a, b = max(a, start), min(b, end)
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    return any(b-a >= 10 for a,b in merged)

def fraction(success, eligible):
    if not 0 <= success <= eligible:
        raise ValueError('inconsistent counts')
    return F(success, eligible) if eligible else None

def main():
    with (HERE/'paired.csv').open() as f:
        rows = [(F(r['weight']), int(r['away']), int(r['home'])) for r in csv.DictReader(f)]
    expected = (F(67,100), F(52,100), F(15,100), F(24,100), F(9,100))
    assert score(rows) == (expected, 1, (F(15,100), F(15,100)))
    assert score([(w,h,a) for w,a,h in rows])[0][2] == -F(15,100)
    assert score([(w/2,a,h) for w,a,h in rows for _ in range(2)]) == score(rows)
    assert score([(F(1),1,0),(F(3),0,1)])[0][2] == -F(1,2)
    assert fraction(6,10) == F(3,5) and fraction(6,8) == F(3,4)
    assert fraction(0,0) is None and score([]) is None
    assert score([(F(0),1,1)]) is None
    assert score([(F(1),1,None)])[2] == (0,1)
    assert score([(F(1),None,1)])[2] == (-1,0)
    assert score([(F(1),None,None)]) == (None,0,(-1,1))
    assert score([(F(99),1,1),(F(1),None,None)])[2] == (-F(1,100),F(1,100))
    assert not continuous([(0,6),(7,13)],0,20)
    assert continuous([(0,6),(6,10)],0,20)
    assert not continuous([(0,10)],1,20)
    for bad in ([(-1,1,0)], [(1,2,0)]):
        try:
            score(bad)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid input accepted')
    with (HERE/'examples.csv').open() as f:
        cases = {r['id']:r for r in csv.DictReader(f)}
    assert cases['broken']['trip_outcome'] == 'failure'
    assert cases['broken']['weather_outcome'] == 'unknown'
    assert cases['skipped']['independent_alternative'] == 'unknown'
    assert cases['aurora_camera']['trip_outcome'] == 'success'
    assert cases['aurora_visual']['trip_outcome'] == 'failure'
    print('PASS: paired 67/100, 52/100, +15 pp; rescue 24, loss 9')
    print('PASS: reversal, split, unequal weights, conditional 6/10 and 6/8, zero, unknown bounds, continuity, invalid inputs, distinct labels')

if __name__ == '__main__':
    main()
