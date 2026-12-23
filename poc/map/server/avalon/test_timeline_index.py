import unittest
from poc.map.server.avalon.timeline_index import build_index, select, local


def record(**changes):
    r = dict(model='wn3', field='temperature', statistic='mean', grid='0.1', source='provider',
             initialization='2026-12-22T00:00:00Z', revision='1', receipt='2026-12-22T08:00:00Z',
             expires='2027-01-10T00:00:00Z', ready=True,
             validTimes=['2026-12-23T00:00:00Z','2026-12-23T01:00:00Z','2026-12-23T02:00:00Z','2026-12-23T03:00:00Z','2027-01-06T00:00:00Z'],
             cachedTimes=['2026-12-23T01:00:00Z'])
    return dict(r, **changes)


def build(rows):
    return build_index(rows, anchor='2026-12-22T12:00:00Z', cutoff='2026-12-22T12:00:00Z', now='2026-12-22T12:00:00Z')


class Timeline(unittest.TestCase):
    def test_union_and_run_pin(self):
        newer = record(initialization='2026-12-22T01:00:00Z', validTimes=['2026-12-23T01:00:00Z','2026-12-24T01:00:00Z'])
        idx = build([record(), newer])
        self.assertEqual(idx['start'], '2026-12-21T12:00:00Z')
        self.assertEqual(idx['end'], '2027-01-06T00:00:00Z')
        pick = lambda t, **kw: select(idx, model='wn3',field='temperature',valid=t,**kw)
        self.assertEqual(pick('2026-12-23T01:00:00Z')['initialization'], newer['initialization'])
        self.assertEqual(pick('2027-01-06T00:00:00Z')['initialization'], record()['initialization'])
        self.assertEqual(pick('2027-01-06T01:00:00Z')['status'], 'outside_coverage')
        self.assertEqual(pick('2027-01-06T00:00:00Z',run=newer['initialization'])['status'], 'outside_coverage')
        self.assertEqual(pick('2026-12-23T04:00:00Z')['status'], 'missing_step')

    def test_cutoff_expiry_and_duplicates(self):
        for r in [record(receipt='2026-12-22T13:00:00Z'), record(expires='2026-12-22T12:00:00Z'), record(ready=False), record(parentReceipts=['2026-12-22T13:00:00Z'])]:
            self.assertEqual(build([r])['records'], [])
        self.assertEqual(build([])['end'], '2026-12-22T12:00:00Z')
        with self.assertRaises(ValueError): build([record(), record()])
        with self.assertRaises(ValueError): build([record(cachedTimes=['2027-01-07T00:00:00Z'])])

    def test_provenance(self):
        idx=build([record(parentReceipts=['2026-12-22T09:00:00Z'],intervals={'2026-12-23T01:00:00Z':['2026-12-23T00:00:00Z','2026-12-23T01:00:00Z']})])
        r=select(idx,model='wn3',field='temperature',valid='2026-12-23T01:00:00Z')
        self.assertEqual(r['receipt'],'2026-12-22T09:00:00Z')
        self.assertIsNone(r['published'])
        self.assertEqual(r['status'],'cached')
        self.assertEqual(r['ageSeconds'],10800)
        self.assertEqual(len(r['interval']),2)
        self.assertEqual(select(idx,model='hrdps',field='temperature',valid=r['valid'])['status'],'outside_coverage')

    def test_frame_cutoffs_and_window(self):
        early=record(revision='early', receipt='2026-12-22T07:00:00Z')
        late=record(revision='late', receipt='2026-12-22T13:00:00Z')
        idx=build([early,late,record(revision='unready',ready=1),record(revision='futureobs',observationTime='2026-12-22T13:00:00Z')])
        self.assertEqual(len(idx['records']),1)
        args=dict(model='wn3',field='temperature')
        self.assertEqual(select(idx,valid='2026-12-23T01:00:00Z',**args)['revision'],'early')
        missing=select(idx,valid='2026-12-23T00:00:00Z',**args)
        self.assertEqual(missing['status'],'uncached')
        self.assertIsNone(missing['receipt'])
        self.assertIsNone(missing['ageSeconds'])
        self.assertEqual(missing['metadataReceipt'],early['receipt'])
        old=record(initialization='2026-12-01T00:00:00Z',validTimes=['2026-12-20T00:00:00Z'],cachedTimes=['2026-12-20T00:00:00Z'])
        self.assertEqual(select(build([old]),valid='2026-12-20T00:00:00Z',**args)['status'],'outside_coverage')

    def test_dst_and_baseline(self):
        self.assertEqual(local('2026-03-08T05:29:00Z')['iso'][11:16],'01:59')
        self.assertEqual(local('2026-03-08T05:30:00Z')['iso'][11:16],'03:00')
        self.assertEqual(local('2026-11-01T03:30:00Z')['fold'],0)
        self.assertEqual(local('2026-11-01T04:30:00Z')['fold'],1)
        self.assertEqual([local('2026-12-23T0%d:00:00Z'%h)['iso'][11:16] for h in range(4)],['20:30','21:30','22:30','23:30'])

if __name__=='__main__':unittest.main()
