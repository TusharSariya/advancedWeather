"""Opt-in official SDK recipe. Import and default execution are offline."""
def retrieve(request, target, execute=False):
    if not execute:
        return {'collection': 'reanalysis-era5-single-levels', 'request': request, 'target': target}
    import cdsapi
    return cdsapi.Client().retrieve('reanalysis-era5-single-levels', request, target)

def asset_metadata(body):
    value = body['asset']['value']
    if not isinstance(value['file:size'], int) or value['file:size'] < 0:
        raise ValueError('invalid size')
    if not value['href'].startswith('https://'):
        raise ValueError('invalid location')
    return value['href'], value['file:size'], value['type']

if __name__ == '__main__':
    print('Offline by default. Explicit execution requires an access grant.')
