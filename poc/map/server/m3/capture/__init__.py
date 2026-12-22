"""One explicitly invoked bounded capture; offline by default."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import tempfile
import os
from m3.budget import Budget, Route
from m3.packages import canonical

RUN = datetime(2026, 12, 22, tzinfo=timezone.utc)
LEADS = (24, 25, 26, 27)
DOCS = tuple('https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/' + p + '/readme_en.md' for p in ('licence', 'usage-policy'))
URLS = tuple(f'https://dd.weather.gc.ca/20261222/WXO-DD/model_hrdps/continental/2.5km/00/{h:03d}/20261222T00Z_MSC_HRDPS_TCDC_Sfc_RLatLon0.0225_PT{h:03d}H.grib2' for h in LEADS)
ANCHORS = {'stjohns': (47.56, -52.71, 2552475), 'whitbourne': (47.42, -53.55, 2494042)}
IDENTITY = dict(provider='HRDPS', run='2026-12-22T00:00:00Z', leads=list(LEADS), field='cloud_total', level='surface', member='deterministic', grid='hrdps-continental', revision='1')

def utc(value):
    return value.isoformat().replace('+00:00', 'Z')

def dry_manifest():
    return dict(identity=IDENTITY, documents=DOCS, files=[dict(url=url, validUtc=utc(RUN+timedelta(hours=h))) for h,url in zip(LEADS,URLS)], requests=6, requests_limit=12, bytes_limit=33554432, seconds_limit=180, provider_cost=0, live=False)

def seal(paths, received):
    from m3.decode import decode_file
    from m3.grid import Grid
    import eccodes as ec
    frames, files, fingerprint = [], {}, None
    for h, path in zip(LEADS, paths):
        valid = RUN + timedelta(hours=h)
        if valid <= received:
            raise ValueError('insufficient lead')
        decoded = decode_file(path, expected_issue=RUN, expected_valid=valid, received_utc=received)
        grid = Grid(decoded, expected_fingerprint=fingerprint)
        fingerprint = grid.fingerprint
        cells = grid.crop()
        sites, checks = {}, {}
        raw = path.read_bytes()
        handle = ec.codes_new_from_message(raw)
        try:
            for name, (lat, lon, index) in ANCHORS.items():
                reference = ec.codes_grib_find_nearest(handle, lat, lon)[0]
                actual = grid.lookup(lat, lon)
                if actual is None or actual['index'] != index or reference['index'] != index or actual['value'] != reference['value']:
                    raise ValueError('independent nearest mismatch')
                sites[name] = index
                checks[name] = dict(index=index, value=float(reference['value']), lat=float(reference['lat']), lon=float(reference['lon']))
        finally:
            ec.codes_release(handle)
        name = f'{h:03d}.json'
        files[name] = canonical(cells).encode()
        frames.append(dict(validUtc=utc(valid), file=name, sha256=hashlib.sha256(raw).hexdigest(), size=len(raw), sites=sites, independent=checks))
    return frames, files, fingerprint

def capture(store, transport, expected_terms=None, review_terms=None):
    """Caller supplies reviewed terms hashes. Cache hit never invokes transport."""
    def factory():
        if review_terms is None and (expected_terms is None or set(expected_terms) != set(DOCS) or any(len(v) != 64 for v in expected_terms.values())):
            raise ValueError('reviewed terms hashes required')
        routes = [Route(u.split('/')[2], '/' + u.split('/',3)[3], True, 'free', 'docs/experiments/m3/intake/README.md') for u in DOCS+URLS]
        budget = Budget(routes)
        def fetch(url, purpose):
            if url not in DOCS+URLS:
                raise ValueError('unapproved exact URL')
            try:
                return budget.fetch(url, transport, purpose=purpose)
            finally:
                (store.root/'capture-session.json').write_text(canonical(dict(events=budget.events, bytes=budget.bytes, updatedUtc=utc(datetime.now(timezone.utc)))))
        files = {}
        for n,url in enumerate(DOCS):
            data = fetch(url, 'terms')
            if expected_terms is not None and hashlib.sha256(data).hexdigest() != expected_terms[url]:
                raise ValueError('terms changed; stop for review')
            files[f'terms-{n}.md'] = data
        if review_terms is not None and review_terms(files) is not True:
            raise ValueError('terms not confirmed')
        hashes = {url: hashlib.sha256(files[f'terms-{n}.md']).hexdigest() for n,url in enumerate(DOCS)}
        with tempfile.TemporaryDirectory(prefix='m3-capture-') as temp:
            paths = []
            for h,url in zip(LEADS,URLS):
                data = fetch(url, 'TCDC')
                if len(data)<20 or data[:4]!=b'GRIB' or data[7]!=2 or data[-4:]!=b'7777' or int.from_bytes(data[8:16],'big')!=len(data):
                    raise ValueError('invalid payload')
                path = Path(temp)/f'{h:03d}.grib2'
                path.write_bytes(data)
                paths.append(path)
                originals = store.root/'capture-originals-20261222-00'
                originals.mkdir(mode=0o700, exist_ok=True)
                retained = originals/path.name
                retained.write_bytes(data)
                retained.chmod(0o600)
                (originals/'expiry.json').write_text(canonical({'deleteBeforeUtc':utc(datetime.now(timezone.utc)+timedelta(days=7))}))
            received = datetime.now(timezone.utc)
            frames, crops, fingerprint = seal(paths, received)
        files.update(crops)
        manifest = dict(schemaVersion=1, rights={'retention_permitted':True}, expires_at=None, source='HRDPS', synthetic=False, units='%', issueUtc=None, releaseUtc=None, runUtc=utc(RUN), fullReceiptUtc=utc(received), attribution='Data Source: Environment and Climate Change Canada', licenseUrl=DOCS[0], frames=frames, gridFingerprint=fingerprint, requests=budget.events, bytes=budget.bytes, providerCost=0, termsHashes=hashes)
        return manifest, files
    return store.get_or_create(IDENTITY, factory)
