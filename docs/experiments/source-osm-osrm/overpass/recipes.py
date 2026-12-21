"""Offline native JSON inspection. Client execution is untested."""
import json
from pathlib import Path
def read(path):
    data=json.loads(Path(path).read_text())
    if not isinstance(data,dict): raise ValueError("expected object")
    return data
if __name__=="__main__":
    print("See README for opt-in SDK pseudocode")
