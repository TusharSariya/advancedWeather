"""Optional offline GDAL comparison against retained COG ranges.

Requires an existing environment with rasterio, tifffile and NumPy. No downloads,
provider calls or production writes. Sparse tiles are rebuilt in a MemoryFile.
"""
import io
import json
import math
import struct
from unittest.mock import patch
import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.windows import Window
import tifffile
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key
from m4.terrain.retained import read

reader=Reader(CAMPAIGN_CACHE)
with patch('socket.create_connection',side_effect=AssertionError('Network forbidden')):
    for product in ('mrdem','hrdem'):
        for site in ('st-johns','whitbourne'):
            retained=read(product+'-470',site);data=json.loads(retained['payload'])
            parents=[reader.get(Key(**p['key'])) for p in data['parents']]
            features=[f for p in parents if p['key']['field']=='metadata' for f in json.loads(p['payload'])['features']]
            feature=next(f for f in features if f['id']==data['edition'].split(' · ')[0])
            for kind,field in [('dtm','values'),('dsm','surfaceValues')]+([('source','sourceCodes')] if product=='mrdem' else []):
                url=feature['assets'][kind]['href']
                ranges=[p for p in parents if p['rights'].get('url')==url and 'span' in p['rights']]
                header=next(p for p in ranges if p['rights']['span'][0]==0)
                original=header['payload'];rebuilt=bytearray(original)
                with tifffile.TiffFile(io.BytesIO(original)) as tif:
                    page=tif.pages[0];offsets=list(page.dataoffsets);lengths=list(page.databytecounts)
                    xt,yt,_=page.geotiff_tags['ModelTiepoint'][-3:]
                    resolution=data['resolutionMetres'];col=round((data['transform']['x0']-xt)/resolution);row=round((yt-data['transform']['y0'])/resolution)
                    across=math.ceil(page.shape[1]/page.tilewidth)
                    needed={r*across+c for r in range(row//page.tilelength,(row+data['height']-1)//page.tilelength+1) for c in range(col//page.tilewidth,(col+data['width']-1)//page.tilewidth+1)}
                    new_offsets=[0]*len(offsets);new_lengths=[0]*len(lengths)
                    for index in needed:
                        offset,length=offsets[index],lengths[index]
                        if not length:continue
                        match=next((p for p in ranges if p['rights']['span']==[offset,offset+length-1]),None)
                        if match is None:
                            assert offset+length<=len(original),'Missing retained tile range'
                            payload=original[offset:offset+length]
                        else:payload=match['payload']
                        assert len(payload)==length
                        new_offsets[index]=len(rebuilt);new_lengths[index]=length;rebuilt.extend(payload)
                    for tag_id,values in [(324,new_offsets),(325,new_lengths)]:
                        tag=page.tags[tag_id];code={4:'I',16:'Q'}[int(tag.dtype)]
                        encoded=struct.pack(tif.byteorder+str(len(values))+code,*values)
                        rebuilt[tag.valueoffset:tag.valueoffset+len(encoded)]=encoded
                with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',PROJ_NETWORK='OFF'):
                    with MemoryFile(bytes(rebuilt)) as memory:
                        with memory.open() as dataset:
                            assert dataset.crs.to_epsg()==3979
                            actual=dataset.read(1,window=Window(col,row,data['width'],data['height']))
                            assert actual.shape==(data['height'],data['width'])
                            assert np.array_equal(actual,np.asarray(data[field])),(product,site,kind,'raw value mismatch')
                            assert dataset.nodata==data['nodata'] or kind=='source'
                            observed=dataset.window_transform(Window(col,row,data['width'],data['height']))
                            expected=data['transform']
                            assert tuple(observed)[:6]==(expected['dx'],expected['rx'],expected['x0'],expected['ry'],expected['dy'],expected['y0'])
                print(product,site,kind,'all native values and affine match independent GDAL')
print('PASS independent retained COG-to-JSON decoding; zero provider calls')
