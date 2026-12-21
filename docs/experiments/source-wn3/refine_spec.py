"""Offline, deterministic refinements of the selected Google operations."""
import json
from pathlib import Path
ROOT=Path(__file__).parent

def refine(document):
    paths={}
    examples=sum((json.loads((ROOT/(s+'.examples.json')).read_text()) for s in ['earthengine','bigquery','storage']),[])
    for path,item in document['paths'].items():
        if path=='/v1/{name}':
            path='/v1/projects/{projectId}/operations/{operationId}'
            item['get']['parameters']=[x for x in item['get']['parameters'] if x['name']!='name']+[{'name':n,'in':'path','required':True,'schema':{'type':'string','pattern':'^[^/]+$'}} for n in ['projectId','operationId']]
        elif '/{project}/' in path:
            path=path.replace('/{project}/','/projects/{projectId}/')
            for op in item.values():
                for x in op['parameters']:
                    if x['name']=='project':
                        x['name']='projectId';x['description']='Project ID or number without projects/ prefix.'
                        x['schema']={'type':'string','pattern':'^[^/]+$'}
        paths[path]=item
        for op in item.values():
            for c in [op.get('requestBody',{}).get('content',{}).get('application/json',{}),op['responses']['200'].get('content',{}).get('application/json',{})]:
                ref=c.get('schema',{}).get('$ref','').split('/')[-1]
                hits=[e['value'] for e in examples if e['schema']==ref]
                if hits:c['examples']={f'synthetic_{i}':{'value':v} for i,v in enumerate(hits)}
    document['paths']=paths
    for n,fields in {'bigquery_QueryRequest':['query'],'earthengine_ComputeValueRequest':['expression'],'earthengine_ExportTableRequest':['expression']}.items():document['components']['schemas'][n]['required']=fields
    return document,examples
