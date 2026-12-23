"""Prepare a disposable loopback replay pack from the permitted campaign cache."""
import argparse
import hashlib
import json
import math
import sqlite3
import sys
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key
from m4.lighting import SITES, sector
from m4.lighting.snow import view as snow_view
from m4.terrain.retained import read as terrain_read

REPORT = Path(__file__).resolve().parent
NATIVE = REPORT.parents[1] / '24-native-scenes'
sys.path.insert(0, str(NATIVE))
from navigation import navigate


@contextmanager
def immutable(self):
    with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        yield db


def timestamp(value, *, ceil=False):
    date = datetime.fromisoformat(value) if isinstance(value, str) else datetime.fromtimestamp(value, timezone.utc)
    if ceil and date.microsecond % 1000:
        date += timedelta(microseconds=1000 - date.microsecond % 1000)
    return date.isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def encode(value):
    return json.dumps(value, separators=(',', ':'), allow_nan=False).encode()


def rectangle(west, south, east, north):
    return [[west, south], [east, south], [east, north], [west, north]]


def tile(kind, name, footprint, corners, resolution, crs, units, source, asset, license,
         receipt, expiry, payload):
    identity = dict(id=name, product=kind, edition='retained', snapshot='avalon-point-replay')
    timing = dict(staticContext=True, releaseUtc=None, acquisitionUtc=None, validUtc=None,
                  receiptUtc=timestamp(receipt, ceil=True), expiryUtc=timestamp(expiry))
    body = encode(dict(version=1, **identity, nativeGeometry=dict(crs=crs, corners=corners),
                       resolution=dict(x=resolution[0], y=resolution[1], units=resolution[2]),
                       value='native tile', units=units, rawFlags={}, mask=dict(usable=True, reason=None),
                       uncertainty=None, gaps=[], provenance=dict(source=source, assetId=asset),
                       rights=dict(localReplay=True, license=license, attribution=source), timing=timing,
                       payload=payload))
    if len(body) > 1024 * 1024:
        raise ValueError(f'Tile exceeds bounded byte size: {name}')
    return dict(**identity, footprint=footprint, sha256=hashlib.sha256(body).hexdigest(), expires=math.floor(expiry)), body


def terrain_tiles():
    bands = ('values', 'surfaceValues', 'mask', 'surfaceMask', 'sourceCodes')
    for site in SITES:
        for kind in ('hrdem', 'mrdem'):
            native = terrain_read(kind + '-470', site)
            data = json.loads(native['payload'])
            vertices = data.pop('wgs84Vertices')
            width, height = data['width'], data['height']
            dx = data['resolutionMetres']
            transform = data['transform']
            for row in range(0, height, 128):
                for col in range(0, width, 128):
                    bottom, right = min(row + 128, height), min(col + 128, width)
                    footprint = [vertices[bottom][col], vertices[bottom][right],
                                 vertices[row][right], vertices[row][col]]
                    x, y = transform['x0'] + col * dx, transform['y0'] - row * dx
                    raster = {key: data[key] for key in ('schemaVersion', 'source', 'edition', 'crs',
                              'datum', 'units', 'resolutionMetres', 'nodata', 'surfaceNodata', 'surfaceDatum') if key in data}
                    raster.update(width=right-col, height=bottom-row, transform={**transform, 'x0': x, 'y0': y})
                    raster.update({band: [line[col:right] for line in data[band][row:bottom]]
                                   for band in bands if data.get(band) is not None})
                    name = f'{kind}-{site}-{row}-{col}'
                    yield tile(kind, name, footprint, rectangle(x, y-(bottom-row)*dx, x+(right-col)*dx, y),
                               (dx, dx, 'm'), data['crs'], data['units'], data['attribution'],
                               f"{data['source']} · {data['edition']} · {native['digest'][:12]}",
                               'Open Government Licence – Canada', native['receipt'], native['expires'],
                               dict(raster=raster, rowOffset=row, colOffset=col))


def satellite_tiles(reader):
    native = json.loads((NATIVE / 'native-evidence.json').read_text())['objects'][:3]
    meta = json.loads((REPORT / 'satellite/retained-metadata.json').read_text())
    rows = {row['digest']: row for row in reader.catalogue(source='goes19-native-403')}
    for kind, scene in zip(('c13', 'acm', 'ht'), native, strict=True):
        key = rows[scene['sha256']]['key']
        qualified = reader.get(Key(**key))
        if qualified['receipt'] != scene['receipt'] or qualified['digest'] != scene['sha256']:
            raise ValueError('GOES sample provenance mismatch')
        sidecar = meta[scene['sha256']]
        expiry = qualified['expires']
        if timestamp(expiry) != timestamp(sidecar['expiryUtc']):
            raise ValueError('GOES expiry mismatch')
        dx, dy = scene['spacing_radians']
        x0, y0 = sidecar['axisOriginRadians']
        indices = [cell for line in scene['grid_5x5'] for cell in line]
        xs = [x0 + cell['col'] * dx for cell in indices]
        ys = [y0 + cell['row'] * dy for cell in indices]
        corners = rectangle(min(xs)-abs(dx)/2, min(ys)-abs(dy)/2, max(xs)+abs(dx)/2, max(ys)+abs(dy)/2)
        footprint = [navigate(x, y, scene['projection'])[::-1] for x, y in corners]
        # The cache lookup uses static transport timing here because creation
        # is known but first provider release is unknown. The GOES adapter
        # independently checks full-precision scan, receipt and expiry.
        yield tile(kind, kind + '-st-johns', footprint, corners, (abs(dx), abs(dy), 'rad'),
                   'GOES ABI fixed grid (sweep x)', scene['units'], 'NOAA GOES-R ABI',
                   f"{key['field'].split('?')[0].rsplit('/', 1)[-1]} · {sidecar['productVersion']}",
                   'NOAA public data', scene['receipt'], expiry, dict(scene=scene, sidecar=sidecar))


def lighting_metadata(reader, source, day, sample):
    [key] = [row['key'] for row in reader.catalogue(source=source)
             if row['key']['field'] == 'metadata' and row['key']['valid'][:10] == day]
    meta = reader.get(Key(**key))
    asset = json.loads(meta['payload'])['assets'][0]
    if asset['id'] != sample['source']:
        raise ValueError('Lighting asset mismatch')
    payload = dict(date=day, assetId=asset['id'], releaseUtc=key['release'], receiptUtc=sample['receipt'],
                   expiresUtc=datetime.fromtimestamp(sample['expires'], timezone.utc).isoformat())
    return asset['bands'][0]['grid']['affineTransform'], payload


def lighting_tiles(reader):
    site = 'whitbourne'
    lon, lat = SITES[site]
    for kind, day, edition in [('daily', '2026-01-01', '002'), ('monthly', '2026-04-01', 'VCMCFG'),
                               ('annual', '2024-01-01', 'V22')]:
        sample = sector(site, kind, day)
        affine, payload = lighting_metadata(reader, 'viirs-' + kind + '-404', day, sample)
        dx, dy = affine['scaleX'], affine['scaleY']
        grid_x, grid_y = affine['translateX'], affine['translateY']
        col, row = math.floor((lon-grid_x)/dx), math.floor((lat-grid_y)/dy)
        cells = []
        for cell in sample['cells']:
            r, c = cell['row'], cell['col']
            west, north = grid_x + (col+c-24)*dx, grid_y + (row+r-24)*dy
            east, south = west+dx, north+dy
            if abs((east+west)/2-cell['lon']) >= 1e-10 or abs((north+south)/2-cell['lat']) >= 1e-10:
                raise ValueError('Lighting native position mismatch')
            cells.append(dict(id=f'{r}/{c}', footprint=rectangle(west, south, east, north), radiance=cell['radiance'],
                              usable=cell['eligible'], reason=cell['reason'], retrievalAgeDays=cell['ageDays'],
                              gapFilledRadiance=cell['gapFilled'], quality=cell['quality'], cloudMask=cell['cloudMask'],
                              snowFlag=cell['snow'], coverage=cell['coverage']))
        points = [point for cell in cells for point in cell['footprint']]
        xs, ys = zip(*points)
        footprint = rectangle(min(xs), min(ys), max(xs), max(ys))
        payload.update(kind=kind, edition=edition, units=sample['units'], cells=cells)
        yield tile(kind, kind + '-' + site, footprint, footprint, (abs(dx), abs(dy), 'degree'),
                   'EPSG:4326', sample['units'], sample['attribution'], payload['assetId'],
                   'Provider terms, local replay only', sample['receipt'], sample['expires'], payload)

    day = '2026-03-16'
    sample = snow_view(site, day)
    affine, payload = lighting_metadata(reader, 'snow-471', day, sample)
    cells = [dict(id=f"{cell['row']}/{cell['col']}", footprint=cell['corners'][:-1],
                  ndsi=cell['ndsi'], quality=cell['quality'], flags=cell['flags'], classCode=cell['classCode'],
                  snow=cell['ndsi'] > 0 if cell['eligible'] else None) for cell in sample['cells']]
    points = [point for cell in cells for point in cell['footprint']]
    xs, ys = zip(*points)
    footprint = rectangle(min(xs), min(ys), max(xs), max(ys))
    dx, dy = affine['scaleX'], affine['scaleY']
    x0, y0 = affine['translateX'], affine['translateY']
    radius = 6371007.181
    x = math.floor((radius*math.radians(lon)*math.cos(math.radians(lat))-x0)/dx)-24
    y = math.floor((radius*math.radians(lat)-y0)/dy)-24
    west, north = x0+x*dx, y0+y*dy
    corners = rectangle(west, north+49*dy, west+49*dx, north)
    payload.update(edition='061', cells=cells)
    yield tile('snow', 'snow-' + site, footprint, corners, (abs(dx), abs(dy), 'm'),
               'SR-ORG:6974', 'NDSI index', sample['attribution'], payload['assetId'],
               'Provider terms, local replay only', sample['receipt'], sample['expires'], payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(mode=0o700)
    Reader.transaction = immutable
    reader = Reader(CAMPAIGN_CACHE)
    manifest = []
    for group in (terrain_tiles(), satellite_tiles(reader), lighting_tiles(reader)):
        for entry, body in group:
            (directory / (entry['id'] + '.json')).write_bytes(body)
            manifest.append(entry)
    (directory / 'manifest.json').write_bytes(encode(dict(version=1, tiles=manifest)))
    print(f'Packed {len(manifest)} bounded tiles from the read-only local cache.')


if __name__ == '__main__':
    main()
