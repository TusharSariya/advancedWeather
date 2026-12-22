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
print('PASS: 10 synthetic rights gate checks')
