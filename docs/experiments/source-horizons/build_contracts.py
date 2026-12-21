"""Offline generation. Pass the directory containing shared contracts.py."""
import json
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from contracts import attach_examples
root = Path(__file__).resolve().parent
settings = dict(COMMAND="'599'", EPHEM_TYPE="'OBSERVER'", CENTER="'coord@399'", COORD_TYPE="'GEODETIC'", SITE_COORD="'-52.71,47.56,0.050'", START_TIME="'2027-01-10 00:00'", STOP_TIME="'2027-01-10 02:00'", STEP_SIZE="'1 h'", QUANTITIES="'4'", APPARENT="'AIRLESS'", TIME_TYPE="'UT'", CSV_FORMAT="'YES'")
text = 'Synthetic reduced observer output; not a provider download\nDate__(UT)__HR:MN,Azimuth,Elevation,\n$$SOE\n2027-Jan-10 00:00,79.3,9.0,\n2027-Jan-10 01:00,90.0,20.0,\n2027-Jan-10 02:00,100.0,30.0,\n$$EOE\n'
for name, version, method, path in [('query-api','1.3','get','/api/horizons.api'),('file-api','1.0','post','/api/horizons_file.api')]:
 d=root/name;d.mkdir(exist_ok=True)
 opid='queryObserver' if method=='get' else 'submitObserverFile'
 signature={'type':'object','required':['version','source'],'properties':{'version':{'type':'string'},'source':{'type':'string'}}}
 envelope={'type':'object','properties':{'signature':signature,'result':{'type':'string'},'error':{'type':'string'}},'anyOf':[{'required':['result']},{'required':['error']}]}
 op={'operationId':opid,'description':'Selected observer profile. Examples synthetic. Inspect embedded errors and complete ephemeris rows even on HTTP 200.','responses':{'200':{'description':'JSON output including possible Horizons error','content':{'application/json':{'schema':envelope}}},'400':{'description':'Invalid API request','content':{'application/json':{'schema':{'type':'object','required':['error'],'properties':{'error':{'type':'string'}}}}}},'default':{'description':'Other transport failure; body unspecified'}}}
 samples=[]
 if method=='get':
  op['parameters']=[{'name':k,'in':'query','required':k=='COMMAND','schema':{'type':'string'},'example':v} for k,v in settings.items()]+[{'name':'format','in':'query','schema':{'type':'string','enum':['json']},'example':'json'}]
  (d/'request.json').write_text(json.dumps({'method':'GET','path':path,'query':dict(settings,format='json')},indent=2)+'\n')
 else:
  batch='!$$SOF\n'+'\n'.join(k.replace('EPHEM_TYPE','TABLE_TYPE')+'='+v for k,v in settings.items())+'\n'
  (d/'input.txt').write_text(batch)
  op['requestBody']={'required':True,'content':{'multipart/form-data':{'schema':{'type':'object','required':['input'],'properties':{'input':{'type':'string','description':'File content; multipart file part, filename input.txt'},'format':{'type':'string','enum':['json'],'default':'json'}}}}}}
  samples.append(dict(id='observer-file',operationId=opid,method=method,direction='request',mediaType='multipart/form-data',value={'input':batch,'format':'json'}))
 for sampleid,status,value in [('observer-success','200',{'signature':{'version':version,'source':'NASA/JPL Horizons API'},'result':text}),('empty-success','200',{'signature':{'version':version,'source':'NASA/JPL Horizons API'},'result':'Target description only'}),('embedded-error','200',{'error':'Synthetic invalid observer setting'}),('bad-request','400',{'error':'Synthetic invalid API parameter'})]:
  samples.append(dict(id=sampleid,operationId=opid,method=method,direction='response',status=status,mediaType='application/json',value=value))
 spec={'openapi':'3.1.0','info':{'title':'Horizons '+name+' selected observer contract','version':version,'description':'Checked 2026-12-21; selected JSON profile, not full provider specification.'},'servers':[{'url':'https://ssd.jpl.nasa.gov'}],'security':[],'paths':{path:{method:op}}}
 (d/'examples.json').write_text(json.dumps(samples,indent=2)+'\n')
 (d/'openapi.json').write_text(json.dumps(attach_examples(spec,samples),indent=2)+'\n')
