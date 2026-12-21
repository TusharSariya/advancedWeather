"""Opt-in SDK example. Import and default execution perform no requests."""
def observer(*, allow_network=False):
    if not allow_network:
        raise RuntimeError('Explicit network opt-in required; review service policy first')
    from astroquery.jplhorizons import Horizons
    query = Horizons(id='599', location={'lon': -52.71, 'lat': 47.56,
                     'elevation': 0.050, 'body': 399},
                     epochs={'start': '2027-01-10 00:00',
                             'stop': '2027-01-10 02:00', 'step': '1h'})
    return query.ephemerides(quantities='4', refraction=False)

if __name__ == '__main__':
    print('Offline by default. observer(allow_network=True) is opt-in.')
