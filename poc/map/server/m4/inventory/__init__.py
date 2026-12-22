"""Offline, evidence-linked source coverage. No acquisition or inferred readiness."""
import csv
import hashlib
import json
from pathlib import Path

PRODUCTS = ('wn3 wn3 hrdps rdps-astro ifs geps goes goes satweave cams firework '
            'aviation ghcnh igra instruments horizons iers eclipse eclipse simbad imo mpc '
            'ovation solar-wind swpc-text stj omni srs aurorasaurus hrdem mrdem buildings '
            'black-marble eog nl511 ferries parks instruments eccc-hourly buoys era5 goes '
            'gaia occult celestrak donki aurorasaurus worldcover snow osm-osrm google-routes '
            'road-cameras trip-log basemap').split()
INVENTORY = 'docs/research/sources.csv'
BASELINE = 'docs/experiments/m3/walkthrough/README.md'


def read_csv(path):
    with path.open(newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        if not reader.fieldnames or any(None in r or any(v is None for v in r.values()) for r in rows):
            raise ValueError('Malformed CSV: ' + path.name)
        return rows


def build_registry(root):
    """Read checked-in evidence only. Missing or changed inputs fail closed."""
    root = Path(root)
    if hashlib.sha256((root / INVENTORY).read_bytes()).hexdigest() != '9562f48b46d50da82bf6429f482f43516877e8a9531a93a49ab240835bb4824d':
        raise ValueError('Inventory revision changed; review product mapping')
    rows = read_csv(root / INVENTORY)
    if len(rows) != 54 or set(rows[0]) != {'domain', 'priority', 'source', 'data', 'application_and_limits', *('reference_' + str(i) for i in range(1, 6))}:
        raise ValueError('Expected original 54-row source inventory')
    if len({r['source'] for r in rows}) != 54:
        raise ValueError('Duplicate source')
    products = []
    inputs = {INVENTORY, BASELINE}
    for product in sorted(set(PRODUCTS)):
        base = 'docs/experiments/source-' + product
        evidence = [base + '/README.md'] if product != 'basemap' else ['docs/experiments/m2-walkthrough/README.md']
        routes, dispositions = [], []
        if product != 'basemap':
            for filename, target in [('routes.csv', routes), ('dispositions.csv', dispositions)]:
                path = base + '/' + filename
                target.extend(read_csv(root / path))
                evidence.append(path)
            keys = [(r.get('source'), r.get('route'), r.get('product_version'), r.get('access')) for r in routes]
            if len(keys) != len(set(keys)):
                raise ValueError('Ambiguous duplicate routes: ' + product)
        inputs.update(evidence)
        products.append({'product_id': product, 'evidence': evidence,
                         'historical_routes': routes, 'historical_dispositions': dispositions,
                         'route_status_semantics': 'Historical planning assessments, not verified feeds'})
    sources = []
    for number, (row, product) in enumerate(zip(rows, PRODUCTS), 1):
        evidence = next(p['evidence'] for p in products if p['product_id'] == product)
        sources.append({'inventory_row': number, **row, 'product_id': product,
            'disposition': 'retained_report_only' if product == 'hrdps' else 'documentation_only',
            'evidence': evidence + [BASELINE],
            'supported_fields': ['TCDC surface total cloud percent'] if product == 'hrdps' else [],
            'candidate_fields_and_limits': row['data'],
            'intended_view': row['application_and_limits'],
            'rights': {'status': 'requires_receipt_specific_review', 'evidence': evidence},
            'cost': {'status': 'not_authorized', 'historical_basis': 'See product historical_routes'},
            'retention': {'status': 'not_established_by_registry'},
            'timing': {'initialization_utc': '2026-12-22T00:00:00Z' if product == 'hrdps' else None,
                       'actual_release_utc': None,
                       'complete_receipt_utc': '2026-12-22T10:14:37.210127Z' if product == 'hrdps' else None,
                       'valid_utc': ['2026-12-23T%02d:00:00Z' % h for h in range(4)] if product == 'hrdps' else [],
                       'display_timezone': 'America/St_Johns'},
            'geometry': {'status': 'reported_native_crop' if product == 'hrdps' else 'unverified',
                         'anchors': [{'name': 'St. Johns', 'latitude': 47.56, 'longitude': -52.71},
                                     {'name': 'Whitbourne', 'latitude': 47.42, 'longitude': -53.55}]},
            'quality': {'forecast_skill': 'unmeasured', 'live_feed_verified': False},
            'gaps': ['No provider calls or package byte verification in this audit',
                     'No current freshness, complete-cycle readiness or observed calibration established']})
    hashes = {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in sorted(inputs)}
    return {'schema_version': 1, 'audit_date': '2026-12-22', 'sources': sources,
            'products': products, 'input_sha256': hashes,
            'accounting': {'external_requests': 0, 'new_provider_bytes': 0, 'spend': 0,
                           'refresh': 'none', 'retention': 'public metadata only'}}


def load_registry(path, root):
    """Reopen a cached registry only when its complete contents still match inputs."""
    cached = json.loads(Path(path).read_text())
    if cached != build_registry(root):
        raise ValueError('Stale or malformed registry; rebuild explicitly offline')
    return cached
