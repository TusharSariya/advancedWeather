"""Offline validation of one retained NASA instantaneous shadow feature."""
import copy
import json
import math
from pathlib import Path
from proof import inside, distance

ROOT = Path(__file__).parent

def ring_at(record, utc):
    if utc != record['timestamp_utc'] or record['native_key'] + 'Z' != utc:
        raise ValueError('unavailable_time')
    fc = record['feature_collection']
    if fc['type'] != 'FeatureCollection' or len(fc['features']) != 1:
        raise ValueError('unsupported_collection')
    feature = fc['features'][0]
    if feature['properties']['UTCTime'] != utc[11:19]:
        raise ValueError('time_mismatch')
    geometry = feature['geometry']
    if geometry['type'] != 'Polygon' or len(geometry['coordinates']) != 1:
        raise ValueError('unsupported_geometry')
    ring = geometry['coordinates'][0]
    if len(ring) < 4 or ring[0] != ring[-1]:
        raise ValueError('unclosed_ring')
    if any(len(p) != 2 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in p)
           or not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90) for p in ring):
        raise ValueError('invalid_coordinate')
    # Preserve native fixture but remove adjacent duplicates in the working ring.
    unique = [ring[0]]
    for point in ring[1:]:
        if point != unique[-1]:
            unique.append(point)
    if len({tuple(p) for p in unique}) < 3:
        raise ValueError('degenerate_ring')
    # Local longitude/latitude ring only. Translate before the shoelace sum
    # to avoid cancellation from a large coordinate origin.
    x0, y0 = unique[0]
    twice_area = math.fsum(
        (a[0]-x0)*(b[1]-y0) - (b[0]-x0)*(a[1]-y0)
        for a, b in zip(unique, unique[1:])
    )
    if twice_area == 0:
        raise ValueError('degenerate_ring')
    return unique[:-1]

def reject(record, utc, reason):
    try:
        ring_at(record, utc)
    except ValueError as error:
        assert str(error) == reason
    else:
        raise AssertionError('negative case accepted')

def main():
    record = json.loads((ROOT/'shadow.json').read_text())
    utc = '2024-04-08T19:44:00Z'
    ring = ring_at(record, utc)
    assert distance((0,0),(1,1),(1,1)) > 0
    for point, expected in [((-55.065,48.4183333333),True),((-55.065,46.8),False)]:
        assert inside(point,ring) == expected
        margin = min(distance(point,a,b) for a,b in zip(ring,ring[1:]+ring[:1]))
        assert margin > 20
        print(f'PASS: {utc} inside={expected}, boundary distance {margin:.2f} km')
    duplicated = copy.deepcopy(record)
    native = duplicated['feature_collection']['features'][0]['geometry']['coordinates'][0]
    native.insert(1,native[0][:])
    assert ring_at(duplicated,utc) == ring
    reject(record,'2024-04-08T19:44:01Z','unavailable_time')
    changed = copy.deepcopy(record)
    changed['feature_collection']['features'][0]['properties']['UTCTime']='19:45:00'
    reject(changed,utc,'time_mismatch')
    for kind in ['Point','MultiPolygon']:
        changed = copy.deepcopy(record)
        changed['feature_collection']['features'][0]['geometry']['type']=kind
        reject(changed,utc,'unsupported_geometry')
    changed = copy.deepcopy(record)
    changed['feature_collection']['features'][0]['geometry']['coordinates'][0].pop()
    reject(changed,utc,'unclosed_ring')
    changed = copy.deepcopy(record)
    changed['feature_collection']['features'][0]['geometry']['coordinates'][0][1]=[float('nan'),48]
    reject(changed,utc,'invalid_coordinate')
    for vertices in [
        [[0,0],[1,1],[2,2],[0,0]],
        [[0,0],[0,0],[0,0],[0,0]],
    ]:
        changed = copy.deepcopy(record)
        changed['feature_collection']['features'][0]['geometry']['coordinates']=[vertices]
        reject(changed,utc,'degenerate_ring')
    reversed_ring = copy.deepcopy(record)
    reversed_ring['feature_collection']['features'][0]['geometry']['coordinates'][0].reverse()
    assert inside((-55.065,48.4183333333),ring_at(reversed_ring,utc))
    print('PASS: zero-area rejection, either winding, duplicate vertices, unavailable time, mismatched time, wrong geometry, unclosed ring, invalid coordinate')

if __name__ == '__main__':
    main()
