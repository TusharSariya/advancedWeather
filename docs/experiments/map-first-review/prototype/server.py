"""Throwaway, read-only loopback design server; no bundled forecast data."""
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

class PrototypeServer(ThreadingHTTPServer):
    request_queue_size = 32

GRID_LOCK = threading.Lock()
ROOT = Path(__file__).resolve().parent
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, destination):
        return None

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
def fetch(endpoint, **query):
    # Callers construct only fixed extension routes, never user-supplied URLs.
    target = f"http://127.0.0.1:{REPLAY_PORT}/api/extensions/v1/" + endpoint
    with OPENER.open(target + '?' + url.urlencode(query), timeout=5) as response:
        return json.load(response)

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
        from hr_surface import grid_at as native
        return native(field, valid)
    if model == 'hr' and field == 'precipitation':
        from hr_precip import grid_at as native
        return native(field, valid)
    if model == 'wn' and field in ('humidity', 'temperature'):
        from wn_humidity import grid_at as native
        return native(field, valid)
    if field == 'precipitation':
        try:
            from wn_precip import grid_at as native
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

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Do not log local data or request details.

    def do_GET(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}' or self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.send_error(403)
        path = url.urlsplit(self.path).path
        files = {'/': 'index.html', '/features': 'features.html', '/profile_ui.js':'profile_ui.js', '/profile_ui.css':'profile_ui.css'}
        mime = 'text/html; charset=utf-8'
        if path in files:
            body = (ROOT / files[path]).read_bytes()
            if path.endswith('.js'):mime='text/javascript'
            if path.endswith('.css'):mime='text/css'
        elif path in ('/map.json','/satellite.json','/satellite.png') and BASEMAP_DIR:
            asset = BASEMAP_DIR / path[1:]
            if not asset.is_file():
                return self.send_error(404)
            mime = 'image/png' if path.endswith('.png') else 'application/json'
            try:
                manifest = json.loads((BASEMAP_DIR / 'manifest.json').read_text())
                body = asset.read_bytes()
                if not isinstance(manifest, dict) or not isinstance(manifest.get('files'), dict) or not isinstance(manifest.get('expires'), (float, int)) or not math.isfinite(manifest['expires']) or manifest['expires'] <= time.time() or hashlib.sha256(body).hexdigest() != manifest['files'].get(path[1:]):
                    return self.send_error(404)
            except (OSError, ValueError, KeyError, TypeError):
                return self.send_error(404)
        elif path == '/profile':
            mime='application/json'
            try:
                from point_profile import profile
                q=url.parse_qs(url.urlsplit(self.path).query)
                body=json.dumps(profile(q['model'][0],q['field'][0],grid_at),allow_nan=False).encode()
            except Exception:body=b'{"why":"Profile unavailable"}'
        elif path == '/timeline':
            from range_cache import catalogue
            mime='application/json'
            index=catalogue()
            index['records']=[{k:v for k,v in r.items() if k!='pointValues'} for r in index['records']]
            index['records'].extend(legacy_catalogue())
            body=json.dumps(index).encode()
        elif path == '/frame':
            mime='application/json'
            try:
                q=url.parse_qs(url.urlsplit(self.path).query)
                model,field,valid=(q[k][0] for k in ('model','field','valid'))
                if model not in ('hr','wn') or field not in ('cloud','low','mid','high','wind','humidity','temperature','precipitation'):raise ValueError()
                from range_cache import grid_at as extended
                with GRID_LOCK:
                    result=extended(model,field,valid)
                    if 'why' in result:result=grid_at(model,field,valid)
                    body=json.dumps(result,allow_nan=False).encode()
            except Exception:body=b'{"why":"Frame unavailable"}'
        elif match := re.fullmatch('/grid/(wn|hr)/(cloud|low|mid|high|wind|humidity|temperature|precipitation)/([0-3])', path):
            mime = 'application/json'
            try:
                with GRID_LOCK:
                    body = json.dumps(grid(*match.groups())).encode()
            except Exception:
                body = b'{}'  # Missing data remains missing in the interface.
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8779)
    parser.add_argument('--basemap-dir', type=Path, help='Private retained B01 assets, never fetched by this server')
    parser.add_argument('--replay-port', type=int, default=8767)
    args = parser.parse_args()
    if not all(1024 <= p <= 65535 for p in (args.port, args.replay_port)):
        parser.error('Use unprivileged local ports (1024–65535).')
    REPLAY_PORT = args.replay_port
    BASEMAP_DIR = args.basemap_dir
    PrototypeServer(('127.0.0.1', args.port), Handler).serve_forever()
