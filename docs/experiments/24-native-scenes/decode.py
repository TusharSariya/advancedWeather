"""Offline, read-only verified-cache native point sampling; no network."""
import ctypes as C
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time
from navigation import navigate

lib = C.CDLL('/opt/homebrew/lib/libnetcdf.dylib')

def check(code):
    if code: raise ValueError('netCDF error '+str(code))

class Native:
    def __init__(self, payload):
        self.buffer=C.create_string_buffer(payload)
        self.id=C.c_int()
        check(lib.nc_open_mem(b'local',0,C.c_size_t(len(payload)),self.buffer,C.byref(self.id)))
    def close(self): check(lib.nc_close(self.id))
    def var(self,name):
        v=C.c_int(); check(lib.nc_inq_varid(self.id,name.encode(),C.byref(v))); return v.value
    def attr(self,var,name):
        typ=C.c_int(); length=C.c_size_t()
        code=lib.nc_inq_att(self.id,var,name.encode(),C.byref(typ),C.byref(length))
        if code: return None
        if typ.value==2:
            out=C.create_string_buffer(length.value+1);check(lib.nc_get_att_text(self.id,var,name.encode(),out));return out.value.decode()
        out=(C.c_double*length.value)();check(lib.nc_get_att_double(self.id,var,name.encode(),out))
        return out[0] if length.value==1 else list(out)
    def raw(self,name,indices):
        out=C.c_double(); idx=(C.c_size_t*len(indices))(*indices)
        check(lib.nc_get_var1_double(self.id,self.var(name),idx,C.byref(out))); return out.value
    def value(self,name,indices):
        v=self.var(name);raw=self.raw(name,indices)
        if raw==self.attr(v,'_FillValue') or not math.isfinite(raw):return None
        scale=self.attr(v,'scale_factor');offset=self.attr(v,'add_offset')
        return raw*(1 if scale is None else scale)+(0 if offset is None else offset)
    def axis(self,name):
        dim=C.c_int(); size=C.c_size_t();check(lib.nc_inq_dimid(self.id,name.encode(),C.byref(dim)));check(lib.nc_inq_dimlen(self.id,dim,C.byref(size)))
        return [self.value(name,[i]) for i in range(size.value)]


def records(path):
    db=sqlite3.connect(f'file:{path}?mode=ro',uri=True)
    try:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('cache integrity')
        if db.execute("select 1 from revoked where source='goes19-native-403'").fetchone():raise ValueError('revoked')
        for key,receipt,expires,rights,digest,payload,metadata in db.execute("select key,receipt,expires,rights,digest,payload,metadata from objects where source='goes19-native-403'"):
            r=json.loads(rights)
            if r.get('free') is not True or r.get('store') is not True or r.get('revoked',False) or expires<=time.time():raise ValueError('rights or expiry')
            expected=hashlib.sha256(json.dumps([key,receipt,expires,r,digest],sort_keys=True,allow_nan=False).encode()).hexdigest()
            if metadata!=expected or hashlib.sha256(payload).hexdigest()!=digest:raise ValueError('integrity')
            k=json.loads(key)
            if '.nc?generation=' in k['field']:yield k,receipt,digest,payload
    finally:db.close()


def sample(k,receipt,digest,payload):
    n=Native(payload)
    try:
        pv=n.var('goes_imager_projection')
        m={a:n.attr(pv,a) for a in ('semi_major_axis','semi_minor_axis','perspective_point_height','longitude_of_projection_origin','sweep_angle_axis')}
        lat,dlon=map(math.radians,(47.56,-52.71-m['longitude_of_projection_origin']))
        a,b=m['semi_major_axis'],m['semi_minor_axis'];N=a/math.sqrt(1-(1-b*b/a/a)*math.sin(lat)**2)
        X,Y,Z=N*math.cos(lat)*math.cos(dlon),N*math.cos(lat)*math.sin(dlon),N*b*b/a/a*math.sin(lat)
        dx=a+m['perspective_point_height']-X
        x,y=math.asin(Y/math.sqrt(dx*dx+Y*Y+Z*Z)),math.atan2(Z,dx)
        xs,ys=n.axis('x'),n.axis('y');col=min(range(len(xs)),key=lambda i:abs(xs[i]-x));row=min(range(len(ys)),key=lambda i:abs(ys[i]-y))
        field='CMI' if 'CMIPF/' in k['field'] else 'ACM' if 'ACMF/' in k['field'] else 'HT'
        q=n.var('DQF');fv=n.var(field)
        grid=[]
        for j in range(row-2,row+3):
            line=[]
            for i in range(col-2,col+3):
                line.append({'row':j,'col':i,'lat_lon':navigate(xs[i],ys[j],m),'value':n.value(field,[j,i]),'dqf':n.value('DQF',[j,i])})
            grid.append(line)
        return dict(source='https://storage.googleapis.com'+k['field'],sha256=digest,receipt=receipt,
                    metadata={v:n.attr(-1,v) for v in ('platform_ID','instrument_type','time_coverage_start','time_coverage_end','date_created','production_data_source','scene_id','title')},projection=m,shape=[len(ys),len(xs)],spacing_radians=[xs[1]-xs[0],ys[1]-ys[0]],field=field,units=n.attr(fv,'units'),quality={v:n.attr(q,v) for v in ('flag_values','flag_meanings','_FillValue')},flags={v:n.attr(fv,v) for v in ('flag_values','flag_meanings','_FillValue')},site=grid[2][2],grid_5x5=grid)
    finally:n.close()

if __name__=='__main__':
    cache=Path.home()/'.local/state/advancedWeather/m4-cache.sqlite'
    result=[sample(*r) for r in records(cache)]
    if len(result)!=9:raise ValueError('expected nine objects')
    print(json.dumps({'evidence':'native retained point/grid samples; no coastal registration','objects':result},indent=2,allow_nan=False))
