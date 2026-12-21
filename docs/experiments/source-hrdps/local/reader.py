"""Synthetic local envelope and decoded projection checks, not a GRIB decoder."""
import json


def envelope(data):
    if len(data) < 20 or data[:4] != b'GRIB' or data[7] != 2 or data[-4:] != b'7777':
        raise ValueError('invalid GRIB2 envelope')
    if int.from_bytes(data[8:16], 'big') != len(data):
        raise ValueError('partial message')
    return data


def sidecar(path):
    obj = json.loads(path.read_text())
    for key in ('Ni', 'Nj'):
        if type(obj[key]) is not int or obj[key] < 1:
            raise ValueError('invalid dimension')
    if len(obj['values']) != obj['Ni'] * obj['Nj']:
        raise ValueError('wrong cell count')
    if any(x is not None and type(x) not in (int, float) for x in obj['values']):
        raise ValueError('invalid value')
    return obj
