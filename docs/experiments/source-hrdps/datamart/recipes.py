"""Opt-in local SDK reader; import/default execution makes no requests."""
from pathlib import Path


def read_local(path):
    data = Path(path).read_bytes()
    if (len(data) < 20 or data[:4] != b'GRIB' or data[7] != 2
            or int.from_bytes(data[8:16], 'big') != len(data)
            or data[-4:] != b'7777'):
        raise ValueError('incomplete single-message GRIB2')
    import xarray as xr
    return xr.open_dataset(path, engine='cfgrib', backend_kwargs={
        'errors': 'raise', 'indexpath': '',
        'read_keys': ['centre', 'tablesVersion', 'localTablesVersion', 'gridType']})


if __name__ == '__main__':
    print('No requests: call read_local(path) explicitly with a retained GRIB file.')
