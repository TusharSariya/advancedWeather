"""Synthetic arithmetic and fallback proof only; no frame processing or fitted skill."""
import math
import unittest


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def predict(row, stage=7):
    keys = ('twilight', 'moon', 'snow', 'cloud', 'humidity', 'aerosol')
    flags = []
    value = row['static']
    if not finite_number(value) or value < 0:
        raise ValueError('static background must be finite and nonnegative')
    for key in keys[:stage - 1]:
        correction = row.get(key)
        if key == 'moon' and 'moon_direct' in row:
            geometry = [row.get(key) for key in
                        ('moon_direct', 'moon_diffuse', 'moon_alt', 'ridge_alt')]
            if all(finite_number(value) for value in geometry):
                direct, diffuse, altitude, ridge = geometry
                correction = diffuse + (direct if altitude > ridge else 0.)
            else:
                correction = None
        if key == 'snow' and row.get('snow_obscured'):
            correction = None
        if not finite_number(correction):
            flags.append(key + '_unknown_baseline')
        else:
            value += correction
    # Ridge blocks direct Moon, not the illuminated atmosphere: never zero
    # the entire lunar term merely because the Moon is locally hidden.
    return value, flags


def metrics(rows, stage):
    errors = [predict(r, stage)[0] - r['synthetic_background'] for r in rows]
    return len(errors), sum(errors)/len(errors), sum(map(abs, errors))/len(errors)


def snr(background, transmission=1):
    # 100 arcsec^2, 1 arcsec/pixel, 300 seconds, signal 0.2 e-/s/arcsec^2.
    signal = .2 * transmission * 100 * 300
    sky = background * 100 * 300
    variance = signal + sky + .01 * 100 * 300 + 100 * 3**2
    return signal / math.sqrt(variance)


ROWS = [dict(night='synthetic-dark', sector='A', static=1., twilight=0., moon=0.,
             snow=0., cloud=0., humidity=0., aerosol=0., synthetic_background=1.1),
        dict(night='synthetic-moonlit', sector='A', static=1., twilight=.1, moon=1.,
             snow=.2, cloud=.3, humidity=.1, aerosol=.3, synthetic_background=3.1)]


class Checks(unittest.TestCase):
    def test_metrics(self):
        self.assertAlmostEqual(metrics(ROWS, 1)[1], -1.1)
        self.assertAlmostEqual(metrics(ROWS, 7)[2], .1)

    def test_missing_and_cloud_obscured(self):
        row = dict(ROWS[1], aerosol=None, snow_obscured=True)
        value, flags = predict(row)
        self.assertAlmostEqual(value, 2.5)
        self.assertEqual(flags, ['snow_unknown_baseline', 'aerosol_unknown_baseline'])

    def test_ridge(self):
        above = dict(ROWS[1], moon_direct=.6, moon_diffuse=.4, moon_alt=12, ridge_alt=10)
        below = dict(ROWS[1], moon_direct=.6, moon_diffuse=.4, moon_alt=8, ridge_alt=10)
        # These lunar values are supplied synthetic diffuse + direct terms,
        # not a fitted geometric scattering law.
        self.assertGreater(predict(below)[0], below['static'])
        self.assertGreater(predict(above)[0], predict(below)[0])

    def test_unknown_not_zero(self):
        self.assertTrue(predict(dict(ROWS[1], aerosol=None))[1])
        self.assertFalse(predict(dict(ROWS[1], aerosol=0.))[1])

    def test_invalid_predictors_are_unknown(self):
        for bad in (float('nan'), float('inf'), 'unknown', True):
            with self.subTest(bad=bad):
                value, flags = predict(dict(ROWS[1], aerosol=bad))
                self.assertAlmostEqual(value, 2.7)
                self.assertEqual(flags, ['aerosol_unknown_baseline'])
                with self.assertRaises(ValueError):
                    predict(dict(ROWS[1], static=bad))

    def test_missing_moon_geometry_is_unknown(self):
        row = dict(ROWS[1], moon_direct=.6, moon_diffuse=.4, moon_alt=12)
        self.assertEqual(predict(row)[1], ['moon_unknown_baseline'])
        row['ridge_alt'] = float('nan')
        self.assertEqual(predict(row)[1], ['moon_unknown_baseline'])

    def test_fixed_target_two_bearings_and_assumptions(self):
        # Invented directional baselines, not a measured bearing profile.
        first = dict(ROWS[1], sector='synthetic-090-deg', static=1.)
        second = dict(first, sector='synthetic-270-deg', static=2.)
        self.assertAlmostEqual(predict(second)[0] - predict(first)[0], 1.)
        self.assertGreater(snr(predict(first)[0]), snr(predict(second)[0]))
        for row in (first, second):
            reduced = dict(row, moon=0., snow=0.)
            self.assertAlmostEqual(predict(row)[0] - predict(reduced)[0], 1.2)
            self.assertEqual(row['moon'], 1.)
            self.assertEqual(row['snow'], .2)

    def test_signal_background_separate(self):
        self.assertGreater(snr(1), snr(3, .8))
        self.assertGreater(snr(3), snr(3, .8))


if __name__ == '__main__':
    result = unittest.main(exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
    print('SYNTHETIC ONLY: stage, n, signed bias, MAE [e-/s/arcsec^2]')
    for stage in range(1, 8):
        print(stage, *[round(v, 6) for v in metrics(ROWS, stage)])
    for row in ROWS:
        print(row['night'], row['sector'], 'invented label', row['synthetic_background'],
              'static', predict(row, 1)[0], 'full', predict(row)[0])
    print('SYNTHETIC SNR dark / bright:', round(snr(1), 3), round(snr(3, .8), 3))
