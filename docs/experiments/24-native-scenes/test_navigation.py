import math
import unittest
from navigation import navigate, classify

M = dict(semi_major_axis=6378137, semi_minor_axis=6356752.31414,
         perspective_point_height=35786023, longitude_of_projection_origin=-75,
         sweep_angle_axis='x')

class Navigation(unittest.TestCase):
    def test_nadir(self):
        self.assertEqual(navigate(0, 0, M), (0, -75))

    def test_independent_forward_site(self):
        # Geodetic ECEF and line-of-sight forward transform independently
        # construct scan coordinates at the Newfoundland reference site.
        lat, lon = map(math.radians, (47.56, 22.29))
        a, b = M['semi_major_axis'], M['semi_minor_axis']
        n = a / math.sqrt(1-(1-b*b/a/a)*math.sin(lat)**2)
        X, Y, Z = n*math.cos(lat)*math.cos(lon), n*math.cos(lat)*math.sin(lon), n*b*b/a/a*math.sin(lat)
        dx = a+M['perspective_point_height']-X
        x = math.asin(Y/math.sqrt(dx*dx+Y*Y+Z*Z))
        y = math.atan2(Z, dx)
        actual = navigate(x, y, M)
        self.assertAlmostEqual(actual[0], 47.56, places=8)
        self.assertAlmostEqual(actual[1], -52.71, places=8)

    def test_invalid(self):
        self.assertIsNone(navigate(.2, .2, M))
        for changed in ({'sweep_angle_axis':'y'}, {'semi_minor_axis':0}):
            with self.assertRaises(ValueError): navigate(0, 0, dict(M, **changed))
        with self.assertRaises(ValueError): navigate(float('nan'), 0, M)

    def test_quality(self):
        for kwargs in ({'retrieved':False}, {'valid':False}):
            self.assertEqual(classify('clear', 0, {0}, **kwargs)['top'], 'unknown')
        self.assertEqual(classify('clear', None, {0})['top'], 'unknown')
        self.assertEqual(classify('clear', 0, {1})['top'], 'unknown')
        self.assertEqual(classify('cloudy', 0, {0}, high_cloud=True)['lower_layer'], 'unknown')

    def test_flat_diagnostic(self):
        self.assertAlmostEqual(2/math.tan(math.radians(10)), 11.342563639, places=8)
        self.assertLess(abs(2/math.tan(math.pi/2)), 1e-12)

if __name__ == '__main__': unittest.main()
