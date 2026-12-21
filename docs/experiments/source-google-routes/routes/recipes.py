"""Offline result reader. Provider SDK usage is documented in README."""
def matrix(elements):
    result={}
    for e in elements:
        key=(e.get('originIndex',0),e.get('destinationIndex',0))
        if key in result: raise ValueError('duplicate element')
        if e.get('status',{}).get('code',0) or e.get('condition')!='ROUTE_EXISTS':
            result[key]=None
            continue
        duration=e.get('duration')
        if not isinstance(duration,str) or not duration.endswith('s'):raise ValueError('missing duration')
        result[key]=(float(duration[:-1]),float(e['staticDuration'][:-1]))
    if set(result)!={(0,0),(0,1),(1,0),(1,1)}:raise ValueError('incomplete matrix')
    return result
