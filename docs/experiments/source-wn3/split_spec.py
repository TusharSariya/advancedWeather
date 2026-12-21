"""Offline packaging of refined discovery subset into independent service specs."""
import json
from pathlib import Path
ROOT=Path(__file__).parent

def split(document, examples):
    for service in ['earthengine','bigquery','storage']:
        part={k:v for k,v in document.items() if k not in ['paths','components','info']}
        part['info']={**document['info'],'title':f'WeatherNext 3 via Google {service}'}
        part['paths']={path:item for path,item in document['paths'].items() if next(iter(item.values()))['operationId'].startswith(service+'_')}
        part['components']={'securitySchemes':document['components']['securitySchemes'],'schemas':{n:s for n,s in document['components']['schemas'].items() if n.startswith(service+'_')}}
        service_examples=[e for e in examples if e['schema'].startswith(service+'_')]
        for item in part['paths'].values():
            for op in item.values():
                c=op['responses']['200'].get('content',{}).get('application/json',{})
                ref=c.get('schema',{}).get('$ref','').split('/')[-1]
                hits=[e['value'] for e in service_examples if e['schema']==ref]
                if hits:c['examples']={f'synthetic_{i}':{'value':v} for i,v in enumerate(hits)}
        (ROOT/(service+'.openapi.json')).write_text(json.dumps(part,indent=2,sort_keys=True)+'\n')
        (ROOT/(service+'.examples.json')).write_text(json.dumps(service_examples,indent=2,sort_keys=True)+'\n')

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('spec',type=Path);parser.add_argument('examples',type=Path)
    args=parser.parse_args();split(json.loads(args.spec.read_text()),json.loads(args.examples.read_text()))
