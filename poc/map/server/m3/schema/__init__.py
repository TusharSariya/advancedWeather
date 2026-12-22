"""Version 1 synthetic source-record contract; no provider verification implied."""
from datetime import datetime
import math
import re
from zoneinfo import ZoneInfo

VERSION = 1
UNITS = dict(zip(('cloud_low cloud_middle cloud_high cloud_total fog smoke visibility '
                 'temperature dew_point relative_humidity precipitation wind_east '
                 'wind_north transparency seeing aerosol_optical_depth').split(),
                ('%', '%', '%', '%', 'flag', 'flag', 'km', '°C', '°C', '%',
                 'mm/h', 'm/s', 'm/s', 'index 0–1', 'arcsec', '1')))
# Supported means representable by this fixture contract, never verified coverage.
FIELD_STATUS = {field: 'supported' for field in UNITS}


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z', value):
        raise ValueError('explicit UTC Z timestamp required')
    try:
        return datetime.fromisoformat(value[:-1] + '+00:00')
    except ValueError as exc:
        raise ValueError('invalid UTC timestamp') from exc


def display_date(value):
    return utc(value).astimezone(ZoneInfo('America/St_Johns')).date().isoformat()


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_record(record, expected_site=None):
    """Return the unchanged record or raise ValueError. Caller owns its copy."""
    if not isinstance(record, dict) or type(record.get('schemaVersion')) is not int or record['schemaVersion'] != VERSION:
        raise ValueError('unsupported schemaVersion')
    for name in ('source', 'revision', 'member', 'hash', 'field', 'units'):
        if not _text(record.get(name)):
            raise ValueError('missing ' + name)
    for name in ('runUtc', 'issueUtc', 'validUtc'):
        utc(record.get(name))
    if 'fullReceiptUtc' not in record:
        raise ValueError('fullReceiptUtc must be explicit, possibly null')
    if 'releaseUtc' not in record:
        raise ValueError('releaseUtc must be explicit, possibly null')
    release = utc(record['releaseUtc']) if record['releaseUtc'] is not None else None
    receipt = utc(record['fullReceiptUtc']) if record['fullReceiptUtc'] is not None else None
    issue = utc(record['issueUtc'])
    if receipt is not None and receipt < (release or issue):
        raise ValueError('receipt precedes release or issue')
    if utc(record['runUtc']) > issue or (release is not None and issue > release):
        raise ValueError('invalid run/issue/release order')
    site = record.get('site')
    if not isinstance(site, dict) or not _text(site.get('id')) or site.get('crs') != 'EPSG:4326':
        raise ValueError('site identity and CRS required')
    for key, bound in (('latitude', 90), ('longitude', 180)):
        if not _number(site.get(key)) or not -bound <= site[key] <= bound:
            raise ValueError('invalid site coordinate')
    if expected_site is not None and site != expected_site:
        raise ValueError('substituted site')
    for name, keys in (('grid', ('id', 'crs', 'geometry')), ('level', ('type', 'units'))):
        obj = record.get(name)
        if not isinstance(obj, dict) or any(not _text(obj.get(key)) for key in keys):
            raise ValueError('missing ' + name + ' metadata')
    if not _number(record['level'].get('value')):
        raise ValueError('invalid level value')
    if UNITS.get(record['field']) != record['units']:
        raise ValueError('unsupported field or unit')
    if type(record.get('mask')) is not bool:
        raise ValueError('mask must be boolean')
    if 'value' not in record or 'missingReason' not in record:
        raise ValueError('value and missingReason must be explicit')
    value = record['value']
    if record['mask']:
        if value is not None or not _text(record.get('missingReason')):
            raise ValueError('masked cell needs null value and reason')
    else:
        if record.get('missingReason') is not None or not _number(value):
            raise ValueError('unmasked cell needs finite value and null reason')
        unit = record['units']
        if unit == '%' and not 0 <= value <= 100 or unit == 'index 0–1' and not 0 <= value <= 1:
            raise ValueError('value out of range')
        if unit == 'flag' and value not in (0, 1):
            raise ValueError('invalid flag')
        if unit in ('km', 'mm/h', 'arcsec', '1') and value < 0:
            raise ValueError('negative magnitude')
    return record


def eligible_for_cutoff(record, cutoff):
    validate_record(record)
    instant = utc(cutoff)
    return record['fullReceiptUtc'] is not None and utc(record['fullReceiptUtc']) <= instant


def validate_envelope(envelope, expected_identity, generation):
    """Identity requires scene/scenario/source/site/target/cutoff/valid UTC."""
    if not isinstance(envelope, dict) or type(envelope.get('schemaVersion')) is not int or envelope['schemaVersion'] != VERSION:
        raise ValueError('unsupported envelope version')
    keys = ('scene', 'scenario', 'source', 'site', 'target', 'cutoffUtc', 'validUtc')
    identity = envelope.get('identity')
    if not isinstance(identity, dict) or set(identity) != set(keys) or identity != expected_identity:
        raise ValueError('mismatched identity')
    if any(not _text(identity[key]) for key in keys):
        raise ValueError('incomplete identity')
    utc(identity['cutoffUtc']); utc(identity['validUtc'])
    if type(envelope.get('generation')) is not int or envelope['generation'] < 0 or envelope['generation'] != generation:
        raise ValueError('obsolete response')
    if envelope.get('frameStatus') not in ('ready', 'missing', 'quarantined'):
        raise ValueError('invalid frameStatus')
    records = envelope.get('records')
    if not isinstance(records, list) or (envelope['frameStatus'] == 'ready' and not records):
        raise ValueError('invalid records')
    if envelope['frameStatus'] != 'ready' and records:
        raise ValueError('non-ready frames cannot contain readings')
    for record in records:
        validate_record(record)
        if record['source'] != identity['source'] or record['site']['id'] != identity['site'] or record['validUtc'] != identity['validUtc']:
            raise ValueError('record identity mismatch')
        if not eligible_for_cutoff(record, identity['cutoffUtc']):
            raise ValueError('record unavailable at cutoff')
    return envelope
