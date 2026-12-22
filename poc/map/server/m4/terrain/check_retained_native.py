"""Real retained-source fidelity checks; refuses absent records, never fetches."""
import json
from unittest.mock import patch
from m4.terrain.retained import read
from m4.terrain.mrdem import view as relief
from m4.terrain.buildings import view as buildings

with patch('socket.create_connection',side_effect=AssertionError('network forbidden')):
    for site in ('st-johns','whitbourne'):
        terrain_record=read('mrdem-470',site);terrain=json.loads(terrain_record['payload'])
        building_record=read('overture-470',site);source_buildings=json.loads(building_record['payload'])
        for bearing in (0,73,90,180,270,360):
            result=relief(site,bearing)
            assert result['digest']==terrain_record['digest'] and result['receipt']==terrain_record['receipt']
            for cell in [result['center'],*result['ray']]:
                if cell['mask']=='outside':assert cell['elevationM'] is None;continue
                row,col=cell['row'],cell['col'];value=terrain['values'][row][col]
                valid=value is not None and value!=terrain['nodata'] and (terrain['mask'] is None or terrain['mask'][row][col]==1)
                assert cell['elevationM']==(value if valid else None)
                assert cell['mask']==('valid' if valid else 'void')
                assert cell['geometry']['coordinates'][0][0]==terrain['wgs84Vertices'][row][col]
            structures=buildings(site,bearing)
            assert structures['digest']==building_record['digest']
            assert len(structures['buildings']['features'])==len(source_buildings['buildings']['features'])
            for actual,original in zip(structures['buildings']['features'],source_buildings['buildings']['features']):
                assert actual['geometry']==original['geometry']
                if actual['properties']['heightStatus']=='known':assert actual['properties']['heightM']==original['properties']['height']
                else:assert actual['properties']['heightM'] is None
                distance=actual['properties']['intersectionDistanceM']
                assert (distance is not None)==actual['properties']['intersectsRay']
                assert distance is None or 0<=distance<=1000
        assert relief(site,0)['ray']==relief(site,360)['ray']
        assert buildings(site,0)['buildings']==buildings(site,360)['buildings']
        assert read('mrdem-470',site)['digest']==terrain_record['digest']
        assert read('overture-470',site)['digest']==building_record['digest']
        print(site,'elevation',relief(site)['center']['elevationM'],'buildings',len(buildings(site)['buildings']['features']),'heights',sum(f['properties']['heightM'] is not None for f in buildings(site)['buildings']['features']))
print('PASS retained native value/mask/position fidelity, six bearings, footprint/height identity, cache reuse, zero network')
