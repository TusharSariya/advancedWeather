"""Local synthetic sidecar reader. No network or import side effects."""
import json
import math
from datetime import datetime
def read_record(value):
    required={'id','station','valid','position_time','received','sea','air','units','quality','revision'}
    if set(value)!=required or value['units']!='degC':
        raise ValueError('fields_or_units')
    for k in ('id','station','quality'):
        if not isinstance(value[k],str) or not value[k]:
            raise ValueError(k)
    for k in ('valid','position_time','received'):
        if k=='received' and value[k] is None:
            continue
        t=datetime.fromisoformat(value[k].replace('Z','+00:00'))
        if t.utcoffset() is None:
            raise ValueError('offset_required')
    for k in ('sea','air'):
        v=value[k]
        if v is not None and (isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v)):
            raise ValueError(k)
    if type(value['revision']) is not int or value['revision']<1:
        raise ValueError('revision')
    return dict(value)
if __name__=='__main__':
    import sys
    from pathlib import Path
    if len(sys.argv)==2:
        print(read_record(json.loads(Path(sys.argv[1]).read_text())['success']))
    else:
        print('Supply a local examples.json path. No network operations.')
