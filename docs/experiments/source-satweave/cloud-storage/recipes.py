"""Opt-in SDK recipe. Import and default execution are offline."""
import argparse
import json
from pathlib import Path

def read_local(path):
    value = json.loads(Path(path).read_text())
    if value.get('dimensions') != ['time', 'latitude', 'longitude']:
        raise ValueError('dimension order')
    field = value['variables']['mosaic_11200_nm']
    if field['units'] != 'K' or field['dtype'] != 'float32':
        raise ValueError('band convention')
    shape = [len(value['coordinates'][k]) for k in value['dimensions']]
    data = field['data']
    if len(data) != shape[0] or any(len(t) != shape[1] or any(len(row) != shape[2] for row in t) for t in data):
        raise ValueError('shape')
    return value

def remote(prefix):
    import obstore
    import xarray as xr
    import zarr
    store = obstore.store.GCSStore(bucket='satweave_1', prefix=prefix)
    return xr.open_zarr(zarr.storage.ObjectStore(store), chunks={})

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--prefix')
    args = parser.parse_args()
    if args.execute:
        if not args.prefix:
            parser.error('--prefix required')
        print(remote(args.prefix))
    else:
        print('Offline recipe. Remote access requires --execute and --prefix.')
