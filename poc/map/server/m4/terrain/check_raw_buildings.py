"""Reproduce retained building footprints from cached PMTiles ranges offline.

Optional existing PMTiles, mapbox-vector-tile and Shapely environment only.
"""
import gzip
import json
import math
from collections import defaultdict
from unittest.mock import patch
import mapbox_vector_tile
from pmtiles.reader import Reader as PMTiles
import shapely.geometry as sg
import shapely.ops as so
import shapely.affinity as sa
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE,Key
from m4.terrain.retained import read

cache=Reader(CAMPAIGN_CACHE)
with patch('socket.create_connection',side_effect=AssertionError('Network forbidden')):
    for site in ('st-johns','whitbourne'):
        data=json.loads(read('overture-470',site)['payload'])
        ranges=[cache.get(Key(**p['key'])) for p in data['parents']]
        def access(offset,length):
            matches=[r for r in ranges if 'span' in r['rights'] and r['rights']['span'][0]<=offset and r['rights']['span'][1]>=offset+length-1]
            if not matches:raise ValueError('Requested PMTiles bytes absent from retained parents')
            r=min(matches,key=lambda r:len(r['payload']));start=offset-r['rights']['span'][0]
            return r['payload'][start:start+length]
        tiles=PMTiles(access);assert tiles.header()['max_zoom']==14
        def xy(lon,lat):return int((lon+180)/360*2**14),int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*2**14)
        w,s,e,n=data['coverage'];x0,y0=xy(w,n);x1,y1=xy(e,s)
        zone=sg.box(w,s,e,n);groups=defaultdict(list);properties={};bad=0
        for x in range(x0,x1+1):
            for y in range(y0,y1+1):
                blob=tiles.get(14,x,y)
                if not blob:continue
                if blob[:2]==b'\x1f\x8b':blob=gzip.decompress(blob)
                layer=mapbox_vector_tile.decode(blob,default_options={'y_coord_down':True})['building']
                extent=layer['extent'];assert extent==4096
                scale=2**14*extent
                def lonlat(xx,yy):return 360*xx/scale-180,math.degrees(math.atan(math.sinh(math.pi*(1-2*yy/scale))))
                for feature in layer['features']:
                    props=feature['properties'];identifier=props['id']
                    native=sa.translate(sg.shape(feature['geometry']),xoff=x*extent,yoff=y*extent)
                    if native.is_empty or not native.is_valid:bad+=1;continue
                    if not so.transform(lonlat,native).intersects(zone):continue
                    groups[identifier].append(native);properties[identifier]=props
        expected={}
        for identifier,pieces in groups.items():
            geometry=so.transform(lonlat,so.unary_union(pieces))
            if geometry.is_valid and geometry.intersects(zone):expected[identifier]=geometry
        actual={f['properties']['id']:f for f in data['buildings']['features']}
        assert actual.keys()==expected.keys() and bad==0
        for identifier,feature in actual.items():
            assert sg.shape(feature['geometry']).equals_exact(expected[identifier],1e-10)
            original=properties[identifier];props=feature['properties']
            assert props['height']==original.get('height')
            assert props['heightSource']==original.get('@height_source')
            assert props['geometrySource']==original.get('@geometry_source')
            assert props['hasParts']==original.get('has_parts')
            assert props['isUnderground']==original.get('is_underground')
        print(site,len(actual),'raw PMTiles IDs, unioned footprints, native heights and provenance match')
print('PASS retained PMTiles-to-GeoJSON reproduction; zero provider requests')
