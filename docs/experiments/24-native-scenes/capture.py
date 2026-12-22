"""Root-only, explicit anonymous capture. Import and tests never acquire data."""
import argparse
import http.client
import json
import re
import time
import uuid
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'poc/map/server'))
from m4.cache import Key, campaign_cache, deadline
from m4.budget import campaign_ledger

HOST = 'storage.googleapis.com'
BUCKET = 'gcp-public-data-goes-19'
PRODUCT = '403-goes19-three-native-scenes'
WINDOWS = ('2026/355/16', '2026/356/03', '2026/355/20')
PRODUCTS = ('ABI-L2-CMIPF', 'ABI-L2-ACMF', 'ABI-L2-ACHAF')
PREFIXES = tuple(f'{p}/{w}/' for w in WINDOWS for p in PRODUCTS)
RIGHTS = {'free': True, 'store': True, 'source': 'https://www.noaa.gov/nodd/datasets'}
CAP = 256*1024**2


def listing_path(prefix):
    if prefix not in PREFIXES:
        raise ValueError('unapproved prefix')
    # Only fixed constants can enter query. No pagination or user query input.
    return f'/storage/v1/b/{BUCKET}/o?prefix={prefix}&maxResults=100'


def select(payload, prefix):
    doc = json.loads(payload)
    if not isinstance(doc, dict) or 'nextPageToken' in doc:
        raise ValueError('truncated or invalid listing')
    items = []
    for obj in doc.get('items', []):
        name = obj.get('name', '')
        if not name.startswith(prefix) or not re.fullmatch(r'[A-Za-z0-9_./-]+', name) or '..' in name:
            raise ValueError('invalid object name')
        base = name.rsplit('/', 1)[-1]
        channel = 'C13' if prefix.startswith('ABI-L2-CMIPF/') else ''
        product = prefix.split('/')[0]
        if not re.fullmatch(r'OR_'+product+r'-M6'+channel+r'_G19_s[0-9]{14}_e[0-9]{14}_c[0-9]{14}\.nc', base):
            continue
        size = obj.get('size', '')
        generation = obj.get('generation', '')
        if not isinstance(size, str) or not size.isascii() or not size.isdigit() or not isinstance(generation, str) or not generation.isdigit():
            raise ValueError('invalid object metadata')
        items.append((name, int(size), generation))
    return sorted(items)[:1]


class Capture:
    def __init__(self, cache, ledger, factory=http.client.HTTPSConnection):
        self.cache, self.ledger, self.factory = cache, ledger, factory
        self.allowed_objects = set()
        self.used = 0
        self.listings = self.objects = 0
        self.ledger.open_product(PRODUCT, attempts=24, bytes_limit=CAP, seconds=180)

    def get(self, path, limit, *, listing, revision):
        if listing:
            if path not in [listing_path(p) for p in PREFIXES] or self.listings >= 12:
                raise ValueError('listing not approved')
            self.listings += 1
        else:
            if path not in self.allowed_objects or not re.fullmatch('/'+BUCKET+r'/[A-Za-z0-9_./-]+', path) or '..' in path or self.objects >= 12:
                raise ValueError('object not approved')
            self.objects += 1
        if limit <= 0 or self.used+limit > CAP:
            raise ValueError('session byte cap')
        key = Key('goes19-native-403', '2026-12-22T00:00:00Z', '2026-12-22T00:00:00Z', revision, 'deterministic', path, 'native', 'ABI-fixed-grid', 'full-disk')
        def fetch():
            token = str(uuid.uuid4())
            self.ledger.reserve(PRODUCT, token, limit, price_verified=True, permission_verified=True, taxes_verified=True, conversion_verified=True)
            conn = None
            try:
                def remaining():
                    seconds = self.ledger.remaining_seconds(PRODUCT)
                    if seconds <= 0: raise TimeoutError('session deadline')
                    return seconds
                with deadline(remaining()):
                    conn = self.factory(HOST, timeout=remaining())
                    conn.request('GET', path, headers={'Accept':'application/json' if listing else 'application/octet-stream', 'Accept-Encoding':'identity'})
                    response = conn.getresponse()
                    headers = response.getheaders()
                    lengths = [v for k,v in headers if k.lower() == 'content-length']
                    if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or any(k.lower() in ('content-encoding', 'transfer-encoding') for k,v in headers):
                        raise ValueError('ambiguous headers')
                    length = int(lengths[0])
                    self.ledger.guard_response(token, status=response.status, content_length=length, content_range=response.getheader('Content-Range'))
                    if listing and response.getheader('Content-Type', '').split(';')[0].lower() != 'application/json':
                        raise ValueError('listing must be JSON')
                    if not listing and length != limit: raise ValueError('object size changed')
                    chunks, count = [], 0
                    while count < length:
                        sock = conn.sock or response.fp.raw._sock
                        sock.settimeout(remaining())
                        chunk = response.read1(min(65536, length-count))
                        remaining()
                        if not chunk or count+len(chunk)>length: raise ValueError('partial or excess body')
                        chunks.append(chunk)
                        count += len(chunk)
                    self.used += count
                    self.ledger.reconcile(token, count, 0)
                    return b''.join(chunks)
            except BaseException:
                self.ledger.reject_response(token)
                raise
            finally:
                if conn: conn.close()
        return self.cache.acquire(key, rights=RIGHTS, expires=time.time()+86400*30, fetch=fetch)

    def run(self):
        for prefix in PREFIXES:
            record = self.get(listing_path(prefix), 1024**2, listing=True, revision='fixed-window-list-v1')
            for name, size, generation in select(record['payload'], prefix):
                if size <= 0 or size+self.used+9*1024**2 > CAP:
                    print(json.dumps({'skipped':name, 'reason':'size budget'})); continue
                # Only a locally validated listing supplies the allowlisted object.
                self.allowed_objects.add('/'+BUCKET+'/'+name)
                result = self.get('/'+BUCKET+'/'+name, size, listing=False, revision=generation)
                print(json.dumps({'object':name,'size':size,'digest':result['digest'],'receipt':result['receipt']}))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute-root-approved', action='store_true')
    args = parser.parse_args()
    if not args.execute_root_approved: parser.error('explicit root execution required')
    Capture(campaign_cache(), campaign_ledger()).run()
