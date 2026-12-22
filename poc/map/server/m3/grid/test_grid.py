import copy
import json
import unittest
from m3.grid import Grid, IDENTITY

class GridTests(unittest.TestCase):
    def setUp(self):
        self.meta = dict(IDENTITY, Ni=5, Nj=5)
        self.decoded = dict(metadata=self.meta,
            latitudes=[47.3+r*.1 for r in range(5) for c in range(5)],
            longitudes=[306.3+c*.1 for r in range(5) for c in range(5)],
            values=[r*10+c for r in range(5) for c in range(5)])
        self.decoded['values'][12] = None
        self.grid = Grid(self.decoded, expected=self.meta)

    def test_asymmetric_roundtrip_mask_and_edges(self):
        cells = self.grid.crop()
        self.assertEqual(len(cells), 9)
        self.assertEqual(self.grid.lookup(47.4,-53.6)['index'], 6)
        self.assertEqual(self.grid.lookup(47.4,-53.6)['value'], 11)
        self.assertAlmostEqual(self.grid.lookup(47.4,-53.6)['distance_km'], 0)
        self.assertIsNone(self.grid.lookup(47.5,-53.5)['value'])
        self.assertEqual(self.grid.inverse(8)['column'], 3)
        self.assertIsNone(self.grid.lookup(49,-57))
        self.assertIsNone(self.grid.lookup(47.3,-53.7))
        self.assertIsNone(self.grid.corners(0))
        self.assertEqual(len(cells[0]['corners']),4)
        self.assertIn('null',json.dumps(cells,allow_nan=False))
        # Shared vertices remain identical between adjacent cells.
        self.assertEqual(cells[0]['corners'][1], cells[1]['corners'][0])

    def test_identity_and_coordinate_corruption(self):
        for key in ['iScansNegatively','jScansPositively','jPointsAreConsecutive','alternativeRowScanning']:
            data=copy.deepcopy(self.decoded)
            data['metadata'][key]=1-data['metadata'][key]
            with self.assertRaises(ValueError): Grid(data,expected=self.meta)
        for change in ('reverse','swap'):
            data=copy.deepcopy(self.decoded)
            if change=='reverse': data['latitudes'].reverse()
            else: data['latitudes'],data['longitudes']=data['longitudes'],data['latitudes']
            with self.assertRaises(ValueError):
                Grid(data,expected=self.meta,expected_fingerprint=self.grid.fingerprint)
        with self.assertRaises(ValueError): Grid(self.decoded)

    def test_retained_point_geometry(self):
        from pathlib import Path
        from m3.grid import distance_km
        root=Path(__file__).resolve().parents[5]
        evidence=json.loads((root/'docs/experiments/22-hrdps-fields/extract.json').read_text())[0]
        for cell,index in zip(evidence['cells'],(2552475,2494042)):
            self.assertEqual(cell['index'],index)
            actual=float(distance_km(cell['requested_lat'],cell['requested_lon'],cell['lat'],cell['lon']))
            self.assertAlmostEqual(actual,cell['distance'],delta=.001)
            row,col=divmod(index,evidence['metadata']['Ni'])
            self.assertEqual(row*2540+col,index)

    def test_independent_eccodes_lookup(self):
        import eccodes as ec
        h = ec.codes_grib_new_from_samples('rotated_ll_sfc_grib2')
        try:
            settings = dict(Ni=5, Nj=5, latitudeOfFirstGridPointInDegrees=48,
                longitudeOfFirstGridPointInDegrees=306,
                latitudeOfLastGridPointInDegrees=47.6,
                longitudeOfLastGridPointInDegrees=306.4,
                iDirectionIncrementInDegrees=.1, jDirectionIncrementInDegrees=.1,
                latitudeOfSouthernPoleInDegrees=-90,
                longitudeOfSouthernPoleInDegrees=0, jScansPositively=0)
            for key,value in settings.items(): ec.codes_set(h,key,value)
            ec.codes_set_values(h, list(range(25)))
            meta={key:ec.codes_get(h,key) for key in IDENTITY}
            g=Grid(dict(metadata=meta,values=list(range(25)),
                latitudes=ec.codes_get_array(h,'latitudes'),
                longitudes=ec.codes_get_array(h,'longitudes')),expected=meta)
            bounds=(47,49,-55,-52)
            for index in (6,12):
                point=g.inverse(index)
                independent=ec.codes_grib_find_nearest(h,point['lat'],point['lon'])[0]
                actual=g.lookup(point['lat'],point['lon'],bounds)
                self.assertEqual(actual['index'], independent['index'])
                self.assertEqual(actual['value'], independent['value'])
            edge=g.inverse(0)
            self.assertEqual(ec.codes_grib_find_nearest(h,edge['lat'],edge['lon'])[0]['index'],0)
            self.assertIsNone(g.lookup(edge['lat'],edge['lon'],bounds))
        finally: ec.codes_release(h)

if __name__=='__main__': unittest.main()
