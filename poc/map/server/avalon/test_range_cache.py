import unittest
from unittest.mock import patch
from poc.map.server.avalon import range_cache
class Range(unittest.TestCase):
 def setUp(self):
  range_cache.frame_candidates.cache_clear()
  self.addCleanup(range_cache.frame_candidates.cache_clear)
 def test_invalid(self):
  self.assertIn('why',range_cache.grid_at('hr','wind','2026-12-23T01:00:00'))
 def test_native_precedence(self):
  with patch('poc.map.server.avalon.wn_precip.grid_at',return_value={'source':'current'}) as read:
   self.assertEqual(range_cache.grid_at('wn','precipitation','2026-12-23T01:00:00Z'),{'source':'current'})
 def test_outside(self):
  self.assertIn('why',range_cache.grid_at('wn','cloud','2050-01-01T00:00:00Z'))
 def test_cache_failure(self):
  from m4.cache import CacheError
  with patch('poc.map.server.avalon.range_cache.metadata',side_effect=CacheError('integrity')):
   self.assertIn('why',range_cache.grid_at('wn','cloud','2026-12-23T01:00:00Z'))
 def test_catalogue_cutoff(self):
  from poc.map.server.avalon.test_timeline_index import record
  with patch('poc.map.server.avalon.range_cache.catalogue_records',return_value=[record()]):
   d=range_cache.catalogue(anchor='2026-12-22T12:00:00Z',cutoff='2026-12-22T07:00:00Z',now='2026-12-22T12:00:00Z')
   self.assertEqual(d['records'],[])
   d=range_cache.catalogue(anchor='2026-12-22T12:00:00Z',now='2027-02-01T00:00:00Z')
   self.assertEqual(d['records'],[])
 def test_private_keys_removed(self):
  from datetime import datetime,timezone
  from unittest.mock import MagicMock
  key=dict(source='x',initialization='2026-12-22T00:00:00Z',valid='2026-12-23T01:00:00Z',revision='r',member='wn',field='cloud',level='surface',geometry='grid',region='avalon',release=None)
  parent=dict(key=dict(key,field='zarr/predictions.zarr/res_0p1/total_cloud_cover_mean/c/1/2'),receipt='2026-12-22T08:00:00Z',expires=1800000000,digest='parent')
  import json
  payload=dict(cells=[],parentKeys=[key],receipt=parent['receipt'],valid=key['valid'],initialization=key['initialization'],expires=1800000001)
  reader=MagicMock();reader.get.side_effect=[dict(payload=json.dumps(payload),key=key,expires=1800000001,digest='projection',receipt=parent['receipt']),parent]
  with patch('poc.map.server.avalon.range_cache.Reader',return_value=reader),patch('poc.map.server.avalon.range_cache.metadata',return_value=[dict(key=key)]):
   result=range_cache.grid_at('wn','cloud',key['valid'])
   self.assertNotIn('parentKeys',result)
   self.assertEqual(result['parentReceipts'][0]['field'],'total_cloud_cover_mean')
  self.assertEqual(result['expires'],parent['expires'])

 def test_non_native_hour_skips_member_decode(self):
  with patch('poc.map.server.avalon.wn_humidity.grid_at') as native,patch('poc.map.server.avalon.range_cache.metadata',return_value=[]):
   self.assertIn('why',range_cache.grid_at('wn','humidity','2026-12-24T00:00:00Z'))
   native.assert_not_called()


class CatalogueEligibility(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from m4.cache import Cache, Key

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.cache = Cache(Path(scratch.name) / 'catalogue.sqlite')
        self.valid = '2026-12-23T01:00:00+00:00'
        self.receipt = '2026-12-22T12:00:00+00:00'
        self.now_stamp = '2026-12-22T13:00:00+00:00'
        self.real_clock = range_cache.datetime.fromisoformat(self.now_stamp).timestamp()
        self.parent = Key('test-parent', '2026-12-22T00:00:00+00:00', self.valid,
                          '1', 'wn', 'wind', 'surface', 'avalon', 'fixture')
        self.frame = Key(range_cache.SOURCE, self.parent.initialization, self.valid,
                         '1', 'wn', 'wind', 'surface', 'avalon', 'fixture')
        for target, value in [('CAMPAIGN_CACHE', self.cache.path), ('_catalogue_snapshot', None)]:
            patcher = patch.object(range_cache, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch('poc.map.server.avalon.hr_full.records', return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(range_cache.time, 'time', side_effect=lambda: self.real_clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.put(self.parent, {}, expiry=self.real_clock + 10)
        self.replace_projection(1.125)

    def put(self, key, value, *, expiry):
        import hashlib
        import json
        from m4.cache import metadata_digest

        rights = dict(store=True, free=True)
        payload = json.dumps(value).encode()
        digest = hashlib.sha256(payload).hexdigest()
        identity = key.identity()
        metadata = metadata_digest(identity, self.receipt, expiry, rights, digest)
        with self.cache.transaction() as db:
            db.execute('INSERT OR REPLACE INTO objects VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (identity, key.source, key.region, key.valid, self.receipt, expiry,
                        json.dumps(rights), digest, payload, metadata))

    def replace_projection(self, point):
        expiry = self.real_clock + 100
        self.put(self.frame, dict(
            cells=[dict(index=1, value='12.5'), dict(index=1.0, value=point),
                   dict(index=2, value=None)],
            sites=dict(stjohns=1.0, whitbourne=2), parentKeys=[self.parent.normalized()],
            valid=self.valid, initialization=self.frame.initialization, source='Synthetic',
            receipt=self.receipt, expires=expiry,
        ), expiry=expiry)

    def records(self, cutoff=None):
        return range_cache.catalogue(cutoff=cutoff, now=self.now_stamp)['records']

    def test_cutoff_replacement_and_removal(self):
        [first] = self.records()
        self.assertEqual(first['pointValues'], [1.125, None])
        self.assertEqual(self.records(cutoff='2026-12-22T11:00:00+00:00'), [])
        self.assertEqual(self.records(cutoff=self.receipt), [first])

        self.replace_projection(-2.75)
        [replacement] = self.records()
        self.assertEqual(replacement['pointValues'], [-2.75, None])
        self.assertNotEqual(first['revision'], replacement['revision'])
        frame = range_cache.grid_at('wn', 'wind', self.valid)
        self.assertEqual(frame['cells'][1]['value'], -2.75)
        self.assertIsNone(frame['cells'][2]['value'])
        self.cache.delete(source=self.parent.source, region=self.parent.region)
        self.assertEqual(self.records(), [])
        self.assertIn('why', range_cache.grid_at('wn', 'wind', self.valid))

    def test_parent_expiry_invalidates_warm_catalogue(self):
        self.assertEqual(len(self.records()), 1)
        self.real_clock += 10
        self.assertEqual(self.records(), [])
        self.assertIn('why', range_cache.grid_at('wn', 'wind', self.valid))

    def test_replacement_still_checks_content_after_warm_read(self):
        from m4.cache import CacheError

        self.assertEqual(len(self.records()), 1)
        with self.cache.transaction() as db:
            db.execute('UPDATE objects SET payload = ? WHERE key = ?', (b'[]', self.parent.identity()))
        with self.assertRaisesRegex(CacheError, 'content integrity'):
            self.records()
        self.assertIn('why', range_cache.grid_at('wn', 'wind', self.valid))


class ProjectionJson(unittest.TestCase):
    def test_numeric_and_duplicate_key_semantics_match_standard_decoder(self):
        import json

        payload = (b'{"masked": null, "a": 99, "a": -0.0, "string": "10.0", '
                   b'"edge": [0.100000000000000005, 1.0000000000000001, 5e-324, '
                   b'2.225073858507201e-308, 1e308, 1e500, NaN, Infinity, -Infinity], '
                   b'"bool": true, "surrogate": "\\ud800"}')
        for raw in (payload, payload.replace(b', "surrogate": "\\ud800"', b''),
                    payload.decode().encode('utf-16')):
            with self.subTest(encoding=raw[:2]):
                actual = range_cache._projection_json(raw)
                self.assertEqual(json.dumps(actual), json.dumps(json.loads(raw)))

    def test_invalid_projection_is_rejected(self):
        import json

        for raw in (b'{"broken": 01}', b'{"broken": 1} trailing', b'{"broken": [1,]}'):
            with self.subTest(raw=raw), self.assertRaises(json.JSONDecodeError):
                range_cache._projection_json(raw)
