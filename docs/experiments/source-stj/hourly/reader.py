from datetime import datetime,timedelta,timezone
def decode(r):
    if not isinstance(r['station'],str) or len(r['station'])!=3:raise ValueError("station")
    if type(r['hour']) is not int or not 1<=r['hour']<=24:raise ValueError("hour")
    result=dict(r)
    for key,unit in [('range','nT'),('mean','nT'),('max_rate','nT/min'),('standard_deviation','nT')]:
        if r['units'][key]!=unit or len(r[key])!=3 or any(type(v) not in (int,float) for v in r[key]):raise ValueError("shape or units")
        result[key]=[None if v in (9999,99999) else v for v in r[key]]
    start=datetime.strptime(r['date'],'%Y-%m-%d').replace(tzinfo=timezone.utc)+timedelta(hours=r['hour']-1)
    result['interval']=[start.isoformat(),(start+timedelta(hours=1)).isoformat()]
    return result
