"""Independently transform API native corners offline using installed PROJ."""
import math
import os
import shutil
import subprocess
from m4.terrain.mrdem import view

command=shutil.which('cs2cs')
if command is None:raise SystemExit('Install PROJ and put cs2cs on PATH to run independent registration checks.')
for product in ('mrdem','hrdem'):
    for site in ('st-johns','whitbourne'):
        result=view(site,73,product)
        cells=[result['center'],*[c for c in result['ray'] if c['mask']!='outside']]
        projected=[];expected=[]
        for cell in cells:
            w,s,e,n=cell['nativeBounds']
            projected.extend([(w,n),(e,n),(e,s),(w,s)])
            expected.extend(cell['geometry']['coordinates'][0][:4])
        text=''.join(f'{x} {y}\n' for x,y in projected)
        completed=subprocess.run([command,'-f','%.12f','EPSG:3979','EPSG:4326'],input=text,text=True,capture_output=True,check=True,env=dict(os.environ,PROJ_NETWORK='OFF'))
        actual=[[float(row.split()[1]),float(row.split()[0])] for row in completed.stdout.splitlines()]
        assert len(actual)==len(expected)
        assert all(math.dist(a,b)<1e-8 for a,b in zip(actual,expected))
        print(product,site,len(actual),'native corners agree with offline PROJ')
