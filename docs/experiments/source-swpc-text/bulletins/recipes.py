"""Offline local reader and explicit opt-in generic transport."""
from pathlib import Path
import argparse
URLS = {name: 'https://services.swpc.noaa.gov/text/'+name+'.txt'
        for name in ('3-day-forecast','27-day-outlook')}
def read_local(path):
    text=Path(path).read_text(encoding='utf-8')
    if not text.startswith(':Product:') or ':Issued:' not in text:
        raise ValueError('unsupported bulletin header')
    return text
def fetch(name, *, allow_network=False):
    if not allow_network:
        raise ValueError('explicit network opt-in required')
    from urllib.request import urlopen
    with urlopen(URLS[name],timeout=10) as response:
        payload=response.read(1_000_001)
        if len(payload)>1_000_000:
            raise ValueError('response exceeds local safety cap')
        return {'body':payload.decode('utf-8'), 'status':response.status,
                'headers':dict(response.headers)}
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--local',type=Path)
    args=parser.parse_args()
    print(read_local(args.local) if args.local else 'Offline recipe. Supply --local PATH.')
