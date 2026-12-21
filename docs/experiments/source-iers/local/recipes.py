import json
from pathlib import Path
def read(path):
    row = json.loads(Path(path).read_text())
    if set(row) != {'MJD','UT1_UTC','status','unit'}:
        raise ValueError('invalid fields')
    if row['unit'] != 's' or row['status'] not in {'predicted','final','unknown'}:
        raise ValueError('invalid units or status')
    if type(row['MJD']) not in (int,float):
        raise ValueError('invalid epoch')
    if row['UT1_UTC'] is not None and type(row['UT1_UTC']) not in (int,float):
        raise ValueError('invalid value')
    return row
