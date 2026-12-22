"""Synthetic geometry contract checks; these are not provider observations."""
import math
import unittest
from m4.terrain.geometry import destination, intersection, polygons, ray_distance, selection


def square(w,s,e,n):
    return [[w,s],[e,s],[e,n],[w,n],[w,s]]


class GeometryChecks(unittest.TestCase):
    def test_bearings_and_wrap(self):
        origin,bearing=selection('st-johns',360)
        self.assertEqual(bearing,0)
        north=destination(origin,0,1000)
        east=destination(origin,90,1000)
        self.assertGreater(north[1],origin[1]);self.assertAlmostEqual(north[0],origin[0])
        self.assertGreater(east[0],origin[0])
        for value in (float('nan'),float('inf')):
            with self.assertRaises(ValueError):selection('st-johns',value)
        with self.assertRaises(ValueError):selection('private',0)

    def test_intersections_and_holes(self):
        origin=[0,0]
        east={'type':'Polygon','coordinates':[square(.001,-.001,.002,.001)]}
        self.assertAlmostEqual(ray_distance(origin,90,east),111.1949,places=3)
        self.assertIsNone(ray_distance(origin,270,east))
        self.assertEqual(ray_distance([.0015,0],0,east),0)
        self.assertEqual(intersection([0,0],[1,0],[.5,0],[2,0]),.5)
        hollow={'type':'Polygon','coordinates':[square(-.002,-.002,.002,.002),square(-.001,-.001,.001,.001)]}
        self.assertAlmostEqual(ray_distance(origin,90,hollow),111.1949,places=3)
        self.assertIsNone(ray_distance(origin,90,{'type':'Polygon','coordinates':[square(.02,-.001,.021,.001)]}))
        multi={'type':'MultiPolygon','coordinates':[east['coordinates']]}
        self.assertAlmostEqual(ray_distance(origin,90,multi),111.1949,places=3)

    def test_bad_geometry(self):
        for value in ({'type':'Point','coordinates':[0,0]}, {'type':'Polygon','coordinates':[]}, {'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[0,1]]]}, {'type':'Polygon','coordinates':[square(float('nan'),0,1,1)]}):
            with self.assertRaises(ValueError):polygons(value)


if __name__=='__main__':unittest.main()
