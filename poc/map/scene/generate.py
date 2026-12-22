"""Offline synthetic scene v1; standard library only."""
import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

SIZE = 256
SEED = 17
BOUNDS = [-60.5, 46.25, -52.0, 51.85]
START = datetime(2027, 1, 10, tzinfo=timezone.utc)
SCENE = 'newfoundland-evening-v1'


def merc(lat):
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def cell(lon, lat):
    w, s, e, n = BOUNDS
    if not (w <= lon < e and s < lat <= n):
        raise ValueError('outside bounds')
    return (math.floor((lon-w)/(e-w)*SIZE),
            math.floor((merc(n)-merc(lat))/(merc(n)-merc(s))*SIZE))


def coordinate(c, r):
    w, s, e, n = BOUNDS
    y = merc(n) - r / SIZE * (merc(n)-merc(s))
    return [w+c/SIZE*(e-w), math.degrees(2*math.atan(math.exp(y))-math.pi/2)]


def frame(i):
    cloud, fog = bytearray(SIZE*SIZE), bytearray(SIZE*SIZE)
    for r in range(SIZE):
        for c in range(SIZE):
            p = r*SIZE+c
            noise = ((c//5)*73 + (r//5)*151 + SEED*31) % 19 - 9
            curve = ((r-128)*(r-128))//180
            distance = abs(c - ((r//3 + curve + 6*i + SEED) % SIZE))
            cloud[p] = max(0, min(100, 100 - 3*distance + noise))
            fog[p] = int(((c-190-i)**2//3 + (r-160+2*i)**2) < 1700+noise*60)
    for c, r, a, b in [(0,0,100,1),(1,0,0,0),(2,0,255,0),
                        (3,0,0,255),(4,0,255,255)]:
        cloud[r*SIZE+c], fog[r*SIZE+c] = a,b
    if i == 6:
        for c,r,a,b in [(234,198,80,1),(209,204,20,0)]:
            cloud[r*SIZE+c], fog[r*SIZE+c] = a,b
    return bytes(cloud+fog)


def stamp(i):
    return (START+timedelta(minutes=15*i)).isoformat().replace('+00:00','Z')


def manifest():
    return dict(schema_version=1, scene_id=SCENE, scenario_id='coastal-band-01',
        origin='synthetic', seed=SEED, decision_utc=stamp(0), run_utc=None,
        release_utc=None, actual_receipt_utc=None, display_zone='America/St_Johns',
        grid=dict(crs='EPSG:3857', width=SIZE, height=SIZE, bounds=BOUNDS,
                  bounds_crs='EPSG:4326', order='row-major-northwest',
                  edges='include-west-north-exclude-east-south', world_wrap=False),
        channels=[dict(name='cloud',unit='percent',values=[0,100]),
                  dict(name='fog',unit='boolean',values=[0,1])],
        encoding='uint8-planar', sentinel=255,
        frames=[dict(index=i,valid_utc=stamp(i),byte_count=131072,
                     sha256=hashlib.sha256(frame(i)).hexdigest(),
                     url=f'/api/v1/scenes/{SCENE}/frames/{i}') for i in range(19)])


def validate(m, directory):
    expected = manifest()
    if json.dumps(m, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError('manifest differs from frozen v1 contract')
    for f in m['frames']:
        body = (Path(directory)/f"{f['index']}.bin").read_bytes()
        if len(body) != 131072:
            raise ValueError('wrong byte count')
        if any(x > 100 and x != 255 for x in body[:65536]):
            raise ValueError('invalid cloud value')
        if any(x not in (0,1,255) for x in body[65536:]):
            raise ValueError('invalid fog value')
        if hashlib.sha256(body).hexdigest() != f['sha256']:
            raise ValueError('body hash mismatch')


def generate(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for i in range(19):
        (directory/f'{i}.bin').write_bytes(frame(i))
    (directory/'manifest.json').write_text(json.dumps(manifest(),indent=2)+'\n')
    invalid = bytearray(frame(0)); invalid[65536] = 2
    (directory/'invalid-fog.bin').write_bytes(invalid)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    if not args.verify:
        generate(args.output)
    validate(json.loads((args.output/'manifest.json').read_text()),args.output)
    print('Verified 19 frames; 131072 bytes each; total 2490368 bytes')
