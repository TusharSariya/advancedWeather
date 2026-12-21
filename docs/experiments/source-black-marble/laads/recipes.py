"""Offline request description. No transport or authentication at import/run."""
def request(resource_id):
    if not resource_id or resource_id.startswith('/') or '..' in resource_id.split('/'):
        raise ValueError('relative provider file path required')
    return {'method':'GET','base':'https://ladsweb.modaps.eosdis.nasa.gov','path':'/api/v2/content/archives/'+resource_id,'authentication':'Earthdata download token supplied outside source control'}
if __name__ == '__main__':
    assert request('synthetic/file.h5')['method']=='GET'
    try:
        request('../file')
    except ValueError:
        print('PASS offline request and rejected invalid path')
    else:
        raise AssertionError('invalid path accepted')
