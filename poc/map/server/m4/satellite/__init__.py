"""Read retained native GOES products through the verified offline decoder."""
import importlib.util
import sys
import math
from pathlib import Path
ROOT = Path(__file__).resolve().parents[5]
REPORT = ROOT/'docs/experiments/24-native-scenes'

def evidence():
    # The existing decoder checks rights, expiry, metadata and payload digests.
    # Its native library is optional. Absence produces unavailable through the API.
    if str(REPORT) not in sys.path:
        sys.path.insert(0, str(REPORT))
    spec = importlib.util.spec_from_file_location('satellite_native_decoder', REPORT/'decode.py')
    decoder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(decoder)
    from m4.cache import CAMPAIGN_CACHE
    objects = [decoder.sample(*record) for record in decoder.records(CAMPAIGN_CACHE)]
    if len(objects) != 9:
        raise ValueError('Incomplete retained scenes')
    from comparison import build
    comparisons = build(objects)
    for obj in objects:
        m=obj['projection']
        a,b=m['semi_major_axis'],m['semi_minor_axis']
        for cell in sum(obj['grid_5x5'],[]):
            if cell['lat_lon'] is None:
                cell['corners']=None
                continue
            lat,lon=map(math.radians,(cell['lat_lon'][0],cell['lat_lon'][1]-m['longitude_of_projection_origin']))
            n=a/math.sqrt(1-(1-b*b/a/a)*math.sin(lat)**2)
            x0,y0,z=n*math.cos(lat)*math.cos(lon),n*math.cos(lat)*math.sin(lon),n*b*b/a/a*math.sin(lat)
            dx=a+m['perspective_point_height']-x0
            x,y=math.asin(y0/math.sqrt(dx*dx+y0*y0+z*z)),math.atan2(z,dx)
            sx,sy=obj['spacing_radians']
            corners=[decoder.navigate(x+u*sx,y+v*sy,m) for u,v in [(-.5,-.5),(.5,-.5),(.5,.5),(-.5,.5),(-.5,-.5)]]
            cell['corners']=[list(reversed(c)) for c in corners] if all(corners) else None
    return dict(comparisons=comparisons, objects=objects, sourceRequests=0, mode='Historical retained scans',
                limitation='Small native samples near St. John’s. Hidden lower layers and motion across scan gaps are unknown.')
