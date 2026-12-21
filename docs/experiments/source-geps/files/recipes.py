import json
from pathlib import Path
def read_decoded(path):
    row=json.loads(Path(path).read_text())
    required={"edition","perturbationNumber","dataDate","dataTime","step","gridType","units","values"}
    if not required<=row.keys() or row["edition"]!=2 or row["perturbationNumber"]!=7 or row["units"]!="m/s":
        raise ValueError("incomplete_or_incompatible_field")
    if not row["values"] or any(type(x) not in (int,float) for x in row["values"]):
        raise ValueError("missing_values")
    return row
def decode_grib(path,*,allow_decode=False):
    if not allow_decode:
        raise RuntimeError("local_decode_opt_in_required")
    import cfgrib
    return cfgrib.open_datasets(path,backend_kwargs={"read_keys":["perturbationNumber","dataDate","dataTime"]})
