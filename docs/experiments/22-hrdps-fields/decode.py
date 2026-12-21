"""Bounded, opt-in real decode: three public files, no archive or polling."""
import datetime as dt
import json
import pathlib
import urllib.request
import eccodes as ec

BASE = 'https://dd.weather.gc.ca/20261221/WXO-DD/model_hrdps/continental/2.5km/00/001/'
KEYS = '''discipline parameterCategory parameterNumber tablesVersion localTablesVersion centre generatingProcessIdentifier typeOfGeneratingProcess typeOfFirstFixedSurface scaleFactorOfFirstFixedSurface scaledValueOfFirstFixedSurface shortName name units missingValue bitmapPresent numberOfMissing gridType Ni Nj latitudeOfSouthernPoleInDegrees longitudeOfSouthernPoleInDegrees angleOfRotationInDegrees iScansNegatively jScansPositively dataDate dataTime forecastTime indicatorOfUnitOfTimeRange stepType validityDate validityTime productDefinitionTemplateNumber'''.split()
rows = []
for name in ('TCDC', 'VISLFG', 'VISIFG'):
    product = 'HRDPS' if name == 'TCDC' else 'HRDPS-WEonG'
    url = BASE + f'20261221T00Z_MSC_{product}_{name}_Sfc_RLatLon0.0225_PT001H.grib2'
    with urllib.request.urlopen(url, timeout=30) as r:
        headers = dict(r.headers)
        data = r.read(5_000_001)
    if len(data) > 5_000_000:
        raise ValueError('bounded response exceeded')
    if data[:4] != b'GRIB' or data[-4:] != b'7777' or int.from_bytes(data[8:16], 'big') != len(data):
        raise ValueError('invalid or partial message')
    h = ec.codes_new_from_message(data)
    meta = {}
    for key in KEYS:
        try:
            meta[key] = ec.codes_get(h, key)
        except ec.CodesInternalError:
            meta[key] = None
    cells = []
    for site, lat, lon in [('St Johns public city point',47.56,-52.71),('Whitbourne public town point',47.42,-53.55)]:
        cell = dict(ec.codes_grib_find_nearest(h,lat,lon)[0])
        cells.append({'site':site, 'requested_lat':lat,'requested_lon':lon, **cell})
    # Force full unpack, not just header inspection.
    values = ec.codes_get_values(h)
    assert len(values) == meta['Ni'] * meta['Nj']
    rows.append({'field':name,'uri':url,'headers':headers,'received_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'bytes':len(data),'decoder':ec.codes_get_api_version(),'metadata':meta,'cells':cells})
    ec.codes_release(h)
pathlib.Path(__file__).with_name('extract.json').write_text(json.dumps(rows,indent=2)+'\n')
print('PASS: three real fields fully unpacked and two Avalon cells per field')
