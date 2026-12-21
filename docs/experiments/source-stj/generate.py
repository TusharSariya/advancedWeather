import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from contracts import attach_examples
root=Path(__file__).parent/'fdsn'
paths={}
examples=[]
for service,op,media in [('station','getStation','application/xml'),('dataselect','getWaveform','application/vnd.fdsn.mseed')]:
 params=[{'name':k,'in':'query','required':False,'schema':{'type':'string'},'description':'Optional selector. Time strings use UTC. Omitted selectors mean any.'} for k in ['network','station','location','channel','starttime','endtime']]
 if service=='station':params.append({'name':'level','in':'query','required':False,'schema':{'type':'string','enum':['network','station','channel','response'],'default':'station'}})
 responses={'200':{'description':'Native StationXML' if service=='station' else 'Native miniSEED binary','content':{media:{'schema':{'type':'string',**({'format':'binary'} if service=='dataselect' else {})}}}},'204':{'description':'No data, empty body'}}
 for code in ['400','401','403','404','413','414','500','503']:responses[code]={'description':'FDSN error','content':{'text/plain':{'schema':{'type':'string'}}}}
 paths['/fdsnws/'+service+'/1/query']={'get':{'operationId':op,'parameters':params,'responses':responses}}
 examples.append({'id':service+'-bad-request','operationId':op,'method':'get','direction':'response','status':'400','mediaType':'text/plain','value':'Error 400: invalid synthetic time'})
examples.append({'id':'empty-inventory','operationId':'getStation','method':'get','direction':'response','status':'200','mediaType':'application/xml','value':'<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1" schemaVersion="1.2"><Source>Synthetic</Source><Created>2026-12-21T00:00:00Z</Created></FDSNStationXML>'})
spec={'openapi':'3.1.0','info':{'title':'NRCan FDSN selected GET operations','version':'research-2026-12-21'},'servers':[{'url':'https://www.earthquakescanada.nrcan.gc.ca'}],'security':[],'paths':paths}
(root/'examples.json').write_text(json.dumps(examples,indent=2)+'\n')
(root/'openapi.json').write_text(json.dumps(attach_examples(spec,examples),indent=2)+'\n')
