"""Opt-in small public windows; run with temporary rasterio environment."""
import json, urllib.request, pathlib, datetime
import rasterio
from rasterio.warp import transform
from rasterio.windows import Window
ROOT=pathlib.Path(__file__).parent
BASE='https://datacube.services.geo.ca/stac/api/'
def get(path):
    with urllib.request.urlopen(BASE+path,timeout=30) as r:
        return json.load(r)
def main():
    out={'checked_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'collection':get('collections/hrdem-lidar'),'queries':{},'samples':[]}
    points={'east':[('centre',-52.71,47.56),('alternative',-52.73,47.57),('coastal',-52.62,47.57)],'west':[('centre',-53.95,47.5),('alternative',-53.9,47.45),('coastal',-54.1,47.5)]}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_TIMEOUT='30',GDAL_HTTP_MAX_RETRY='0'):
        for region,box in [('east','-52.8,47.4,-52.6,47.7'),('west','-54.2,47.3,-53.7,47.7')]:
            query='search?collections=hrdem-lidar&bbox='+box+'&limit=10'
            data=get(query); out['queries'][region]={'url':BASE+query,'response':data}
            for item in data['features']:
                for role in ['dtm','dsm']:
                    try:
                        with rasterio.open(item['assets'][role]['href']) as src:
                            for name,lon,lat in points[region]:
                                x,y=transform('EPSG:4326',src.crs,[lon],[lat]); row,col=src.index(x[0],y[0])
                                w=Window(col-5,row-5,11,11)
                                a=src.read(1,window=w,masked=True,boundless=True)
                                valid=~a.mask
                                out['samples'].append({'region':region,'point':name,'lon':lon,'lat':lat,'item':item['id'],'role':role,'crs':str(src.crs),'transform':list(src.transform),'window_transform':list(src.window_transform(w)),'resolution':list(src.res),'units':src.units,'nodata':src.nodata,'tags':src.tags(),'values':a.filled(float('nan')).tolist(),'valid':valid.tolist()})
                                print(region,item['id'],role,name,a[5,5],flush=True)
                    except Exception as e:
                        out['samples'].append({'region':region,'item':item['id'],'role':role,'error':str(e)})
        out['fallback']=get('search?collections=mrdem-30&bbox=-54.2,47.3,-52.6,47.7&limit=10')
    # JSON null preserves missing values, never a zero-height substitute.
    def clean(v):
        if isinstance(v,float) and v!=v: return None
        if isinstance(v,list): return [clean(x) for x in v]
        if isinstance(v,dict): return {k:clean(x) for k,x in v.items()}
        return v
    (ROOT/'observed.json').write_text(json.dumps(clean(out),indent=2)+'\n')
if __name__=='__main__': main()
