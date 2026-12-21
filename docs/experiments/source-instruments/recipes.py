"""Offline local record and selected serial reader."""
from datetime import datetime

def instant(s):
    if not s.endswith('Z'):
        raise ValueError('UTC required')
    return datetime.fromisoformat(s.replace('Z', '+00:00'))

def eligible(r, cutoff='2027-01-10T00:00:00Z', available=True):
    if instant(r['start']) > instant(r['end']):
        raise ValueError('reversed interval')
    return bool(available and r['received'] and instant(r['received']) <= instant(cutoff)
                and r['health']=='ok' and r['calibration'] and r['clock_error_s'] is not None
                and 0 <= r['clock_error_s'] <= 1 and r['value'] is not None)

def sqm(line):
    if not line.endswith('\r\n'):
        raise ValueError('truncated response')
    fields=line.strip().split(',')
    suffixes=['m','Hz','c','s','C']
    if len(fields)!=6 or fields[0]!='r':
        raise ValueError('wrong response')
    values=[]
    for field,suffix in zip(fields[1:],suffixes):
        if not field.endswith(suffix):
            raise ValueError('wrong unit')
        values.append(float(field[:-len(suffix)]))
    return {'magnitude':values[0] if values[0]!=0 else None,'raw':line,'values':values}
