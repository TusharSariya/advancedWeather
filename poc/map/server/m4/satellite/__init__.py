"""Read retained native GOES products through the verified offline decoder."""
import importlib.util
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[5]
REPORT = ROOT/'docs/experiments/24-native-scenes'

def evidence():
    # The existing decoder checks rights, expiry, metadata and payload digests.
    # Its native library is optional. Absence produces unavailable through the API.
    if str(REPORT) not in sys.path:
        sys.path.insert(0, str(REPORT))
    spec = importlib.util.spec_from_file_location('satellite_native_decoder', REPORT/'decode.py')
    decoder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(decoder)
    from m4.cache import CAMPAIGN_CACHE
    objects = [decoder.sample(*record) for record in decoder.records(CAMPAIGN_CACHE)]
    if len(objects) != 9:
        raise ValueError('Incomplete retained scenes')
    return dict(objects=objects, sourceRequests=0, mode='Historical retained scans',
                limitation='Small native samples near St. John’s. Hidden lower layers and motion across scan gaps are unknown.')
