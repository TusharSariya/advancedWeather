"""Read-only qualified Horizons samples from the local campaign cache."""
import csv
import hashlib
import io
import json
import re
import sqlite3
import time
import math
from datetime import datetime, timezone
from m4.cache import CAMPAIGN_CACHE, Key, metadata_digest, permission
from .capture import PRODUCT, plan, validate


def sample(site, valid, target):
    item=next(i for i in plan() if i['site']==site and i['target']==target)
    key=Key(PRODUCT,'2026-12-23T00:00:00Z','2026-12-23T00:00:00Z','session-469','ephemeris',target+'-'+site,'airless','topocentric','avalon')
    with sqlite3.connect(f'file:{CAMPAIGN_CACHE}?mode=ro',uri=True) as db:
        if db.execute('SELECT 1 FROM revoked WHERE source=?',(PRODUCT,)).fetchone():raise ValueError('source revoked')
        row=db.execute('SELECT receipt,expires,rights,digest,payload,metadata FROM objects WHERE key=?',(key.identity(),)).fetchone()
    if row is None:raise ValueError('no retained sample')
    receipt,expires,rights,digest,payload,metadata=row
    rights=json.loads(rights);permission(rights)
    received=datetime.fromisoformat(receipt)
    if received.tzinfo is None or received>datetime.now(timezone.utc):raise ValueError('invalid receipt')
    if type(expires) not in (int,float) or not math.isfinite(expires) or expires<=received.timestamp():raise ValueError('invalid expiry')
    if expires<=time.time():raise ValueError('expired source')
    if metadata_digest(key.identity(),receipt,expires,rights,digest)!=metadata or hashlib.sha256(payload).hexdigest()!=digest:raise ValueError('integrity')
    document=validate(payload,item);text=document['result']
    rows=list(csv.reader(io.StringIO(text.split('$$SOE')[1].split('$$EOE')[0])))
    rows=[r for r in rows if r]
    model=re.search(r'Target body name:.*?\{source:\s*([^}]+)\}',text)
    record=None
    for hour,r in enumerate(rows):
        instant=f'2026-12-23T{hour:02}:00:00Z'
        if valid==instant:
            record=dict(site=site,target=target,validUTC=instant,azimuthDeg=float(r[3]),altitudeDeg=float(r[4]),receivedUTC=receipt,
                sourceVersion=document['signature']['version'],model=model[1].strip() if model else 'unknown',
                convention='true-north-clockwise;topocentric;AIRLESS',assumedElevationM=50,evidence='computed',
                cadenceSeconds=3600,attribution='NASA/JPL Horizons',releaseUTC=None,availableUTC=None)
    return dict(status='ready' if record else 'unavailable',reason=None if record else 'unsupported site, target or time combination — no exact retained hour',record=record,
        contentSHA256=digest,initializationUTC=None,cacheHit=True,cacheScope='retained raw provider response; read-only SQLite',expires=expires)
