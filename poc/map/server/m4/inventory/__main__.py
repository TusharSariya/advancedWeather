import json
from pathlib import Path
from . import build_registry
print(json.dumps(build_registry(Path(__file__).resolve().parents[5]), indent=2, sort_keys=True))
