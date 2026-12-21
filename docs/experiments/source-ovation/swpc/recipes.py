"""Explicit opt-in retrieval and local native reading."""
import json
from pathlib import Path
def read_saved(path):
    value=json.loads(Path(path).read_text())
    for key in ('Observation Time','Forecast Time','Data Format','coordinates'):
        if key not in value: raise ValueError('missing '+key)
    for row in value['coordinates']:
        if len(row)!=3 or not all(isinstance(x,(int,float)) for x in row):
            raise ValueError('invalid coordinate row')
    return value
def fetch(*,allow_network=False):
    if not allow_network: raise RuntimeError('explicit opt-in required')
    from swpc_kit.client import Client
    with Client() as client:
        return client.ovation_aurora()
if __name__=='__main__':
    print('No request made. read_saved(path) reads local JSON.')
