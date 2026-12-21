"""Local readers only. No work on import."""
import json
from pathlib import Path
def read_sidecar(path):
    value=json.loads(Path(path).read_text())
    for field in value['decoded']:
        if field['variable'] not in ('SEEI','TRSP') or field['legend']!='ECCC-0-5':
            raise ValueError('unknown variable or legend')
        if any(x is not None and (type(x) is not int or not 0<=x<=5) for x in field['values']):
            raise ValueError('invalid category')
    return value
def read_grib(path):
    import cfgrib
    return cfgrib.open_datasets(str(Path(path)),backend_kwargs={'indexpath':''})
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--local-sidecar')
    p.add_argument('--local-grib')
    a=p.parse_args()
    if a.local_sidecar: print(read_sidecar(a.local_sidecar))
    elif a.local_grib: print(read_grib(a.local_grib))
    else: print('Choose an explicit local input. No requests made.')
