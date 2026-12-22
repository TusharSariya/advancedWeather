"""In-process compatibility adapters for retained source records."""
import argparse
import hashlib
import math
import time
import datetime
import json
import re
import threading
import urllib.parse as url
import urllib.request

from pathlib import Path


GRID_LOCK = threading.Lock()
ROOT = Path(__file__).resolve().parent
def fetch(endpoint, **query):
    from importlib import import_module
    from starlette.requests import Request
    from fastapi.responses import Response
    prefix = __package__.rsplit('.', 1)[0] + '.extensions.'
    name, tail = endpoint.split('/', 1)
    module = import_module(prefix + name)
    request = Request({'type':'http','method':'GET','path':'/api/extensions/v1/'+endpoint,
                       'headers':[], 'client':('127.0.0.1',0), 'server':('127.0.0.1',8000), 'scheme':'http','query_string':b''})
    if name=='m3_packages':
        if tail=='catalogue': result=module.catalogue(request)
        else: result=module.area(request, package_id=tail.split('/')[0], **query)
    elif name=='m4_api': result=module.cache_area(request, **query)
    else: result=getattr(module, {'m4_wn3':'summary','m4_wn3-display':'members','m4_hrdps':'read'}[name])(**query)
    return json.loads(result.body) if isinstance(result,Response) else result

def legacy_grid(model,f,h):
    valid=f'2026-12-23T0{h}:00:00Z'
    utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
    if model=='wn':
        field=dict(cloud='total_cloud_cover',low='low_cloud_cover',mid='medium_cloud_cover',high='high_cloud_cover',wind='u_component_of_wind_10m',temperature='temperature_2m')[f]
        d=fetch('m4_wn3-display/members' if f=='wind' else 'm4_wn3/summary',valid=valid,field=field,statistic='mean')
        if not (d['status']=='available' and d['valid'].replace('+00:00','Z')==valid and d['field']==field and d['statistic']=='mean'):
            raise ValueError("Incompatible local record")
        receipt=d['receipt']
    elif f=='cloud':
        packages=fetch('m3_packages/catalogue')['packages']
        package=next(p for p in packages if p['provenance']['source']=='HRDPS' and not p['provenance']['synthetic'] and p['provenance']['run']=='2026-12-22T00:00:00Z' and valid in p['coverage']['nativeTimes'])
        metadata=package['provenance']
        identifier=metadata['packageId']
        if not (re.fullmatch('[a-zA-Z0-9_-]+',identifier)):
            raise ValueError("Incompatible local record")
        d=fetch('m3_packages/'+identifier+'/area',run=metadata['run'],validUtc=valid,cutoffUtc=metadata['fullReceiptUtc'],generation=int(h)+2,west=-54.5,east=-52,south=46.5,north=48.5)
        p=d['provenance']
        if not (p['validUtc']==valid and not p['synthetic'] and p['source']=='HRDPS'):
            raise ValueError("Incompatible local record")
        receipt=p['fullReceiptUtc']
        d['units']=p['units']
    else:
        field=dict(humidity='RH',wind='WIND',temperature='TMP')[f]
        d=fetch('m4_api/cache/area',source='hrdps',initialization='2026-12-22T00:00:00+00:00',valid=valid,revision='m4-weather-v1',member='deterministic',field=field,level='AGL-10m' if field=='WIND' else 'AGL-2m',geometry='hrdps-continental',region='public-town-cells',cutoffUtc=utc)
        if not (d['key']['field']==field and datetime.datetime.fromisoformat(d['key']['valid'])==datetime.datetime.fromisoformat(valid)):
            raise ValueError("Incompatible local record")
        receipt=d['fullReceiptUtc']
        try:
            a=fetch('m4_hrdps/region',field=field,valid=valid,cutoff=utc)
            if not (a['field']==field and a['units']==d['units'] and a['valid'].replace('+00:00','Z')==valid):
                raise ValueError("Incompatible local record")
            d['cells']+=a['cells']
        except Exception:pass
    if not (d['units']==('K' if f=='temperature' else 'm/s' if f=='wind' else '%')):
        raise ValueError("Incompatible local record")
    result=dict(cells=d['cells'],sites=d['sites'],receipt=receipt,valid=valid,initialization=d.get('initialization','2026-12-22T00:00:00Z'),source='WeatherNext 3' if model=='wn' else 'HRDPS',units=d['units'],statistic='mean' if model=='wn' else 'deterministic')
    result.update({k:d[k] for k in ('expires','release','digest','metadataDigest','revision','parentReceipts') if k in d})
    if model=='hr' and f=='cloud':
        result.update(release=metadata.get('releaseUtc'),published=metadata.get('issueUtc'),revision=metadata['revision'])
    return result

def grid_at(model, field, valid):
    from datetime import datetime, timezone
    instant = datetime.fromisoformat(valid.replace('Z', '+00:00'))
    if instant.tzinfo is None:
        return dict(why='Timezone required')
    if model == 'hr' and field in ('wind', 'humidity', 'temperature'):
        from .hr_surface import grid_at as native
        return native(field, valid)
    if model == 'hr' and field == 'precipitation':
        from .hr_precip import grid_at as native
        return native(field, valid)
    if model == 'wn' and field in ('humidity', 'temperature'):
        from .wn_humidity import grid_at as native
        return native(field, valid)
    if field == 'precipitation':
        try:
            from .wn_precip import grid_at as native
        except ImportError:
            return dict(why='WN3 precipitation capture unavailable')
        return native(field, valid)
    hour = (instant.astimezone(timezone.utc)-datetime(2026,12,23,tzinfo=timezone.utc)).total_seconds()/3600
    if hour not in range(4):
        return dict(why='Forecast hour unavailable')
    return legacy_grid(model, field, str(int(hour)))

def grid(model, field, hour):
    return grid_at(model, field, f'2026-12-23T0{hour}:00:00Z')


def legacy_catalogue():
    # Local-only adapters qualify short baseline coverage. No transport to providers.
    records=[]
    for model, fields in [('wn', ('low','mid','high','wind','humidity','temperature')), ('hr', ('cloud',))]:
        for field in fields:
            for hour in range(4):
                valid=f'2026-12-23T0{hour}:00:00Z'
                try:
                    d=grid_at(model,field,valid)
                    if not d.get('cells'):continue
                    record={k:d[k] for k in ('source','initialization','receipt','expires','release','published','parentReceipts') if k in d}
                    if isinstance(record.get('expires'),(float,int)):
                        record['expires']=datetime.datetime.fromtimestamp(record['expires'],datetime.timezone.utc).isoformat()
                    record.update(model=model,field=field,statistic='mean' if model=='wn' else 'deterministic',grid='avalon',revision=d.get('revision',d.get('digest','retained-baseline')),ready=True,validTimes=[valid],cachedTimes=[valid],kind='forecast')
                    records.append(record)
                except Exception:continue
    return records

