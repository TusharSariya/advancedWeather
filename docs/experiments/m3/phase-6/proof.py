"""Read-only offline combined #360 proof; stdout is the reproducible trace."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from poc.map.server.m3.seeing import qualify
from poc.map.server.m3.aurora import evaluate
from poc.map.server.m3.trajectory import position, sample, method_window, utc


def proof():
    evidence = json.loads((ROOT / 'poc/map/web/src/extensions/m3-observing/evidence.json').read_text())
    trace = []
    for delay, at in evidence['instants'].items():
        aurora = evidence['aurora'][delay]
        actual = evaluate(aurora['record'], evidence['cutoff'], dict(id=delay, setupCompleteUtc=at))
        assert actual == aurora['result']
        assert actual['arrivalSupport'] == (delay == 'ready')
        assert actual['remainingLeadMinutes'] == (0 if delay == 'ready' else -70)
        assert actual['localVisibility'] == 'unknown'
        assert actual['localDate'] == '2026-12-22'
        for site in ('stjohns', 'whitbourne'):
            track = [r for r in evidence['track']['rows'] if r['site'] == site]
            geometry = sample(track, site, at)
            assert json.loads(json.dumps(position(site, at))) == geometry
            assert geometry['local'].startswith('2026-12-22T' + ('22:00' if delay == 'ready' else '23:10'))
            missing = sample([r for r in track if utc(r['utc']) != utc(at)], site, at)
            assert missing == dict(status='unavailable', reason='absent_sample_or_brackets')
            for method in ('visual', 'camera', 'telescope'):
                for mode, rows in evidence['optics'][delay][method].items():
                    assert [qualify(r['record'], evidence['cutoff'], at, method) for r in rows] == rows
                rows = evidence['optics'][delay][method]['fixture']
                transparency, seeing = rows
                assert transparency['coverage'] == ('synthetic-valid' if delay == 'ready' else 'expired')
                assert seeing['indicator'] is None and 'expired' in seeing['reasons']
                if method != 'telescope':
                    assert 'not applicable to observing method' in seeing['reasons']
                # Withhold seeing entirely; never fabricate a failed observation.
                retained = [r for r in rows if r['record']['field'] != 'seeing']
                assert retained == [transparency]
                guidance = method_window(method)
                assert guidance == dict(method=method, status='unknown')
                assert all(r['successProbability'] is None for r in rows)
                trace.append(dict(site=site, method=method, setupUtc=at, setupLocal=geometry['local'],
                    aurora=actual, transparency=transparency['coverage'], seeingReasons=seeing['reasons'],
                    withheldSeeing='unknown: missing record', missingTarget=missing,
                    guidance=guidance, altitude=geometry['altitude_deg'], azimuth=geometry['azimuth_deg']))
    assert len(trace) == 12
    return trace


if __name__ == '__main__':
    print(json.dumps(proof(), indent=2))
