"""Operator-only two-request capture. Importing performs no I/O."""
import http.client
import json
import uuid
from dataclasses import replace
from m4.cache import manual_acquire, deadline

STEM = 'https://data.ecmwf.int/forecasts/20261222/00z/ifs/0p25/oper/20261222000000-24h-oper-fc'

def capture(cache, key, ledger, rights, expires, *, preflight_confirmed=False):
    if preflight_confirmed is not True:
        raise ValueError('operator must confirm terms, bounds and campaign preflight')
    product = 'ecmwf-ifs-463'
    ledger.open_product(product, attempts=2, bytes_limit=10*1024*1024, seconds=60)
    index = manual_acquire(cache, replace(key, field='index'), url=STEM+'.index', allowlist={STEM+'.index'}, rights=rights, expires=expires, byte_limit=2*1024*1024, product=product, ledger=ledger)
    rows = [json.loads(line) for line in index['payload'].decode('utf-8').splitlines()]
    chosen = [r for r in rows if r.get('param') == 'tcc' and r.get('levtype') == 'sfc']
    if len(chosen) != 1:
        raise ValueError('unique surface tcc metadata required')
    start, length = chosen[0]['_offset'], chosen[0]['_length']
    if type(start) is not int or type(length) is not int or start < 0 or not 0 < length <= 8*1024*1024:
        raise ValueError('invalid or oversized field')
    end = start+length-1
    def fetch():
        token = str(uuid.uuid4())
        if not ledger.reserve(product, token, length, price_verified=True, permission_verified=True, taxes_verified=True, conversion_verified=True):
            raise ValueError('reservation denied')
        conn = None
        try:
            with deadline(ledger.remaining_seconds(product)):
                conn = http.client.HTTPSConnection('data.ecmwf.int', timeout=ledger.remaining_seconds(product))
                conn.request('GET', STEM.removeprefix('https://data.ecmwf.int')+'.grib2', headers={'Range': f'bytes={start}-{end}', 'Accept-Encoding': 'identity'})
                response = conn.getresponse()
                headers = response.getheaders()
                lengths = [v for k,v in headers if k.lower() == 'content-length']
                if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or any(k.lower() in ('content-encoding', 'transfer-encoding') for k,v in headers):
                    raise ValueError('ambiguous response')
                ledger.guard_response(token, status=response.status, content_length=int(lengths[0]), content_range=response.getheader('Content-Range'), expected_range=(start,end))
                body = response.read(length)
                if len(body) != length:
                    raise ValueError('incomplete field')
                ledger.reconcile(token, length, 0)
                return body
        except BaseException:
            ledger.reject_response(token)
            raise
        finally:
            if conn: conn.close()
    return cache.acquire(key, rights=rights, expires=expires, fetch=fetch)
