"""Offline synthetic point-emission experiment; no radiometric prediction."""
from math import sin, cos, radians, degrees, atan2, hypot, isfinite


def project(lat, lon, height, frame='geographic', observer=(48, -53)):
    if frame != 'geographic':
        raise ValueError('Magnetic coordinates require an external dated transformation')
    if not all(isfinite(x) for x in (lat, lon, height)) or not -90 <= lat <= 90 or not -180 <= lon <= 180 or height <= 0:
        raise ValueError('Invalid geographic emission')
    # Default fixture observer at 48 N, 53 W. Spherical ENU, true north.
    p, l, p0, l0 = map(radians, (lat, lon, *observer))
    radius = 6371.0
    x = (radius + height)*cos(p)*cos(l)-radius*cos(p0)*cos(l0)
    y = (radius + height)*cos(p)*sin(l)-radius*cos(p0)*sin(l0)
    z = (radius + height)*sin(p)-radius*sin(p0)
    east = -sin(l0)*x+cos(l0)*y
    north = -sin(p0)*cos(l0)*x-sin(p0)*sin(l0)*y+cos(p0)*z
    up = cos(p0)*cos(l0)*x+cos(p0)*sin(l0)*y+sin(p0)*z
    horizontal = hypot(east, north)
    return (None if horizontal < 1e-8 else degrees(atan2(east, north)) % 360,
            degrees(atan2(up, horizontal)))


def clearance(el, bounds):
    if el < 0:
        return 'blocked'
    if bounds is None:
        return 'unknown'
    low, high = bounds
    return 'blocked' if el <= low else 'eligible' if el > high else 'unknown'


def outcome(geometry='eligible', cloud='clear', background='dark', timing='usable',
            coverage=600, optical=None, duration=600, footprint=True, period=True):
    # Evidence label is separate from geometry or forecast usability.
    label = optical if footprint and period and duration >= 600 and optical in ('positive', 'negative') else 'unknown'
    guidance = 'limited' if timing != 'usable' or coverage is None or coverage < 600 else 'candidate'
    if geometry == 'blocked' or cloud == 'opaque' or background == 'bright':
        guidance = 'excluded'
    elif geometry != 'eligible' or cloud != 'clear' or background != 'dark':
        guidance = 'limited'
    return guidance, label


def main():
    print('case,height_km,azimuth_deg,elevation_deg,terrain,overhead_only')
    results = {}
    for name, lat, bounds in [('north', 55, (8, 10)), ('overhead', 48, (8, 10)), ('south', 43, (0, 2))]:
        for h in (110, 250):
            az, el = project(lat, -53, h)
            state = clearance(el, bounds)
            results[name, h] = state
            print(f'{name},{h},{"undefined" if az is None else f"{az:.2f}"},{el:.2f},{state},{el >= 80}')
    assert results['north', 110] == 'blocked'
    assert results['north', 250] == 'eligible'
    assert results['overhead', 110] == results['overhead', 250] == 'eligible'
    assert results['south', 110] == results['south', 250] == 'eligible'
    assert abs(project(48, -53, 110)[1]-90) < 1e-9
    assert abs(project(43, -53, 110)[0]-180) < 1e-9
    assert project(-48, 127, 110)[1] < 0
    assert clearance(-1, (-3, -2)) == 'blocked'
    assert clearance(9, (8, 10)) == clearance(90, None) == 'unknown'
    assert outcome(optical='positive')[1] == 'positive'  # camera channel only
    assert outcome()[1] == 'unknown'  # independent visual channel
    assert outcome(timing='expired')[0] == 'limited'
    assert outcome(coverage=None)[0] == 'limited'  # OVATION instant
    assert outcome(cloud='unknown')[0] == 'limited'
    assert outcome(cloud='opaque')[0] == 'excluded'
    assert outcome(background='bright')[0] == 'excluded'
    assert outcome(background='unknown')[0] == 'limited'
    for args in ({'footprint':False}, {'period':False}, {'duration':599}):
        assert outcome(optical='positive', **args)[1] == 'unknown'
    assert outcome(optical='negative')[1] == 'negative'
    for args in ((55, -53, 110, 'magnetic'), (91, -53, 110), (55, -53, float('nan'))):
        try:
            project(*args)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid input accepted')
    print('PASS: geometry, direction, height, missing evidence, duration, coverage and method guards')


if __name__ == '__main__':
    main()
