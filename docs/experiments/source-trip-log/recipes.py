"""Offline reader for a fictional trip record profile."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
FIELDS = set('version trip site revision consent start_utc received_utc predicted actual visit access outcome independent_observation'.split())
PHASE = set('drive_min setup_min teardown_min delay_min'.split())
def instant(s):
    if not s or not s.endswith('Z'):
        raise ValueError('UTC required')
    return datetime.fromisoformat(s.replace('Z','+00:00'))
def read(text):
    r=json.loads(text)
    if set(r)!=FIELDS or any(set(r[k])!=PHASE for k in ('actual','predicted')):
        raise ValueError('unexpected fields')
    if r['site'] not in ('fictional-coast','fictional-inland') or r['trip']!='fictional-trip-A' or r['consent']!='synthetic-public':
        raise ValueError('public fixture profile required')
    for k in ('actual','predicted'):
        for v in r[k].values():
            if v is not None and (type(v) not in (int,float) or v<0):raise ValueError('duration')
    for k in ('start_utc','received_utc'):
        if r[k] is not None:instant(r[k])
    return r

def ready(r):
    x=r['predicted']
    if r['start_utc'] is None or any(x[k] is None for k in ('drive_min','setup_min','delay_min')):return None
    return (instant(r['start_utc'])+timedelta(minutes=x['drive_min']+x['setup_min']+x['delay_min'])).astimezone(ZoneInfo('America/St_Johns')).isoformat()
def outcome(r):
    return 'unknown' if r['visit']=='skipped' and not r['independent_observation'] else r['outcome']
def select(rows,cutoff):
    eligible=[r for r in rows if r['received_utc'] is not None and instant(r['received_utc'])<=instant(cutoff)]
    return max(eligible,key=lambda r:r['revision']) if eligible else None
