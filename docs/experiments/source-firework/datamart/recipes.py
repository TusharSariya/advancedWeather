"""Local SDK recipe. Import/default execution never retrieves data."""
import json
from pathlib import Path
def read_sidecar(path):
    obj=json.loads(Path(path).read_text())
    if obj.get("level") not in ("Sfc","EAtm") or not 0<=obj.get("lead_hours",-1)<=72:
        raise ValueError("Invalid native sidecar")
    return obj
def decode_local(path, *, opt_in=False):
    if not opt_in:
        raise ValueError("Explicit opt-in required")
    if not Path(path).is_file():
        raise ValueError("Local file required")
    import xarray as xr
    return xr.open_dataset(path,engine="cfgrib",backend_kwargs={"indexpath":"","errors":"raise"})
if __name__=="__main__":
    print("Local recipe only; no retrieval.")
