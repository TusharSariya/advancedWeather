"""Strict local single-message HRDPS TCDC decoder; no network operations."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import math

KEYS = '''discipline parameterCategory parameterNumber tablesVersion localTablesVersion centre typeOfFirstFixedSurface stepType productDefinitionTemplateNumber dataDate dataTime forecastTime indicatorOfUnitOfTimeRange validityDate validityTime bitmapPresent numberOfMissing Ni Nj gridType latitudeOfSouthernPoleInDegrees longitudeOfSouthernPoleInDegrees angleOfRotationInDegrees iScansNegatively jScansPositively jPointsAreConsecutive alternativeRowScanning'''.split()

def timestamp(date, time):
    return datetime.strptime(f'{date:08d}{time:04d}', '%Y%m%d%H%M').replace(tzinfo=timezone.utc)

def validate_metadata(meta, expected_issue, expected_valid):
    required = dict(discipline=0, parameterCategory=6, parameterNumber=1,
                    tablesVersion=4, localTablesVersion=1, centre='cwao',
                    typeOfFirstFixedSurface='sfc', stepType='instant',
                    productDefinitionTemplateNumber=0)
    for key, value in required.items():
        if meta[key] != value:
            raise ValueError(f'unsupported {key}: {meta[key]}')
    issue = timestamp(meta['dataDate'], meta['dataTime'])
    valid = timestamp(meta['validityDate'], meta['validityTime'])
    units = {0: 60, 1: 3600}
    if meta['indicatorOfUnitOfTimeRange'] not in units or meta['forecastTime'] < 0:
        raise ValueError('unsupported lead')
    if issue != expected_issue or valid != expected_valid or valid != issue + timedelta(seconds=meta['forecastTime'] * units[meta['indicatorOfUnitOfTimeRange']]):
        raise ValueError('issue/lead/valid mismatch')
    return issue, valid

def normalize_values(values, bitmap):
    if len(values) != len(bitmap) or any(x not in (0, 1) for x in bitmap):
        raise ValueError('invalid bitmap')
    result = []
    for value, present in zip(values, bitmap):
        if not present:
            result.append(None)
        elif not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError('cloud outside percent range')
        else:
            result.append(float(value))
    return result

def decode_file(path, *, expected_issue, expected_valid, received_utc):
    """Return scan-order values, geographic coordinates, metadata and separate UTC times.

    Receipt is caller-supplied complete local acquisition time, never inferred from GRIB.
    Raises ValueError for unsupported content; ecCodes errors propagate on corruption.
    """
    import eccodes as ec
    if ec.codes_get_api_version() != '2.50.2':
        raise ValueError('requires ecCodes C API 2.50.2')
    if received_utc.tzinfo is None or received_utc.utcoffset() != timedelta(0):
        raise ValueError('receipt must be UTC aware')
    data = Path(path).read_bytes()
    if len(data) < 20 or data[:4] != b'GRIB' or data[7] != 2 or data[-4:] != b'7777' or int.from_bytes(data[8:16], 'big') != len(data):
        raise ValueError('expected exactly one complete GRIB2 message')
    handle = ec.codes_new_from_message(data)
    try:
        meta = {key: ec.codes_get(handle, key) for key in KEYS}
        issue, valid = validate_metadata(meta, expected_issue, expected_valid)
        values = ec.codes_get_values(handle)
        bitmap = ec.codes_get_array(handle, 'bitmap') if meta['bitmapPresent'] else [1] * len(values)
        if len(values) != meta['Ni'] * meta['Nj'] or sum(x == 0 for x in bitmap) != meta['numberOfMissing']:
            raise ValueError('grid/bitmap count mismatch')
        return dict(metadata=meta, values=normalize_values(values, bitmap),
                    latitudes=ec.codes_get_array(handle, 'latitudes').tolist(),
                    longitudes=ec.codes_get_array(handle, 'longitudes').tolist(),
                    issue_utc=issue, valid_utc=valid, received_utc=received_utc)
    finally:
        ec.codes_release(handle)
