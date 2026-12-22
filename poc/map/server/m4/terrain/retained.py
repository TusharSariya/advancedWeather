"""Read one unambiguous retained record; no network or database writes."""
import json
from datetime import datetime
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key


def read(source, field):
    reader = Reader(CAMPAIGN_CACHE)
    rows = [row for row in reader.catalogue(source=source) if row['key']['field'] == field]
    if len(rows) != 1:
        raise ValueError('Missing or ambiguous retained record')
    record = reader.get(Key(**rows[0]['key']))
    if record is None:
        raise ValueError('Retained record expired')
    data=json.loads(record['payload'])
    parents=data.get('parents',[])
    if not parents or len(parents)>100:
        raise ValueError('Derived terrain requires bounded parent evidence')
    original_receipts=[]
    for parent in parents:
        original=reader.get(Key(**parent['key']))
        if original is None or original['digest']!=parent['digest']:
            raise ValueError('Missing, expired or changed parent')
        record['expires']=min(record['expires'],original['expires'])
        original_receipts.append(original['receipt'])
    if data.get('receipt') is not None:
        latest=max(original_receipts,key=lambda stamp:datetime.fromisoformat(stamp.replace('Z','+00:00')))
        if datetime.fromisoformat(data['receipt'].replace('Z','+00:00'))!=datetime.fromisoformat(latest.replace('Z','+00:00')):
            raise ValueError('Source receipt disagrees with parents')
        record['derivedReceipt']=record['receipt']
        record['receipt']=data['receipt']
    return record
