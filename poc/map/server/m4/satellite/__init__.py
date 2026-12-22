"""Read retained native GOES products through the verified offline decoder."""
import ast
import types
import threading
import math
from pathlib import Path
ROOT = Path(__file__).resolve().parents[5]
REPORT = ROOT/'docs/experiments/24-native-scenes'

_NATIVE_LOCK = threading.Lock()


def _load_helper(name, navigation=None):
    """Load the pinned repository helper without global import or path changes."""
    path = REPORT / (name + '.py')
    tree = ast.parse(path.read_text(), filename=str(path))
    module = types.ModuleType('m4.satellite._' + name)
    module.__file__ = str(path)
    if navigation is not None:
        imports = [node for node in tree.body
                   if isinstance(node, ast.ImportFrom) and node.module == 'navigation']
        if len(imports) != 1 or [(x.name, x.asname) for x in imports[0].names] != [('navigate', None)]:
            raise ValueError('Unexpected native navigation import')
        tree.body.remove(imports[0])
        module.navigate = navigation.navigate
    exec(compile(tree, str(path), 'exec'), module.__dict__)
    return module


def evidence():
    # netCDF's process-wide state is serialized across all endpoint requests.
    with _NATIVE_LOCK:
        return _evidence()


def _evidence():
    navigation = _load_helper('navigation')
    decoder = _load_helper('decode', navigation)
    from m4.cache import CAMPAIGN_CACHE
    objects = [decoder.sample(*record) for record in decoder.records(CAMPAIGN_CACHE)]
    if len(objects) != 9:
        raise ValueError('Incomplete retained scenes')
    comparisons = _load_helper('comparison').build(objects)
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
