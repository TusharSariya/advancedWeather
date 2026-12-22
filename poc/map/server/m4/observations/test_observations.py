import unittest
from m4.observations import parse_station

class Observations(unittest.TestCase):
    def parse(self, report='CYYT 222100Z AUTO 00000KT 0SM', **kw):
        args = dict(station='CYYT',latitude=47.62,longitude=-52.75,receipt='2026-12-22T21:01:00Z',cutoff='2026-12-22T21:30:00Z',synthetic=True)
        args.update(kw)
        return parse_station(('2026/12/22 21:00\n'+report).encode(), **args)
    def test_visibility(self):
        self.assertEqual(self.parse()['visibility']['value'],0)
        self.assertIsNone(self.parse('CYYT 222100Z AUTO 00000KT')['visibility'])
        self.assertEqual(self.parse('CYYT 222100Z 1 1/2SM')['visibility']['value'],1.5)
        self.assertEqual(self.parse('CYYT 222100Z P6SM')['visibility']['qualifier'],'greater_than')
    def test_remarks_and_synthetic(self):
        self.assertIsNone(self.parse('CYYT 222100Z RMK 10SM')['visibility'])
        self.assertEqual(self.parse()['status'],'synthetic')
    def test_time(self):
        self.assertEqual(self.parse(receipt='2026-12-22T22:00:00Z',synthetic=False)['status'],'late')
        self.assertEqual(self.parse(cutoff='2026-12-23T02:00:00Z',synthetic=False)['status'],'stale')
        with self.assertRaises(ValueError): self.parse('CYYT 222000Z 10SM')
        with self.assertRaises(ValueError): self.parse(receipt='2026-12-22T20:00:00Z')
    def test_geography_and_markers(self):
        row=self.parse()
        self.assertGreater(row['distanceKm']['whitbourne'],row['distanceKm']['st-johns'])
        self.assertEqual(row['nativeFlags'],['AUTO'])
        self.assertIsNone(row['sensorHeightM'])
        with self.assertRaises(ValueError): self.parse(latitude=float('nan'))
