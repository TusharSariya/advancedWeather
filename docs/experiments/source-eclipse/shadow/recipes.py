"""Synthetic local sidecar reader."""
import json
from pathlib import Path
def read(path):
    r=json.loads(Path(path).read_text())
    ring=r['geometry']['coordinates'][0]
    if r['geometry']['type']!='Polygon' or len(ring)<4 or ring[0]!=ring[-1]:
        raise ValueError('closed polygon required')
    return r
if __name__=='__main__':
    print(read(Path(__file__).parents[1]/'fixture.json')['event_id'])
