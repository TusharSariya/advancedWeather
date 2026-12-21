"""Opt-in SDK recipe and offline ZIP envelope reader."""
import io
import zipfile
def read_archive(payload):
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        names = z.namelist()
        if len(names) != 1 or not names[0].endswith('.txt'):
            raise ValueError('Expected one sounding text member')
        text = z.read(names[0]).decode('utf-8')
    if not text.startswith('#') or len(text.splitlines()) < 2:
        raise ValueError('Missing sounding header or levels')
    return text
def retrieve(time, station, *, allow_network=False):
    if not allow_network:
        raise RuntimeError('Explicit network opt-in required')
    if len(station) != 11 or not station.isalnum():
        raise ValueError('Invalid station identifier')
    from siphon.simplewebservice.igra2 import IGRAUpperAir
    return IGRAUpperAir.request_data(time, station, derived=False)
if __name__ == '__main__':
    print('Offline default. No request made.')
