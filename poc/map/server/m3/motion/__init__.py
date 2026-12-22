"""Offline binary translation diagnostic, never a forecast."""
from math import tan, radians, isfinite
from m3.scans import utc


def measure(first, second, cutoff):
    """East is +x, north is +y; require unique exact match on common support."""
    def gap(reason):
        return {'evidence': 'synthetic', 'status': 'withheld', 'reason': reason}
    if first is None or second is None:
        return gap('missing_scan')
    if any(s.get('evidence') != 'synthetic' for s in (first, second)):
        return gap('real_navigation_unverified')
    if first['projection'] != second['projection']:
        return gap('incompatible_projection')
    for scan in (first, second):
        if not scan.get('received_at'):
            return gap('missing_receipt')
        if utc(scan['received_at']) < utc(scan['valid_at']):
            return gap('receipt_before_validity')
        if max(utc(scan['received_at']), utc(scan['valid_at']), utc(scan['issued_at'])) > utc(cutoff):
            return gap('not_yet_available')
        for field in ('mask', 'quality'):
            a = scan[field]
            if len(a) != 8 or any(len(row) != 8 for row in a):
                raise ValueError('8 by 8 arrays required')
        if any(v not in (0, 1) for row in scan['mask'] for v in row):
            raise ValueError('binary mask required')
    elapsed = (utc(second['valid_at']) - utc(first['valid_at'])).total_seconds()
    if elapsed != 600:
        return gap('scan_gap')
    # The SAME source coordinates support every candidate, preventing coverage
    # changes from improving one candidate's score. Search +/-2 cells.
    offsets = [(x, y) for x in range(-2, 3) for y in range(-2, 3)]
    support = [(x, y) for y in range(2, 6) for x in range(2, 6)
               if first['quality'][y][x] == 0 and all(
                   second['quality'][y+dy][x+dx] == 0 for dx, dy in offsets)]
    if len(support) < 12:
        return gap('insufficient_valid_pixels')
    values = [first['mask'][y][x] for x, y in support]
    if len(set(values)) < 2:
        return gap('ambiguous_match')
    matches = [(dx, dy) for dx, dy in offsets if all(
        first['mask'][y][x] == second['mask'][y+dy][x+dx] for x, y in support)]
    if len(matches) != 1:
        return gap('ambiguous_match' if len(matches) > 1 else 'no_exact_match')
    dx, dy = matches[0]
    return {'evidence': 'synthetic', 'status': 'measured', 'dx_cells': dx,
            'dy_cells': dy, 'elapsed_seconds': elapsed, 'support_pixels': len(support),
            'scan_ids': [first['id'], second['id']], 'units': 'cells, not calibrated probability'}


def sample_coordinates(result, height_km, elevation_deg):
    """#24 eastward flat-layer sightline; retrospective translation only.

    Synthetic cells are 5 km, observer at (2, 3), north-up array.
    """
    if not isfinite(height_km) or height_km < 0 or not isfinite(elevation_deg) or not 0 < elevation_deg <= 90:
        raise ValueError('nonnegative height and elevation (0,90] required')
    if result['status'] != 'measured':
        return None
    distance = 0 if elevation_deg == 90 else height_km / tan(radians(elevation_deg))
    x, y = 2 + distance / 5, 3
    return {'height_km': height_km, 'east_range_km': distance,
            'second_scan_xy': [x, y],
            'first_scan_xy': [x-result['dx_cells'], y-result['dy_cells']],
            'inside_pair': 0 <= x < 8 and 0 <= x-result['dx_cells'] < 8 and 0 <= y-result['dy_cells'] < 8}
