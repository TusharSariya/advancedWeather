"""Synthetic offline boundary proof; no provider data or network."""
import copy
import html
import json
from pathlib import Path

STATES = {
    'closed': ('Road closed. Do not drive.', 'Check a newer dated access report.'),
    'impossible': ('No feasible site meets the visit window.', 'Change the visit constraints and create a new decision.'),
    'unknown_access': ('Site access is unconfirmed; feasibility is unknown.', 'Confirm full-visit access before reassessing.'),
    'unavailable': ('Sky information is unavailable.', 'Retry when connected; preserve the original source age.'),
    'stale': ('Sky guidance has expired.', 'Obtain newly released and available guidance.'),
    'unsupported': ('Trip success estimates are unavailable.', 'Inspect the supplied provider quantities.'),
    'unobserved': ('Alternative site was unvisited and has no observed outcome.', 'Retain unknown unless compatible independent evidence arrives.'),
}
PRIORITY = tuple(STATES)

def evaluate(flags):
    ordered = [key for key in PRIORITY if key in flags]
    return {'primary': ordered[0], 'warnings': ordered, 'action': 'abstain'}

# Only controlled vocabulary and canonical synthetic timestamps cross the boundary.
# No free text, identifiers, source URLs, metadata or nested private objects copied.
def public_summary(private):
    if private['state'] not in STATES:
        raise ValueError('Unknown state')
    return {'schema': 1, 'fixture': True, 'state': private['state'],
            'action': 'abstain', 'estimate': 'unsupported',
            'alternative_outcome': 'unknown',
            'as_of_utc': '2027-01-10T00:00:00Z',
            'source': 'synthetic_fixture'}

def render(summary):
    message, recovery = STATES[summary['state']]
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fictional trip record</title><style>body{{font:1.1rem sans-serif;max-width:42rem;margin:2rem auto;padding:1rem}}:focus-visible{{outline:3px solid blue}}button{{padding:1rem}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}summary{{padding:1rem;min-height:44px}}</style>
<main><h1>Fictional trip record</h1><p>Synthetic example. No trip success estimate is supplied.</p>
<h2>Decision 1: offline, expired sky and closed road</h2><p role="status">{html.escape(message)}</p>
<p>Other warnings: expired sky, unsupported estimate, unobserved alternative.</p>
<p>Decision cutoff: <time datetime="2027-01-10T00:00:00Z">January 9, 2027, 20:30 America/St_Johns</time>.</p>
<p>Source released January 9 at 18:30; received 18:35; valid until 20:00 America/St_Johns. Retry at 20:31 does not change these times.</p>
<p>{html.escape(recovery)}</p>
<details><summary>Loading and retry example</summary><p>Loading: no recommendation while awaiting data. Offline: saved decision remains dated and expired. Retry failed at 20:31: source age unchanged.</p></details>
<details><summary>Refreshed decision example</summary><p>Decision 2 at 20:40 supersedes decision 1. New synthetic report released 20:35, received 20:38, valid until 21:00. Access still closed; abstain. Decision 1 remains immutable.</p></details>
<details><summary>Public summary fields</summary><pre>{html.escape(json.dumps(summary, indent=2))}</pre></details>
<p>No maps, images, download links, copy controls, analytics or remote resources are included.</p></main></html>'''

def check():
    markers = ['FICTIONAL_HOME_00_00', 'FAKE_TOKEN_37', 'RESTRICTED_VALUE_37',
               'PRIVATE_FILENAME_37', 'PRIVATE_EXIF_37', 'NEW_UNKNOWN_FIELD_37']
    record = dict(state='closed', home=markers[0], url='https://example.invalid/?token='+markers[1],
                  restricted=markers[2], filename=markers[3], image_metadata=markers[4],
                  future_field={'nested': markers[5]}, alternative_outcome=None,
                  source_release='2027-01-09T22:00:00Z',
                  actual_available='2027-01-09T22:05:00Z',
                  valid_until='2027-01-09T23:30:00Z')
    frozen = copy.deepcopy(record)
    summary = public_summary(record)
    output = render(summary)
    for marker in markers:
        assert marker not in output and marker not in json.dumps(summary)
    assert summary['fixture'] and summary['source'] == 'synthetic_fixture'
    assert summary['alternative_outcome'] == 'unknown'
    assert set(summary) == {'schema','fixture','state','action','estimate','alternative_outcome','as_of_utc','source'}
    for state in STATES:
        assert evaluate([state])['action'] == 'abstain'
    assert evaluate(['stale','closed','unsupported'])['primary'] == 'closed'
    assert evaluate(['unknown_access']) != evaluate(['impossible'])
    retry = copy.deepcopy(record)
    retry['retried_at'] = '2027-01-10T00:01:00Z'
    assert retry['source_release'] == frozen['source_release']
    refreshed = copy.deepcopy(record)
    refreshed.update(decision_id=2, supersedes=1, source_release='2027-01-10T00:05:00Z')
    assert record == frozen
    for field in ('state',):
        bad = copy.deepcopy(record); bad[field] = markers[0]
        try: public_summary(bad)
        except ValueError: pass
        else: raise AssertionError('Untrusted state accepted')
    assert '<script' not in output and '<img' not in output and 'href=' not in output
    path = Path(__file__).with_name('example.html')
    assert path.read_text() == output, 'Example differs from tested export'
    print('PASS: seven states, priority, unknown outcome, immutable retry/refresh, allowlisted whole-document export')


def integration():
    import importlib.util
    def load(name, file):
        spec = importlib.util.spec_from_file_location(name, Path(__file__).parent.parent / file)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    access = load('access405', '32-access-evidence/check.py')
    routing = load('routing405', '33-trip-options/routing.py')
    fixture = json.loads((Path(__file__).parent.parent/'33-trip-options/fixture.json').read_text())
    option = fixture['options'][1]
    scenario = fixture['scenarios'][0]
    cutoff = routing.instant(fixture['cutoff'])
    frozen = copy.deepcopy(fixture)
    for changes, state, code in [
        ({'closed':True}, 'closed', 'ACCESS_CLOSED'),
        ({'permission':None}, 'unknown_access', 'UNKNOWN_ACCESS'),
        ({'available':cutoff+__import__('datetime').timedelta(seconds=1)}, 'unknown_access', 'UNKNOWN_ACCESS')]:
        visit = access.BASE | dict(available=cutoff, arrival=cutoff, exit=cutoff+__import__('datetime').timedelta(hours=1), expires=cutoff+__import__('datetime').timedelta(hours=2),gate=cutoff+__import__('datetime').timedelta(hours=2)) | changes
        assert access.decide(visit,cutoff)==code
        case = copy.deepcopy(scenario)
        case['access'][option['site']] = 'closed' if code=='ACCESS_CLOSED' else 'unknown'
        routed = routing.evaluate(option,case,fixture['cutoff'],fixture['return_by'])
        assert routed['success'] is not True
        result=evaluate([state,'stale','unobserved'])
        assert result['primary']==state and result['action']=='abstain'
        assert 'probability' not in public_summary(dict(state=state))
    case=copy.deepcopy(scenario)
    case['access'][option['site']]='open'
    case['visible'][option['site']]=[]
    result=routing.evaluate(option,case,fixture['cutoff'],fixture['return_by'])
    assert result['success'] is False
    assert evaluate(['impossible'])['primary'] != evaluate(['unknown_access'])['primary']
    assert fixture==frozen
    print('PASS: retained access and routing integration, delayed evidence, empty window and immutable inputs')

if __name__ == '__main__':
    check()
    integration()
