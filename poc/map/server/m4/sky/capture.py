"""Fixed operator-only Horizons acquisition. Import performs no I/O."""
import http.client
import uuid
from dataclasses import replace
from urllib.parse import urlencode
from m4.cache import deadline, permission
import json
import csv
import io
import math
import re

PRODUCT = 'jpl-sun-moon-469'
LIMIT = 65536
HOST = 'ssd.jpl.nasa.gov'
SITES = {'st-johns': '-52.71,47.56,0.050', 'whitbourne': '-53.55,47.42,0.050'}


def plan():
    common = dict(CENTER='coord@399', COORD_TYPE='GEODETIC', START_TIME='2026-12-23 00:00',
                  STOP_TIME='2026-12-23 03:00', STEP_SIZE='1 h', QUANTITIES='4', APPARENT='AIRLESS',
                  CSV_FORMAT='YES', EXTRA_PREC='YES', TIME_TYPE='UT', ANG_FORMAT='DEG',
                  OBJ_DATA='NO', MAKE_EPHEM='YES', EPHEM_TYPE='OBSERVER')
    return [dict(target=target, site=site, path='/api/horizons.api?'+urlencode(
        {'format':'json', **{k:"'"+v+"'" for k,v in dict(common, COMMAND=command, SITE_COORD=coords).items()}}))
        for target,command in [('sun','10'),('moon','301')] for site,coords in SITES.items()]


def validate(payload, item):
    document=json.loads(payload)
    if document.get('error') or document.get('signature',{}).get('source') != 'NASA/JPL Horizons API' or not document.get('signature',{}).get('version'):
        raise ValueError('invalid Horizons envelope')
    text=document.get('result','')
    name,number=('Sun','10') if item['target']=='sun' else ('Moon','301')
    if not re.search(r'Target body name:\s*'+name+r'\s*\('+number+r'\)',text):
        raise ValueError('wrong target')
    match=re.search(r'Center geodetic\s*:\s*([-+0-9.]+),\s*([-+0-9.]+),\s*([-+0-9.]+)',text)
    expected=list(map(float,SITES[item['site']].split(',')))
    if not match: raise ValueError('missing site')
    lon,lat,height=map(float,match.groups())
    if abs((lon-expected[0]+180)%360-180)>1e-6 or abs(lat-expected[1])>1e-6 or abs(height-expected[2])>1e-6:
        raise ValueError('wrong site')
    if not re.search(r'Atmos refraction:\s*NO\s*\(AIRLESS\)',text) or 'Date__(UT)__HR:MN' not in text or not re.search(r'(?:Azimuth|Azi)_\(a-app\)',text) or not re.search(r'(?:Elevation|Elev)_\(a-app\)',text):
        raise ValueError('wrong reference convention')
    if text.count('$$SOE')!=1 or text.count('$$EOE')!=1: raise ValueError('missing ephemerides')
    rows=[r for r in csv.reader(io.StringIO(text.split('$$SOE')[1].split('$$EOE')[0])) if r]
    if len(rows)!=4: raise ValueError('wrong sample count')
    for hour,row in enumerate(rows):
        if len(row)<5 or row[0].strip()!=f'2026-Dec-23 {hour:02}:00': raise ValueError('wrong valid time')
        az,alt=map(float,row[3:5])
        if not all(map(math.isfinite,(az,alt))) or not 0<=az<360 or not -90<=alt<=90: raise ValueError('invalid angle')
    return document


def capture(cache, key, ledger, rights, expires, *, preflight_confirmed=False, connection_factory=None):
    if preflight_confirmed is not True:
        raise ValueError('operator preflight required')
    permission(rights)
    ledger.open_product(PRODUCT, attempts=4, bytes_limit=4*LIMIT, seconds=60)
    results=[]
    for item in plan():
        def fetch():
            token=str(uuid.uuid4())
            if not ledger.reserve(PRODUCT, token, LIMIT, price_verified=True, permission_verified=True,
                                  taxes_verified=True, conversion_verified=True):
                raise ValueError('reservation denied')
            conn=None
            try:
                remaining=ledger.remaining_seconds(PRODUCT)
                if remaining <= 0: raise ValueError('expired session')
                with deadline(min(60,remaining)):
                    conn=(connection_factory or http.client.HTTPSConnection)(HOST,timeout=remaining)
                    conn.request('GET',item['path'],headers={'Accept-Encoding':'identity',
                        'User-Agent':'AdvancedWeather-M4/1.0 (manual research acquisition)'})
                    response=conn.getresponse()
                    headers=response.getheaders()
                    values={}
                    for k,v in headers:
                        k=k.lower()
                        if k in ('content-length','transfer-encoding','content-encoding','content-range'):
                            if k in values: raise ValueError('duplicate framing header')
                            values[k]=v
                    if response.status!=200 or 'content-encoding' in values or 'content-range' in values:
                        raise ValueError('unsupported response')
                    chunked=values.get('transfer-encoding','').lower()=='chunked'
                    if 'transfer-encoding' in values and (not chunked or 'content-length' in values):
                        raise ValueError('conflicting transfer framing')
                    if chunked:
                        ledger.guard_response(token,status=200,content_length=LIMIT)
                        body=response.read(LIMIT)
                        if not 0 < len(body) < LIMIT: raise ValueError('decoded response exceeds cap')
                        size=len(body)
                    else:
                        length=values.get('content-length','')
                        if not length.isascii() or not length.isdigit(): raise ValueError('missing response length')
                        size=int(length)
                        if not 0 < size <= LIMIT: raise ValueError('invalid response size')
                        ledger.guard_response(token,status=200,content_length=size)
                        body=response.read(size)
                        if len(body)!=size: raise ValueError('incomplete response')
                    ledger.reconcile(token,size,0)
                    return body
            except BaseException:
                ledger.reject_response(token)
                raise
            finally:
                if conn: conn.close()
        record=cache.acquire(replace(key,field=item['target']+'-'+item['site']),rights=rights,
                             expires=expires,fetch=fetch)
        validate(record['payload'],item)
        results.append(dict(target=item['target'],site=item['site'],record=record))
    return results
