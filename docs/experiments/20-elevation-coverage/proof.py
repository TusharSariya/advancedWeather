"""Offline checks on measured arrays and explicitly synthetic rejection cases."""
import json, math
from pathlib import Path
P=Path(__file__).parent

def difference(dtm,dsm,terrain_valid,surface_valid,datum,other_datum):
    if not terrain_valid or not surface_valid or not datum or datum!=other_datum:
        return None,'unresolved'
    if not all(math.isfinite(v) for v in (dtm,dsm)):
        return None,'unresolved'
    value=dsm-dtm
    return value,'review-negative' if value<0 else 'valid'

def main():
    data=json.loads((P/'observed.json').read_text())
    paired=voids=0
    for a in data['samples']:
        assert 'error' not in a,a
        assert a['crs']=='EPSG:3979' and a['resolution']==[1,1]
        assert len(a['values'])==11 and len(a['valid'])==11
        if a['role']!='dtm': continue
        b=next(b for b in data['samples'] if (b['region'],b['point'],b['item'],b['role'])==(a['region'],a['point'],a['item'],'dsm'))
        assert a['window_transform']==b['window_transform']
        for y in range(11):
            for x in range(11):
                av,bv=a['valid'][y][x],b['valid'][y][x]
                assert (a['values'][y][x] is not None)==av
                assert (b['values'][y][x] is not None)==bv
                value,status=difference(a['values'][y][x],b['values'][y][x],av,bv,'CGVD2013','CGVD2013')
                if value is None: voids+=1
                else: paired+=1
    assert difference(50,58,True,True,'CGVD2013','CGVD2013')==(8,'valid')
    for mask in [(False,True),(True,False),(False,False)]:
        assert difference(50,58,*mask,'CGVD2013','CGVD2013')==(None,'unresolved')
    assert difference(50,58,True,True,None,None)==(None,'unresolved')
    assert difference(50,58,True,True,'CGVD2013','CGVD28')==(None,'unresolved')
    assert difference(50,49,True,True,'CGVD2013','CGVD2013')==(-1,'review-negative')
    print(f'PASS: {paired} measured paired pixels; {voids} unresolved paired positions; synthetic independent masks, unknown/mixed datum and negative difference checks')
if __name__=='__main__': main()
