"""Offline sidecar reader and SDK pseudocode. Import/default makes no requests."""
import json
from pathlib import Path

SDK_RECIPE = '''# Opt-in example for a future authorized collection, unexecuted here.
import warnings
from overturemaps import record_batch_reader
from overturemaps.core import StacIndexWarning
warnings.simplefilter("error", StacIndexWarning)
reader = record_batch_reader("building", bbox=(-52.72,47.55,-52.70,47.57))
if reader is None:
    raise RuntimeError("No reader; coverage unresolved")
for batch in reader:
    pass  # Preserve every native column, file/release and actual complete receipt.
# Repeat for building_part; never infer a known empty obstruction set from None.
'''

def read_examples(path=None):
    return json.loads(Path(path or Path(__file__).with_name('examples.json')).read_text())

if __name__ == '__main__':
    print(SDK_RECIPE)
