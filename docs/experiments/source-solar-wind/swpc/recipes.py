"""Local native reader. Import and default execution perform no requests."""
import json
from pathlib import Path

def read(raw, field):
    rows=json.loads(raw)
    if not isinstance(rows,list) or not rows:
        raise ValueError("empty or non-array")
    result=[]
    for row in rows:
        if not isinstance(row,dict) or not {'time_tag','source','active',field} <= row.keys():
            raise ValueError("missing native fields")
        if type(row['active']) is not bool or not isinstance(row['source'],str):
            raise ValueError("invalid source flag")
        v=row[field]
        if v is not None and (isinstance(v,bool) or not isinstance(v,(int,float))):
            raise ValueError("invalid measurement")
        result.append(row.copy())
    return result

def parse_with_sdk(raw,kind):
    """Explicit opt-in local parsing with separately installed swpc-kit."""
    from swpc_kit.parse import parse_rtsw_mag_1m,parse_rtsw_wind_1m
    return {'mag':parse_rtsw_mag_1m,'wind':parse_rtsw_wind_1m}[kind](raw)

if __name__=='__main__':
    samples=json.loads(Path(__file__).with_name('examples.json').read_text())
    for sample in samples:
        if sample['status']=='200':
            field='bz_gsm' if sample['operationId']=='read_mag' else 'proton_speed'
            read(json.dumps(sample['value']),field)
    print('PASS local native examples')
