"""Synthetic checklist decision exercise, not a network enforcement gate."""
from urllib.parse import urlsplit


def allowed(url, *, terms=True, fee=False, login=False, redirect=False,
            retention=True, authorized=True, originator=True):
    p = urlsplit(url)
    return (p.scheme == 'https' and p.netloc == 'dd.weather.gc.ca'
            and not p.query and not p.fragment and terms and not fee
            and not login and not redirect and retention and authorized and originator)


url = 'https://dd.weather.gc.ca/SYNTHETIC-TCDC.grib2'
assert allowed(url)
for change in ({'terms': False}, {'fee': True}, {'login': True},
               {'redirect': True}, {'retention': False}, {'authorized': False},
               {'originator': False}):
    assert not allowed(url, **change)
assert not allowed('https://dd.weather.gc.ca.evil.invalid/file')
assert not allowed(url + '?credential=synthetic')
# Persistent derived records survive original-grid expiry.
def survives(kind, days):
    expiry = {'raw': 7, 'debug': 30, 'crop': None, 'manifest': None,
              'native_cells': None, 'terms': None}[kind]
    return expiry is None or days < expiry

assert not survives('raw', 7)
assert not survives('debug', 30)
for kind in ('crop', 'manifest', 'native_cells', 'terms'):
    assert survives(kind, 365)
print('PASS: 16 synthetic rights and retention checks')
