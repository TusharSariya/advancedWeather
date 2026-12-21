"""Native-reader recipes; no remote I/O by default or at import."""
import json
from pathlib import Path

def read_sidecar(path):
    r = json.loads(Path(path).read_text())
    if r.get('synthetic') is not True or r.get('crs') != 'EPSG:3979':
        raise ValueError('Missing synthetic marker or CRS')
    for name in ('values', 'source'):
        if len(r[name]) != r['height'] or any(len(row) != r['width'] for row in r[name]):
            raise ValueError('Invalid raster dimensions')
    if len(r['transform']) != 6 or r['units'] != 'm':
        raise ValueError('Invalid transform or units')
    return r

def read_window(href, bounds, *, allow_network=False):
    if not allow_network:
        raise PermissionError('Explicit network authorization required')
    import rasterio
    with rasterio.open(href) as src:
        window = src.window(*bounds)  # bounds already in the raster CRS
        return {'pixels':src.read(1, window=window, masked=True),
                'profile':src.profile, 'tags':src.tags(),
                'transform':src.window_transform(window)}
