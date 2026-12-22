"""Retained computed ephemerides; no network or interpolation."""
import csv
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from fastapi import APIRouter, HTTPException

VERSION = 1
router = APIRouter()
ROOT = Path(__file__).resolve().parents[5] / 'docs/experiments/18-jupiter-track'
SITES = {'st-johns': ('stjohns', '-52.71,47.56,0.050'),
         'whitbourne': ('whitbourne', '-53.55,47.42,0.050')}


def utc(value):
    time = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if time.tzinfo is None:
        raise ValueError('UTC offset required')
    return time.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def parse_track(site, document):
    if site not in SITES:
        raise ValueError('Unsupported site')
    request = document['request']
    expected = {'SITE_COORD': SITES[site][1], 'COMMAND': '599',
                'CENTER': 'coord@399', 'APPARENT': 'AIRLESS',
                'STEP_SIZE': '30 m', 'TIME_TYPE': 'UT', 'QUANTITIES': '4',
                'COORD_TYPE': 'GEODETIC'}
    if any(request.get(k) != v for k, v in expected.items()):
        raise ValueError('Mismatched site or astronomy configuration')
    response = document['response']
    text = response.get('result', '')
    if response.get('error') or '$$SOE' not in text or '$$EOE' not in text:
        raise ValueError('Missing computed records')
    rows = {}
    for fields in csv.reader(io.StringIO(text.split('$$SOE')[1].split('$$EOE')[0])):
        if not fields:
            continue
        valid = datetime.strptime(fields[0].strip(), '%Y-%b-%d %H:%M').replace(tzinfo=timezone.utc)
        key = utc(valid.isoformat())
        azimuth, altitude = map(float, fields[3:5])
        if key in rows or not all(map(math.isfinite, (azimuth, altitude))) or not 0 <= azimuth < 360 or not -90 <= altitude <= 90:
            raise ValueError('Duplicate time or invalid angles')
        rows[key] = dict(site=site, target='jupiter', validUTC=key,
                         azimuthDeg=azimuth, altitudeDeg=altitude,
                         convention='true-north-clockwise;topocentric;AIRLESS',
                         evidence='computed', cadenceSeconds=1800, assumedElevationM=50,
                         attribution='NASA/JPL Horizons',
                         sourceVersion=response['signature']['version'],
                         model='jup365_merged', releaseUTC=None,
                         availableUTC=None, receivedUTC=document['received_utc'])
    if not rows:
        raise ValueError('Missing computed records')
    return rows


def lookup(site, valid, target='jupiter'):
    if site not in SITES or target != 'jupiter':
        return {'status': 'unavailable', 'reason': 'unsupported site or target', 'record': None}
    key = utc(valid)
    document = json.loads((ROOT / (SITES[site][0] + '.json')).read_text())
    record = parse_track(site, document).get(key)
    return {'status': 'ready' if record else 'unavailable',
            'reason': None if record else 'no exact computed sample', 'record': record}


@router.get('/sample')
def sample(site: str, validUTC: str, target: str = 'jupiter'):
    try:
        return lookup(site, validUTC, target)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
