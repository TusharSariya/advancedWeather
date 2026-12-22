"""Persistent, offline cutoff decisions referencing immutable PackageStore data."""
from datetime import timedelta
import json
import sqlite3
from ..packages import canonical, digest, PackageError
from ..schema import utc


class CutoffError(ValueError):
    pass


class CutoffStore:
    def __init__(self, packages):
        self.packages = packages
        self.path = packages.root / 'decisions.sqlite3'
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS decisions (key TEXT PRIMARY KEY, body TEXT NOT NULL, hash TEXT NOT NULL)')

    def _candidate(self, package_id, cutoff):
        p = self.packages.get(package_id)  # verifies bytes, identity and current retention
        m, i = p['manifest'], p['identity']
        if m.get('schemaVersion') != 1 or m.get('source') != i['provider']:
            raise CutoffError('manifest identity mismatch')
        if m.get('fullReceiptUtc') is None:
            raise CutoffError('unknown complete receipt')
        receipt, run = utc(m['fullReceiptUtc']), utc(i['run'])
        issue = utc(m['issueUtc']) if m['issueUtc'] is not None else None
        release = utc(m['releaseUtc']) if m['releaseUtc'] is not None else None
        if (run > receipt or issue is not None and not run <= issue <= receipt
                or release is not None and not (issue or run) <= release <= receipt):
            raise CutoffError('invalid timing order')
        if receipt > cutoff:
            raise CutoffError('received after cutoff')
        frames = m['frames']
        expected = {run + timedelta(hours=h) for h in i['leads']}
        if not frames or len(frames) != len(expected) or {utc(f['validUtc']) for f in frames} != expected:
            raise CutoffError('incomplete run')
        if len({f['file'] for f in frames}) != len(frames):
            raise CutoffError('duplicate frame')
        records = []
        for f in sorted(frames, key=lambda f: utc(f['validUtc'])):
            if f['file'] not in p['objects']:
                raise CutoffError('missing frame object')
            for field, expected_value in (('revision', i['revision']), ('run', i['run']), ('source', i['provider'])):
                if field in f and f[field] != expected_value:
                    raise CutoffError('mixed-version rows')
            original_hash = f['sha256']
            if not isinstance(original_hash, str) or len(original_hash) != 64 or any(c not in '0123456789abcdef' for c in original_hash):
                raise CutoffError('invalid source hash')
            records.append({'file': f['file'], 'validUtc': f['validUtc'], 'sourceSha256': original_hash,
                            'sha256': p['objects'][f['file']]['sha256']})
        return (run, issue or run, receipt), {'packageId': p['id'], 'revision': i['revision'], 'records': records}

    def freeze(self, decision_utc, revision, selector):
        """Freeze once per decision UTC/revision. selector is identity minus revision.

        Equal top timing ranks are excluded rather than ordering revision labels.
        A changed selector requires a new decision revision.
        """
        cutoff = utc(decision_utc)
        if not isinstance(revision, str) or not revision.strip():
            raise CutoffError('decision revision required')
        if set(selector) != {'provider', 'run', 'leads', 'field', 'level', 'member', 'grid'}:
            raise CutoffError('complete selector required')
        key = canonical([cutoff.isoformat(), revision])
        with sqlite3.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT body, hash FROM decisions WHERE key=?', (key,)).fetchone()
            if old:
                result = self._decode(old)
                if result['selector'] != selector:
                    raise CutoffError('decision already frozen with another selector')
                self._verify(result)
                return result
            candidates, excluded = [], []
            for p in self.packages.catalogue():
                if any(p['identity'].get(k) != v for k, v in selector.items()):
                    continue
                try:
                    candidates.append(self._candidate(p['id'], cutoff))
                except (ValueError, KeyError, TypeError) as exc:
                    excluded.append({'packageId': p['id'], 'reason': str(exc)})
            selected = None
            if candidates:
                best = max(rank for rank, _ in candidates)
                winners = [record for rank, record in candidates if rank == best]
                if len(winners) == 1:
                    selected = winners[0]
                else:
                    excluded.extend({'packageId': r['packageId'], 'reason': 'unresolvable timing tie'} for r in winners)
            result = {'decisionUtc': cutoff.isoformat().replace('+00:00', 'Z'), 'decisionRevision': revision,
                      'selector': selector, 'selected': selected,
                      'excluded': sorted(excluded, key=lambda x: x['packageId'])}
            raw = canonical(result)
            db.execute('INSERT INTO decisions VALUES (?, ?, ?)', (key, raw, digest(raw.encode())))
            return result

    @staticmethod
    def _decode(row):
        if digest(row[0].encode()) != row[1]:
            raise CutoffError('decision integrity failure')
        return json.loads(row[0])

    def _verify(self, result):
        if result['selected'] is not None:
            _, actual = self._candidate(result['selected']['packageId'], utc(result['decisionUtc']))
            if actual != result['selected']:
                raise CutoffError('frozen record mismatch')

    def reopen(self, decision_utc, revision):
        key = canonical([utc(decision_utc).isoformat(), revision])
        with sqlite3.connect(self.path) as db:
            row = db.execute('SELECT body, hash FROM decisions WHERE key=?', (key,)).fetchone()
        if row is None:
            raise CutoffError('unknown decision')
        result = self._decode(row)
        self._verify(result)
        return result
