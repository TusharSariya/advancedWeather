"""Offline generator; pass directory containing shared contracts.py."""
import json
import sys
from pathlib import Path

def main():
    sys.path.insert(0, sys.argv[1])
    from contracts import attach_examples
    folder = Path(__file__).parent / 'geomet'
    feature = {'type':'object','required':['type','geometry','properties'], 'properties':{'type':{'const':'Feature'},'id':{'type':['string','integer']},'geometry':{'type':['object','null']},'properties':{'type':['object','null']}}}
    collection = {'type':'object','required':['type','features'],'properties':{'type':{'const':'FeatureCollection'},'features':{'type':'array','items':feature},'links':{'type':'array','items':{'type':'object','required':['href','rel'],'properties':{'href':{'type':'string'},'rel':{'type':'string'}}}},'numberReturned':{'type':'integer','minimum':0},'numberMatched':{'type':'integer','minimum':0}}}
    spec = {'openapi':'3.1.0','info':{'title':'GeoMet selected climate feature queries','version':'2026-12-21','description':'Documentation subset. Synthetic bodies. Collection properties intentionally open pending native schema validation.'},'servers':[{'url':'https://api.weather.gc.ca'}],'paths':{}}
    samples=[]
    for name in ('stations','hourly'):
        operation='climate'+name.title()
        params=[{'name':k,'in':'query','required':False,'schema':s} for k,s in {'f':{'type':'string','enum':['json']},'limit':{'type':'integer','minimum':1},'offset':{'type':'integer','minimum':0},'bbox':{'type':'string'},'datetime':{'type':'string'},'CLIMATE_IDENTIFIER':{'type':'string'}}.items()]
        spec['paths']['/collections/climate-'+name+'/items']={'get':{'operationId':operation,'parameters':params,'responses':{'200':{'description':'Feature page; preserve all properties','content':{'application/geo+json':{'schema':collection}}},'default':{'description':'Unverified error representation, retained as opaque text; do not decode as weather','content':{'text/plain':{'schema':{'type':'string'}}}}}}}
        props={'CLIMATE_IDENTIFIER':'8403505'}
        if name=='hourly': props.update(UTC_DATE='2026-11-01 00:00:00',VISIBILITY=None)
        value={'type':'FeatureCollection','features':[{'type':'Feature','geometry':{'type':'Point','coordinates':[-52.7524,47.6186]},'properties':props}],'numberReturned':1,'links':[]}
        samples.extend([{'id':name+'-success','operationId':operation,'method':'get','direction':'response','status':'200','mediaType':'application/geo+json','value':value},{'id':name+'-error','operationId':operation,'method':'get','direction':'response','status':'default','mediaType':'text/plain','value':'Synthetic unavailable response; exact provider error format unknown'}])
    (folder/'examples.json').write_text(json.dumps(samples,indent=2)+'\n')
    (folder/'openapi.json').write_text(json.dumps(attach_examples(spec,samples),indent=2)+'\n')
if __name__=='__main__': main()
