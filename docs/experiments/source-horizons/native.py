"""Reader for reduced synthetic native rows, not general Horizons output."""
import csv
import math
from datetime import datetime

def read(payload):
    if payload.get('error'):
        raise ValueError('embedded error')
    text = payload.get('result', '')
    if text.count('$$SOE') != 1 or text.count('$$EOE') != 1:
        raise ValueError('missing or duplicate table')
    body = text.split('$$SOE')[1].split('$$EOE')[0].strip()
    rows = []
    for row in csv.reader(body.splitlines()):
        if len(row) != 4 or row[-1] != '':
            raise ValueError('unexpected reduced fixture layout')
        when = datetime.strptime(row[0], '%Y-%b-%d %H:%M')
        az, el = float(row[1]), float(row[2])
        if not all(map(math.isfinite, (az, el))) or not (0 <= az < 360 and -90 <= el <= 90):
            raise ValueError('invalid angles')
        rows.append((when, az, el))
    if not rows:
        raise ValueError('empty table')
    return rows
