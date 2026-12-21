"""Offline generator; run with shared source_contracts directory on PYTHONPATH."""
import json
from pathlib import Path
from contracts import attach_examples
P=Path(__file__).parent
link={'type':'object','required':['rel','href'],'properties':{'rel':{'type':'string'},'href':{'type':'string'},'type':{'type':'string'},'method':{'type':'string'}}}
links={'type':'array','items':link}
asset={'type':'object','required':['href'],'properties':{'href':{'type':'string'},'type':{'type':'string'},'roles':{'type':'array','items':{'type':'string'}}}}
item={'type':'object','required':['type','stac_version','id','geometry','properties','links','assets'],'properties':{'type':{'const':'Feature'},'stac_version':{'type':'string'},'id':{'type':'string'},'collection':{'type':'string'},'geometry':{'type':['object','null']},'bbox':{'type':'array','items':{'type':'number'}},'properties':{'type':'object','required':['datetime'],'properties':{'datetime':{'type':['string','null']},'start_datetime':{'type':'string'},'end_datetime':{'type':'string'}}},'links':links,'assets':{'type':'object','additionalProperties':asset}}}
fc={'type':'object','required':['type','features','links'],'properties':{'type':{'const':'FeatureCollection'},'features':{'type':'array','items':item},'links':links}}
root={'type':'object','required':['id','type','stac_version','description','links','conformsTo'],'properties':{'id':{'type':'string'},'type':{'const':'Catalog'},'stac_version':{'type':'string'},'description':{'type':'string'},'links':links,'conformsTo':{'type':'array','items':{'type':'string'}}}}
spec={'openapi':'3.1.0','info':{'title':'HRDEM selected STAC read contract','version':'2026-12-21','description':'Documentation-derived subset; synthetic examples; provider error bodies unverified.'},'servers':[{'url':'https://datacube.services.geo.ca/stac/api'}],'security':[],'paths':{}}
for path,op,schema in [('/','readCatalog',root),('/search','searchItems',fc)]:
 spec['paths'][path]={'get':{'operationId':op,'responses':{'200':{'description':'STAC JSON','content':{'application/json':{'schema':schema}}},'default':{'description':'Unverified provider error body; preserve status and bytes','content':{'text/plain':{'schema':{'type':'string'}}}}}}}
spec['paths']['/search']['get']['parameters']=[{'name':name,'in':'query','required':False,'schema':{'type':'string'},'description':desc} for name,desc in [('collections','Comma-separated collection IDs'),('bbox','west,south,east,north in WGS84 degrees'),('limit','Positive integer encoded as query text; provider maximum unverified')]]
spec['paths']['/search']['get']['parameters'][2]['schema']={'type':'integer','minimum':1}
samples=[]
def add(id,op,status,value,media='application/json'):
 samples.append(dict(id=id,operationId=op,method='get',direction='response',status=status,mediaType=media,value=value))
add('catalog','readCatalog','200',dict(id='synthetic-catalog',type='Catalog',stac_version='1.0.0',description='Synthetic only',links=[dict(rel='search',href='https://example.invalid/search')],conformsTo=['https://api.stacspec.org/v1.0.0/item-search']))
feature=dict(type='Feature',stac_version='1.0.0',id='synthetic-project',collection='hrdem-lidar',geometry={'type':'Point','coordinates':[-52.71,47.56]},bbox=[-52.71,47.56,-52.71,47.56],properties={'datetime':'2024-07-01T00:00:00Z'},links=[],assets={'dsm':{'href':'https://example.invalid/dsm.tif','type':'image/tiff; application=geotiff; profile=cloud-optimized'},'dtm':{'href':'https://example.invalid/dtm.tif'}})
add('matched-project','searchItems','200',dict(type='FeatureCollection',features=[feature],links=[]))
add('empty-search','searchItems','200',dict(type='FeatureCollection',features=[],links=[]))
add('unavailable-body','searchItems','default','Synthetic unavailable response; actual provider representation unknown','text/plain')
(P/'examples.json').write_text(json.dumps(samples,indent=2)+'\n')
(P/'openapi.json').write_text(json.dumps(attach_examples(spec,samples),indent=2)+'\n')
