"""Offline synthetic replay for the three object classes in #711."""
from dataclasses import asdict, replace
from hashlib import sha256
import json
from math import cos, radians, sin, sqrt
import sys
import unittest

from .event_geometry import EventSpec, ObserverSite, PUBLIC_SITES, Provenance, utc
from .object_geometry import Comet, ECLIPTIC, EQUATORIAL, Field, Identity, Radiant, _comet_vector, object_position


START = '2027-01-10T00:00:00Z'
MID = '2027-01-11T00:00:00Z'
END = '2027-01-12T00:00:00Z'
RECEIPT = '2027-01-09T21:00:00Z'
NOW = utc(RECEIPT)


def provenance(key, frame=EQUATORIAL):
    return Provenance(
        'Invented #711 input', 'simulation', 'UTC', frame, None, ('fixture-v1',),
        key, START, END, None, 'Synthetic pointing uncertainty ±0.5°; no calibration',
        None, None, None, RECEIPT, None, "",
    )


FIELD = Field(Identity('fixture-field', 'Example field', ('shared name', 'field alias')),
              provenance('fixed-field'), START, 20, 50, 1.2, 0.6, 35, 'V', 8)
OTHER = replace(FIELD, identity=Identity('fixture-other', 'Other field', ('shared name',)))
RADIANT = Radiant(Identity('fixture-shower', 'Example radiant'), provenance('activity-window'),
                  START, 20, 50, 1, 0, '2027-01-10T18:00:00Z', '2027-01-11T06:00:00Z', 25)
COMET = Comet(Identity('fixture-comet', 'Example comet'), provenance('orbit-window', ECLIPTIC),
              START, 2, 0.1, 10, 64, 40, 15, 102, 9)
def with_digest(record):
    data = asdict(record)
    digest = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return replace(record, provenance=replace(record.provenance, content_sha256=digest))


FIELD, OTHER, RADIANT, COMET = RECORDS = tuple(map(with_digest, (FIELD, OTHER, RADIANT, COMET)))


def view(target, selected=MID, site='st-johns', records=RECORDS,
         cutoff=RECEIPT, setup=None, mode='replay', now=NOW):
    spec = EventSpec(target, PUBLIC_SITES[site], cutoff, START, '2027-01-13T00:00:00Z', setup)
    return object_position(spec, selected, records, mode, now)


def trace():
    def summarize(row):
        return {key: row[key] for key in ('status', 'identity', 'selected_utc', 'epoch_utc',
                                         'model', 'context', 'provenance', 'points')}

    return {
        'simulation': True,
        'views': {
            site: {record.identity.id: summarize(view(record.identity.id, site=site))
                   for record in (FIELD, RADIANT, COMET)}
            for site in PUBLIC_SITES
        },
        'checks': {
            'radiant_ra_deg': [view('fixture-shower', when)['context']['ra_deg']
                               for when in (START, MID, END)],
            'ambiguous': view('shared name')['candidates'],
            'undated': view('fixture-comet', records=(replace(COMET, epoch_utc=None),))['reason'],
            'out_of_activity': view('fixture-shower', '2027-01-12T00:00:01Z')['reason'],
        },
    }


class ObjectGeometryTest(unittest.TestCase):
    def test_linear_radiant_and_peak_interval(self):
        results = [view('fixture-shower', when) for when in (START, MID, END)]
        self.assertEqual([row['context']['ra_deg'] for row in results], [20, 21, 22])
        self.assertEqual(results[1]['context']['ideal_zenithal_hourly_rate'], 25)
        self.assertEqual(results[1]['context']['peak_utc_interval'],
                         ['2027-01-10T18:00:00Z', '2027-01-11T06:00:00Z'])
        self.assertIn('linear', results[1]['model'])
        wrapped = replace(RADIANT, ra_deg=359.5)
        self.assertAlmostEqual(view('fixture-shower', records=(wrapped,))['context']['ra_deg'], 0.5)

    def test_canonical_identity_and_field_extent(self):
        ambiguous = view('shared name')
        self.assertEqual(ambiguous['points'], [])
        self.assertEqual(ambiguous['candidates'], ['fixture-field', 'fixture-other'])
        self.assertEqual(view('fixture-field')['identity']['id'], 'fixture-field')
        self.assertEqual(view('missing')['reason'], 'No matching target.')
        first, second = [view(' FIELD Alias ', site=site) for site in PUBLIC_SITES]
        for row in (first, second):
            self.assertEqual(row['identity']['id'], FIELD.identity.id)
            self.assertEqual(row['context']['major_diameter_deg'], 1.2)
            self.assertEqual(row['context']['minor_diameter_deg'], 0.6)
            self.assertEqual(row['context']['position_angle_east_of_north_deg'], 35)
            self.assertEqual(row['provenance']['evidence'], 'simulation')
        self.assertNotEqual(first['points'], second['points'])

    def test_equatorial_eastern_horizon_control(self):
        # At J2000 the chosen longitude puts RA zero on the local meridian.
        # RA 90 degrees on the celestial equator then lies due east.
        epoch = '2000-01-01T12:00:00Z'
        site = ObserverSite('synthetic-equator', 0, 79.53938163, 0, 'WGS84 ellipsoid')
        spec = EventSpec('fixture-field', site, epoch, epoch, epoch)
        control = replace(FIELD, ra_deg=90, dec_deg=0, epoch_utc=epoch,
                          provenance=replace(FIELD.provenance, valid_start_utc=epoch, valid_end_utc=epoch))
        point, = object_position(spec, epoch, (control,), 'reference', NOW)['points']
        self.assertAlmostEqual(point['azimuth_deg'], 90)
        self.assertAlmostEqual(point['altitude_deg'], 0)

    def test_circular_comet_period_control(self):
        # At 4 AU the two-body period is eight Earth periods. In one Earth
        # revolution the comet moves 45 degrees while Earth returns to x = 1.
        control = replace(COMET, semimajor_axis_au=4, eccentricity=0, inclination_deg=0,
                          ascending_node_deg=0, argument_of_perihelion_deg=0,
                          mean_anomaly_deg=0, earth_longitude_at_epoch_deg=0)
        self.assertEqual(_comet_vector(control, 0), (3, 0, 0))
        tilt = radians(23.4392911)
        expected = (2 * sqrt(2) - 1, 2 * sqrt(2) * cos(tilt), 2 * sqrt(2) * sin(tilt))
        for actual, reference in zip(_comet_vector(control, 365.256), expected):
            self.assertAlmostEqual(actual, reference)

    def test_comet_moves_and_keeps_identity_at_both_sites(self):
        first, second = [view('fixture-comet', site=site) for site in PUBLIC_SITES]
        for row in (first, second):
            self.assertEqual(row['identity']['id'], COMET.identity.id)
            self.assertEqual(row['epoch_utc'], START)
            self.assertIn('±0.5°', row['provenance']['uncertainty'])
            self.assertEqual(row['context']['absolute_magnitude_parameter'], 9)
        self.assertNotEqual(first['points'], second['points'])
        self.assertNotEqual(first['points'][0]['altitude_deg'],
                            view('fixture-comet', START)['points'][0]['altitude_deg'])

    def test_reject_undated_unsupported_and_invalid_inputs(self):
        for selected, record, gap in (
            (MID, replace(COMET, epoch_utc=None), 'epoch is missing'),
            ('2027-01-12T00:00:01Z', COMET, 'outside supported coverage'),
            ('2027-01-12T00:00:01Z', RADIANT, 'outside supported coverage'),
            (MID, replace(RADIANT, peak_end_utc='2027-01-13T00:00:00Z'), 'outside activity support'),
            (MID, replace(FIELD, major_diameter_deg=0.1), 'extent'),
            (MID, replace(COMET, eccentricity=0.95), 'solver domain'),
            (MID, replace(FIELD, provenance=replace(FIELD.provenance, frame='unknown')), 'frame'),
        ):
            with self.subTest(gap=gap, record=record.identity.id):
                row = view(record.identity.id, selected, records=(record,))
                self.assertEqual(row['points'], [])
                self.assertIn(gap, row['reason'])

    def test_cutoff_setup_expiry_and_unknown_receipt(self):
        late = replace(FIELD, provenance=replace(FIELD.provenance,
                                                complete_receipt_utc='2027-01-09T21:30:00Z'))
        self.assertEqual(view('fixture-field', records=(late,))['points'], [])
        reference = view('fixture-field', records=(late,), mode='reference')
        self.assertTrue(reference['points'])
        self.assertFalse(reference['replay_eligible'])
        no_receipt = replace(FIELD, provenance=replace(FIELD.provenance, complete_receipt_utc=None))
        self.assertEqual(view('fixture-field', records=(no_receipt,))['points'], [])
        self.assertIn('setup', view('fixture-field', setup=END)['reason'])
        expired = replace(FIELD, provenance=replace(FIELD.provenance, expires_utc=RECEIPT))
        for mode in ('reference', 'replay'):
            self.assertIn('expired', view('fixture-field', records=(expired,), mode=mode)['reason'])


if __name__ == '__main__':
    if sys.argv[1:] == ['--trace']:
        print(json.dumps(trace(), indent=2, allow_nan=False))
    else:
        unittest.main()
