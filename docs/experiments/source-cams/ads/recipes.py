"""SDK recipe. Import and default invocation perform no service request."""
import argparse,json
from pathlib import Path
def request():
    return json.loads(Path(__file__).with_name('examples.json').read_text())[0]['value']['inputs']
def retrieve(target,execute=False):
    if not execute:return request()
    import cdsapi
    return cdsapi.Client().retrieve('cams-global-atmospheric-composition-forecasts',request(),target)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--execute',action='store_true')
    p.add_argument('--target',default='cams.grib')
    a=p.parse_args()
    print(retrieve(a.target,a.execute))

def inspect_result(job, result, actual_size):
    """Offline semantic gate for already-decoded synthetic job/result metadata."""
    if job.get('status') != 'successful':
        return None
    asset = result.get('asset', {}).get('value', {})
    try:
        expected = int(asset['file:size'])
    except (KeyError, ValueError, TypeError):
        return None
    if not asset.get('href') or not asset.get('type') or expected != actual_size:
        return None
    return asset
