"""Offline build; pass the checkout's scripts/source_contracts directory."""
import json
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from contracts import attach_examples
root = Path(__file__).resolve().parent

def save(folder, paths, server, examples):
    p = root / folder
    p.mkdir(exist_ok=True)
    spec = {'openapi':'3.1.0','info':{'title':'MRDEM '+folder+' documented subset','version':'2026-12-21','description':'Synthetic examples; not a provider-issued schema. See adjacent README for evidence and gaps.'},'servers':[{'url':server}],'security':[],'paths':paths}
    (p/'openapi.json').write_text(json.dumps(attach_examples(spec, examples),indent=2)+'\n')
    (p/'examples.json').write_text(json.dumps(examples,indent=2)+'\n')

link={'type':'object','required':['rel','href'],'properties':{'rel':{'type':'string'},'href':{'type':'string'},'type':{'type':'string'}}}
item={'type':'object','required':['type','stac_version','id','geometry','properties','links','assets'],'properties':{'type':{'const':'Feature'},'stac_version':{'type':'string'},'id':{'type':'string'},'collection':{'type':'string'},'geometry':{'type':['object','null']},'bbox':{'type':'array','items':{'type':'number'},'minItems':4},'properties':{'type':'object','properties':{'datetime':{'type':['string','null']},'start_datetime':{'type':'string'},'end_datetime':{'type':'string'}}},'links':{'type':'array','items':link},'assets':{'type':'object','additionalProperties':{'type':'object','required':['href'],'properties':{'href':{'type':'string'},'type':{'type':'string'},'roles':{'type':'array','items':{'type':'string'}}}}}}}
fc={'type':'object','required':['type','features','links'],'properties':{'type':{'const':'FeatureCollection'},'features':{'type':'array','items':item},'links':{'type':'array','items':link}}}
params=[{'in':'query','name':n,'required':False,'schema':{'type':'string'},'example':v} for n,v in [('collections','mrdem-30'),('bbox','-53.56,47.41,-52.70,47.57')]]
params.append({'in':'query','name':'limit','required':False,'schema':{'type':'integer','minimum':1},'example':1})
paths={'/search':{'get':{'operationId':'searchMrdem','parameters':params,'responses':{'200':{'description':'STAC results','content':{'application/geo+json':{'schema':fc}}},'default':{'description':'Failure body is provider dependent; opaque text representation only','content':{'text/plain':{'schema':{'type':'string'}}}}}}}}
feature={'type':'Feature','stac_version':'1.0.0','id':'synthetic-mrdem','collection':'mrdem-30','geometry':None,'properties':{'datetime':None,'start_datetime':'2011-01-01T00:00:00Z','end_datetime':'2015-12-31T23:59:59Z'},'links':[],'assets':{'synthetic-dtm':{'href':'https://example.invalid/synthetic.tif','type':'image/tiff; application=geotiff; profile=cloud-optimized','roles':['data']}}}
examples=[{'id':name,'operationId':'searchMrdem','method':'get','direction':'response','status':'200','mediaType':'application/geo+json','value':{'type':'FeatureCollection','features':features,'links':[]}} for name,features in [('synthetic-success',[feature]),('synthetic-empty',[])]]
examples.append({'id':'synthetic-unavailable','operationId':'searchMrdem','method':'get','direction':'response','status':'default','mediaType':'text/plain','value':'Synthetic upstream unavailable; not a verified provider error body'})
save('stac',paths,'https://datacube.services.geo.ca/stac/api',examples)
paths={}
for ext,media in [('tif','image/tiff'),('vrt','application/xml')]:
    paths['/mrdem-30/mrdem-30-dtm.'+ext]={'get':{'operationId':'getDtm'+ext.upper(),'description':'Documented file URL; Range support used by COG clients, status and headers not observed in this audit.','parameters':[{'in':'header','name':'Range','required':False,'schema':{'type':'string'},'example':'bytes=0-16383'}],'responses':{'200':{'description':'Full file; avoid national COG download','content':{media:{'schema':{'type':'string','format':'binary'}}}},'206':{'description':'HTTP partial content candidate; verify server behavior before use','content':{media:{'schema':{'type':'string','format':'binary'}}}},'default':{'description':'Unknown service error; never decode as terrain'}}}}
save('files',paths,'https://canelevation-dem.s3.ca-central-1.amazonaws.com',[])
