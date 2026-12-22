"""Read-only native crop checks. Requires retained permitted SQLite and NumPy."""
import hashlib, io, json, pathlib, sqlite3, time, math
from datetime import datetime
import numpy as np
import importlib.util
_profile_path=pathlib.Path(__file__).resolve().parents[1]/"21-horizon-mask/coarse.py"
_spec=importlib.util.spec_from_file_location("coarse_profile",_profile_path)
_coarse=importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_coarse)
from earth_engine import PRODUCTS, SITES, bearing, in_sector


def distance_km(lat, lon, plat, plon):
    p,q=map(math.radians,(lat,plat))
    a=math.sin((q-p)/2)**2+math.cos(p)*math.cos(q)*math.sin(math.radians(plon-lon)/2)**2
    return 6371.0088*2*math.asin(math.sqrt(min(1,max(0,a))))


def cell_area(lat, dx, dy):
    return 6371.0088**2*abs(math.radians(dx)*(math.sin(math.radians(lat+dy/2))-math.sin(math.radians(lat-dy/2))))


def age_valid(values, masks):
    return (masks>0)&np.isfinite(values)&(values>=0)&(values<255)&(values==np.floor(values))


def run(path):
    db = sqlite3.connect('file:'+str(path)+'?mode=ro', uri=True)
    sources = tuple('viirs-'+p+'-404' for p in PRODUCTS)
    records = []
    for key, receipt, expires, rights, digest, payload, metadata_hash in db.execute('SELECT key,receipt,expires,rights,digest,payload,metadata FROM objects WHERE source IN (?,?,?)', sources):
        k=json.loads(key)
        terms=json.loads(rights)
        assert expires > time.time() and terms['store'] and not terms.get('revoked')
        assert not db.execute('SELECT 1 FROM revoked WHERE source=?',(k['source'],)).fetchone()
        assert metadata_hash==hashlib.sha256(json.dumps([key,receipt,expires,terms,digest],sort_keys=True,allow_nan=False).encode()).hexdigest()
        assert datetime.fromisoformat(receipt).tzinfo is not None
        assert hashlib.sha256(payload).hexdigest()==digest
        records.append((k,payload))
    metadata={(k['source'],k['valid'][:10]):json.loads(p)['assets'][0] for k,p in records if k['field']=='metadata'}
    profiles=json.loads((_profile_path.parent/'coarse-profiles.json').read_text())
    results=[]
    for k,payload in records:
        if k['field']=='metadata':continue
        product=k['source'].split('-')[1]
        site,day=k['field'].rsplit('-',3)[0],k['valid'][:10]
        assert site in SITES
        asset=metadata[k['source'],day]
        bands=PRODUCTS[product][1]
        suffix=day.replace('-','_' if product=='daily' else '')
        assert asset['id']==PRODUCTS[product][0]+'/'+suffix
        assert asset['name']=='projects/earthengine-public/assets/'+asset['id']
        assert asset['startTime'][:10]==day and k['field']==site+'-'+day
        arr=np.load(io.BytesIO(payload),allow_pickle=False)
        assert arr.shape==(49,49) and arr.dtype.names==bands+tuple(b+'_1' for b in bands)
        grid=asset['bands'][0]['grid']; tr=grid['affineTransform']
        assert grid['crsCode']=='EPSG:4326' and not tr.get('shearX') and not tr.get('shearY')
        lat,lon=SITES[site]
        x=int((lon-tr['translateX'])/tr['scaleX'])-24
        y=int((lat-tr['translateY'])/tr['scaleY'])-24
        rad=bands[0]
        valid=np.ones(arr.shape,dtype=bool)
        for band in bands:valid &= (arr[band+'_1']>0)&np.isfinite(arr[band])
        if product!='daily':valid &= arr['cf_cvg']>0
        # Daily codes preserved, without treating all unmasked retrievals as clear.
        else:valid &= (arr['Mandatory_Quality_Flag']==0)&(arr['Snow_Flag']==0)&(((arr['QF_Cloud_Mask'].astype(int)>>6)&3)==0)
        distance_rows={}
        weights={a:[] for a in (0,90,180,270)}
        sectors={a:[] for a in (0,90,180,270)}
        profile=_coarse.normalized(profiles[site.replace('st-johns','stjohns')],site.replace('st-johns','stjohns'))
        screened={h:{a:[] for a in sectors} for h in (0,2,5)}
        for row,col in np.ndindex(arr.shape):
            plat=tr['translateY']+(y+row+.5)*tr['scaleY']
            plon=tr['translateX']+(x+col+.5)*tr['scaleX']
            az=bearing(site,float(plat),float(plon))
            distance=distance_km(lat,lon,float(plat),float(plon))
            ring='0-2' if distance<2 else '2-5' if distance<5 else '5-10' if distance<10 else '10+'
            area=cell_area(float(plat),tr['scaleX'],tr['scaleY'])
            if az is not None:
                for a in sectors:
                    if in_sector(az,a):
                        key=(a,ring)
                        item=distance_rows.setdefault(key,dict(total=0,eligible=0,total_area_km2=0.,eligible_area_km2=0.,weighted_sum=0.,ages=[]))
                        item['total']+=1
                        item['total_area_km2']+=area
                        if not valid[row,col]:continue
                        item['eligible']+=1
                        item['eligible_area_km2']+=area
                        value=float(arr[rad][row,col])
                        item['weighted_sum']+=value*area
                        if product=='daily':
                            age=arr['Latest_High_Quality_Retrieval'][row,col]
                            if age_valid(np.array([age]),np.array([arr['Latest_High_Quality_Retrieval_1'][row,col]]))[0]:item['ages'].append(float(age))
                        weights[a].append(area)
                        sectors[a].append(value)
                        left=math.floor(az/7.5)*7.5
                        horizon=profile[left]+(az-left)/7.5*(profile[(left+7.5)%360]-profile[left])
                        for height in screened:
                            screened[height][a].append(value if height>horizon else 0.)
        result=dict(total_cells=2401, excluded_cells=2401-int(valid.sum()), product=product,site=site,day=day,asset=asset['id'],cells=int(valid.sum()),sectors={a:dict(n=len(v),mean=float(np.mean(v)) if v else None) for a,v in sectors.items()})
        result['area_weighted_sectors']={a:float(np.average(v,weights=weights[a])) if v else None for a,v in sectors.items()}
        result['distance_direction']=[]
        for (a,ring),v in sorted(distance_rows.items()):
            ages=v.pop('ages'); total=v.pop('weighted_sum')
            result['distance_direction'].append(dict(bearing=a,distance_km=ring,**v,mean=total/v['eligible_area_km2'] if v['eligible_area_km2'] else None,age_range=[min(ages),max(ages)] if ages else None))
        result['hypothetical_direct_means']={h:{a:float(np.average(v,weights=weights[a])) if v else None for a,v in cols.items()} for h,cols in screened.items()}
        result['scattered_light']='unknown'
        if product=='daily':
            mask=age_valid(arr['Latest_High_Quality_Retrieval'],arr['Latest_High_Quality_Retrieval_1'])
            ages=arr['Latest_High_Quality_Retrieval'][mask]
            result.update(age_range=[float(ages.min()),float(ages.max())] if ages.size else None,snow=int(np.sum((arr['Snow_Flag_1']>0)&(arr['Snow_Flag']==1))))
        results.append(result)
    assert len(results)==24,len(results)
    return results


if __name__=='__main__':
    path=pathlib.Path.home()/'.local/state/advancedWeather/m4-cache.sqlite'
    for result in run(path):print(json.dumps(result,sort_keys=True))
