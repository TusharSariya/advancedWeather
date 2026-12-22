"""Local, scan-order geographic crop. Footprints interpolate decoded centres."""
import hashlib
import json
import math
import numpy as np

BOUNDS = (47.22, 47.76, -53.85, -52.41)  # south, north, west, east
IDENTITY = dict(Ni=2540, Nj=1290, gridType='rotated_ll',
                latitudeOfSouthernPoleInDegrees=-36.08852,
                longitudeOfSouthernPoleInDegrees=245.305142,
                angleOfRotationInDegrees=0, iScansNegatively=0,
                jScansPositively=1, jPointsAreConsecutive=0,
                alternativeRowScanning=0)

def distance_km(lat, lon, lats, lons):
    a, b = np.radians(lat), np.radians(lats)
    h = np.sin((b-a)/2)**2 + np.cos(a)*np.cos(b)*np.sin(np.radians(lons-lon)/2)**2
    return 6371.229 * 2 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))

class Grid:
    def __init__(self, decoded, *, expected=IDENTITY, expected_fingerprint=None):
        meta = decoded['metadata']
        if any(meta.get(k) != v for k, v in expected.items()):
            raise ValueError('changed grid identity or scan')
        self.ni, self.nj = meta['Ni'], meta['Nj']
        self.lat = np.asarray(decoded['latitudes'], dtype=float)
        rawlon = np.asarray(decoded['longitudes'], dtype=float)
        self.lon = (rawlon + 180) % 360 - 180
        self.values = decoded['values']
        n = self.ni*self.nj
        if self.lat.shape != (n,) or rawlon.shape != (n,) or len(self.values) != n:
            raise ValueError('grid shape mismatch')
        if not np.isfinite(self.lat).all() or not np.isfinite(rawlon).all() or (abs(self.lat)>90).any():
            raise ValueError('invalid geographic coordinates')
        # Bind both ordered coordinate arrays: axis swaps and array reversals change identity.
        digest = hashlib.sha256(json.dumps(expected, sort_keys=True).encode())
        digest.update(self.lat.astype('<f8').tobytes())
        digest.update(self.lon.astype('<f8').tobytes())
        self.fingerprint = digest.hexdigest()
        if expected_fingerprint is not None and self.fingerprint != expected_fingerprint:
            raise ValueError('changed ordered coordinates')

    def inverse(self, index):
        if not 0 <= index < len(self.lat):
            raise IndexError(index)
        return dict(index=index, row=index//self.ni, column=index%self.ni,
                    lat=float(self.lat[index]), lon=float(self.lon[index]))

    def corners(self, index):
        row, col = divmod(index, self.ni)
        if not (0 < row < self.nj-1 and 0 < col < self.ni-1):
            return None  # No extrapolation beyond the outermost centres.
        result = []
        for dr, dc in [(-1,-1),(-1,0),(0,0),(0,-1)]:
            ids = [(row+dr+r)*self.ni+col+dc+c for r in (0,1) for c in (0,1)]
            result.append([float(np.mean(self.lon[ids])), float(np.mean(self.lat[ids]))])
        return result

    def crop(self, bounds=BOUNDS):
        south, north, west, east = bounds
        if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
            raise ValueError('invalid crop bounds')
        indices = np.flatnonzero((self.lat>=south)&(self.lat<=north)&(self.lon>=west)&(self.lon<=east))
        cells = []
        for i in indices.tolist():
            corners = self.corners(i)
            if corners is not None:
                value = self.values[i]
                cells.append(dict(index=i, lat=float(self.lat[i]), lon=float(self.lon[i]),
                                  corners=corners, value=None if value is None else float(value)))
        return cells

    def lookup(self, lat, lon, bounds=BOUNDS):
        """Nearest centre within crop, only if query lies inside its footprint."""
        if not math.isfinite(lat) or not math.isfinite(lon):
            raise ValueError('nonfinite query')
        south, north, west, east = bounds
        if not (south<=lat<=north and west<=lon<=east):
            return None
        cells = self.crop(bounds)
        if not cells:
            return None
        distances = distance_km(lat, lon, np.array([c['lat'] for c in cells]), np.array([c['lon'] for c in cells]))
        k = int(np.argmin(distances))
        cell = cells[k]
        p = cell['corners']
        crosses = [(p[(j+1)%4][0]-p[j][0])*(lat-p[j][1])-(p[(j+1)%4][1]-p[j][1])*(lon-p[j][0]) for j in range(4)]
        if not (min(crosses)>=-1e-12 or max(crosses)<=1e-12):
            return None
        return dict(**self.inverse(cell['index']), distance_km=float(distances[k]), value=cell['value'])
