"""Offline conversion of supplied Google discovery documents; no network."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent
SELECT = {'earthengine': ['projects.value.compute', 'projects.table.export', 'projects.operations.get'], 'bigquery': ['jobs.query', 'jobs.insert', 'jobs.get', 'jobs.getQueryResults'], 'storage': ['objects.get', 'objects.list']}

def build(inputs):
    spec = {'openapi':'3.1.0','info':{'title':'WeatherNext 3 Google service operations','version':'2026-12-21','description':'Documented Google HTTP operations; not a WeatherNext API. Discovery-derived native schemas, not a normalized forecast contract. Optional provider fields remain optional. Examples are synthetic. See API.md for workflow and guards.'},'paths':{},'components':{'schemas':{},'securitySchemes':{'googleOAuth':{'type':'oauth2','flows':{'authorizationCode':{'authorizationUrl':'https://accounts.google.com/o/oauth2/v2/auth','tokenUrl':'https://oauth2.googleapis.com/token','scopes':{'https://www.googleapis.com/auth/cloud-platform':'Google Cloud service access; IAM and WeatherNext entitlement still required'}}}}}}}
    for service, doc in inputs.items():
        used=set()
        def schema(node):
            if not isinstance(node,dict):return node
            if '$ref' in node:
                used.add(node['$ref']);return {'$ref':'#/components/schemas/'+service+'_'+node['$ref']}
            out={}
            for k,v in node.items():
                if k in ('id','location','annotations','required','default'):continue
                if k in ('properties',):out[k]={n:schema(x) for n,x in v.items()}
                elif k in ('items','additionalProperties') and isinstance(v,dict):out[k]=schema(v)
                elif k in ('minimum','maximum'):out[k]=float(v)
                elif k == 'type' and v == 'any':continue
                else:out[k]=v
            return out
        def walk(node):
            for method in node.get('methods',{}).values():
                if method['id'].removeprefix(service+'.') not in SELECT[service]:continue
                path='/'+doc.get('servicePath','')+method['path']
                path=path.replace('{+','{')
                params=[]
                for name,param in method.get('parameters',{}).items():
                    params.append({'name':name,'in':param['location'],'required':param.get('required',False),'description':param.get('description',''),'schema':schema(param)})
                op={'operationId':method['id'].replace('.','_'),'summary':method['id'],'description':method.get('description',''),'x-evidence':{'url':'https://'+service+'.googleapis.com/$discovery/rest?version='+doc['version'],'revision':doc['revision'],'checked_utc':'2026-12-21'},'servers':[{'url':doc['rootUrl'].rstrip('/')}],'security':[{'googleOAuth':['https://www.googleapis.com/auth/cloud-platform']}],'parameters':params,'responses':{'200':{'description':'Provider response; inspect service-level completion and error fields.','content':{'application/json':{'schema':schema(method.get('response',{}))}}},'default':{'description':'HTTP failure; 400 invalid input, 401 authentication, 403 entitlement/IAM/quota, 404 missing resource, 429 quota, 5xx transient. Preserve provider body.','content':{'application/json':{'schema':{'type':'object','properties':{'error':{'type':'object','properties':{'code':{'type':'integer'},'message':{'type':'string'},'status':{'type':'string'},'errors':{'type':'array','items':{'type':'object'}}}}}}}}}}}
                if 'request' in method:op['requestBody']={'required':True,'content':{'application/json':{'schema':schema(method['request'])}}}
                if method['id']=='storage.objects.get':
                    op['parameters'] += [{'name':'alt','in':'query','schema':{'type':'string','enum':['json','media'],'default':'json'}},{'name':'Range','in':'header','description':'Single byte range, media only; inclusive offsets. Never interpret as geographic subset.','schema':{'type':'string','pattern':'^bytes=[0-9]+-[0-9]*$'}}]
                    op['responses']['200']['content']['application/octet-stream']={'schema':{'type':'string','format':'binary'}}
                    op['responses']['206']={'description':'Partial media bytes','headers':{'Content-Range':{'schema':{'type':'string'}}},'content':{'application/octet-stream':{'schema':{'type':'string','format':'binary'}}}}
                    op['responses']['416']={'description':'Range not satisfiable; stop and reconcile object generation/size.'}
                spec['paths'].setdefault(path,{})[method['httpMethod'].lower()]=op
            for resource in node.get('resources',{}).values():walk(resource)
        walk(doc)
        done=set()
        while used-done:
            name=sorted(used-done)[0];done.add(name)
            spec['components']['schemas'][service+'_'+name]=schema(doc['schemas'][name])
    return spec

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Requires local public discovery JSON files; no requests made.')
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    inputs={s:json.loads((args.directory/(s+'-discovery.json')).read_text()) for s in SELECT}
    from refine_spec import refine
    from split_spec import split
    document, examples = refine(build(inputs))
    split(document, examples)
