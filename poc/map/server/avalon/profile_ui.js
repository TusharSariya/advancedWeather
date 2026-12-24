let profileRows=new Map(),profilePending=new Map(),profileErrors=new Map(),profileLayout='overlay',profileFocus='';
const profileColors={cloud:'#93d8ff',wind:'#c3a5ff',humidity:'#ffcf78',temperature:'#ff9482',precipitation:'#62e2bf'};
const pointGeometry = new Map();
const pointReasons = {
 loading:'Loading point readings…', unsupported_field:'Only total cloud available',
 missing_frame:'No retained frame', expired_or_missing_frame:'Retained frame expired or missing',
 missing_footprint:'No qualified cell footprint', outside_coverage:'Outside retained grid',
 masked_cell:'Cell has no value', invalid_coordinates:'Invalid point coordinates',
 identity_mismatch:'Grid or cell identity differs', time_mismatch:'Forecast time differs',
 unqualified_source:'Source evidence unavailable', after_cutoff:'Source after replay cutoff',
 expired:'Retained value expired', invalid_interval:'Hourly interval unavailable',
 load_failed:'Point profile unavailable', disabled:'Layer disabled', town_only:'Public town sample',
};
let pointBatch, pointRefresh;
let pointResolver;

async function locatePoint(version, coordinates) {
 if(!pointGeometry.has(version)){
  const prepared=(pointResolver??=import('/point_selection.mjs')).then(async resolver=>{
   const response=await fetch('/geometry/'+version);
   if(!response.ok)throw Error('Geometry unavailable');
   const grid=resolver.prepareGeometry(await response.json());
   if(grid?.gridVersion!==version)throw Error('Invalid geometry');
   return {grid,resolvePoint:resolver.resolvePoint};
  }).catch(error=>{pointGeometry.delete(version);throw error});
  pointGeometry.set(version,prepared);
 }
 const {grid,resolvePoint}=await pointGeometry.get(version);
 return resolvePoint(grid,coordinates,version);
}

const pointNativeUnit=k=>k==='temperature'?'K':unit(k).trim();
// The archive grid is the one drawn at the chosen time, or at the source's last step.
async function locateArchivePoint(requestedModel,requestedField,coordinates) {
 let frame=await AvalonArchive.frame(requestedModel,requestedField,instants[hour]);
 if(!frame.gridVersion)frame=await AvalonArchive.frame(requestedModel,requestedField,AvalonArchive.source(requestedModel).lastValid);
 if(!frame.gridVersion)return {status:'missing_frame'};
 const resolver=await import('/point_selection.mjs');
 const grid=await AvalonArchive.grid(frame.gridVersion);
 return resolver.resolvePoint(resolver.prepareGeometry(grid,20000),coordinates,frame.gridVersion);
}

async function requestPointLayer(selection,k,requestedModel,requestedField,signal) {
 const archive=inArchive(requestedModel,requestedField);
 if(!archive&&(dataMode==='archive'||requestedModel!=='hr'&&requestedModel!=='wn'))return {status:'missing_frame'};
 if(!archive&&requestedModel==='hr'&&k==='cloud'&&requestedField!=='cloud')return {status:'unsupported_field'};
 let gridVersion=requestedModel==='wn'?'avalon-wn3-res-0p1-v1':
  k==='precipitation'?'avalon-hrdps-precip-v1':'avalon-hrdps-surface-v1';
 let cell;
 try{cell=await (archive?locateArchivePoint(requestedModel,requestedField,selection.coordinates):locatePoint(gridVersion,selection.coordinates))}
 catch{return {status:'missing_footprint',gridVersion}}
 if(cell.status!=='located')return cell;
 if(archive)gridVersion=cell.gridVersion;
 try{
  signal.throwIfAborted();
  const body={model:requestedModel,field:requestedField,gridVersion,cellId:cell.cellId};
  const response=await fetch(archive?'/avalon/map/profile':'/profile',{
   method:'POST',headers:{'Content-Type':'application/json'},signal,
   body:JSON.stringify(archive?{...body,start:instants[0],end:instants.at(-1)}:body),
  });
  if(!response.ok)throw Error('Point profile unavailable');
  const profile=await response.json();
  if(profile.model!==requestedModel||profile.field!==requestedField||
     profile.gridVersion!==gridVersion||profile.cellId!==cell.cellId)
   return {...cell,status:'identity_mismatch'};
  if(!Number.isFinite(profile.expires)||profile.expires*1000<=Date.now())return {...cell,status:'expired'};
  if(!Array.isArray(profile.frames)||profile.frames.length!==instants.length||
     !profile.frames.every((frame,i)=>Date.parse(frame?.valid)===Date.parse(instants[i])))
   return {...cell,status:'time_mismatch'};
  const frames=profile.frames.map(frame=>{
   if(!['available','masked_cell'].includes(frame.status))return {status:frame.status,value:null};
   if(frame.gridVersion!==gridVersion)return {status:'identity_mismatch',value:null};
   if(frame.units!==pointNativeUnit(k)||!Number.isFinite(frame.expires)||!Number.isFinite(Date.parse(frame.receipt)))
    return {status:'unqualified_source',value:null};
   const displayValue=frame.status==='available'?value(frame,k,requestedModel):null;
   const status=frame.status==='available'&&displayValue===null?'unqualified_source':frame.status;
   return {status,value:displayValue,evidence:frame};
  });
  return {...cell,frames,expires:profile.expires*1000};
 }catch{return {...cell,status:'load_failed'}}
}

function clearPointBatch(){
 clearTimeout(pointRefresh);
 pointBatch?.controller.abort();
 pointBatch=undefined;
}

function loadPointProfiles(){
 const selection=AvalonSelection.current();
 if(selection.origin==='preset'){if(pointBatch)clearPointBatch();return}
 const requests=enabled().map(k=>[k,model(k),field(k)]);
 const key=JSON.stringify([selection.revision,requests]);
 if(pointBatch?.key===key)return;
 clearPointBatch();
 const controller=new AbortController();
 const batch=pointBatch={selection,key,controller,rows:null};
 Promise.all(requests.map(async ([k,m,f])=>[k,await requestPointLayer(selection,k,m,f,controller.signal)]))
  .then(rows=>{
   if(batch!==pointBatch||selection!==AvalonSelection.current())return;
   batch.rows=new Map(rows);
   const expires=Math.min(...rows.map(([,row])=>row.expires??Infinity));
   if(Number.isFinite(expires))pointRefresh=setTimeout(()=>{
    if(pointBatch===batch){clearPointBatch();update()}
   },Math.max(0,Math.min(expires-Date.now(),2147483647)));
   update();
  });
}

function clearPointProfiles(){
 clearPointBatch();
 profileRows.clear();profilePending.clear();profileErrors.clear();
}

function pointReading(k,i=hour){
 const selection=AvalonSelection.current();
 const base={revision:selection.revision,valid:instants[i],model:model(k),field:field(k),units:unit(k).trim(),value:null};
 if(!active[k])return {...base,status:'disabled'};
 if(!base.valid)return {...base,status:'time_mismatch'};
 if(selection.origin==='preset'){
  const frame=get(k,i);
  const cellId=site>0?frame?.sites?.whitbourne:(frame?.sites?.stjohns??frame?.sites?.['st-johns']);
  const cell=frame?.cells?.find(c=>c.index===cellId);
  const displayValue=value(cell,k);
  return {...base,status:displayValue!==null?'available':frame?'missing_frame':'loading',
   value:displayValue,evidence:cell?frame:null,
   gridVersion:frame?.gridVersion,cellId,offsetM:null};
 }
 const row=pointBatch?.selection===selection?pointBatch.rows?.get(k):null;
 if(!row)return {...base,status:'loading'};
 const identity={gridVersion:row.gridVersion,cellId:row.cellId,offsetM:row.offsetM};
 if(row.expires<=Date.now())return {...base,...identity,status:'expired'};
 const frame=row.frames?.[i];
 if(frame?.evidence?.expires*1000<=Date.now())return {...base,...identity,status:'expired'};
 return {...base,...identity,...(frame??{status:row.status})};
}
function formatPointReading(k,i=hour){
 const reading=pointReading(k,i);
 return reading.status==='available'?formatLayerValue(k,reading.value):reading.status==='loading'?'…':'—';
}
globalThis.AvalonPoint=Object.freeze({read:pointReading,format:formatPointReading});

function profileData(k){const d=profileRows.get(model(k)+'/'+field(k));return d&&d.expires*1000>Date.now()?d:null}
function profileValue(k,i){
 if(site<0)return pointReading(k,i).value;
 const a=profileData(k)?.frames?.[i],v=a?.values?.[site];
 if(!a||Date.parse(a.valid)!==Date.parse(instants[i]))return null;
 return Number.isFinite(v)?k==='temperature'?v-273.15:v:null
}
function profileScale(k){
 const values=instants.map((_,i)=>profileValue(k,i)).filter(Number.isFinite);
 let lo=k==='temperature'?-10:0,hi=k==='temperature'?10:k==='wind'?20:k==='precipitation'?2:100;
 if(values.length){lo=Math.min(lo,...values);hi=Math.max(hi,...values)}
 return [Math.floor(lo),Math.ceil(hi)]
}
function profileStatus(k){
 if(site<0)return pointReading(k).status==='loading'?'Loading…':'Unavailable';
 const key=model(k)+'/'+field(k);
 return profilePending.has(key)?'Loading…':profileErrors.has(key)?'Load failed · retry on interaction':'Unavailable';
}
function loadProfiles(){
 if(site<0)return;
 for(const k of enabled()){
  const requestedModel=model(k),requestedField=field(k),key=requestedModel+'/'+requestedField;
  if(profileData(k)||profilePending.has(key))continue;
  profileRows.delete(key);profileErrors.delete(key);
  const archive=inArchive(requestedModel,requestedField);
  if(!archive&&(dataMode==='archive'||requestedModel!=='hr'&&requestedModel!=='wn'))continue;
  const generation=dataGeneration;
  const request=fetch(archive?'/avalon/map/profile?'+new URLSearchParams({model:requestedModel,field:requestedField,start:instants[0],end:instants.at(-1)})
    :'/profile?model='+requestedModel+'&field='+requestedField)
   .then(r=>{if(!r.ok)throw Error('Profile request failed');return r.json()})
   .then(d=>{
    if(generation!==dataGeneration)return;
    const valid=d.model===requestedModel&&d.field===requestedField&&d.expires*1000>Date.now()
     &&Array.isArray(d.frames)&&d.frames.length===instants.length
     &&d.frames.every((f,i)=>Date.parse(f.valid)===Date.parse(instants[i]));
    if(!valid)throw Error('Invalid or expired profile');
    profileRows.set(key,d);
   }).catch(()=>{if(generation===dataGeneration)profileErrors.set(key,true)})
   .finally(()=>{if(generation===dataGeneration)profilePending.delete(key);drawProfiles(false)});
  profilePending.set(key,request);
 }
}
function drawProfiles(refresh=true){
 if(!forecastTimeline||!$('.clock input'))return;
 if(refresh)loadProfiles();
 let box=$('#profile-panel');
 if(!box){box=document.createElement('div');box.id='profile-panel';$('.clock').append(box)}
 const focused=document.activeElement,focusId=focused?.id,focusPick=focused?.dataset?.hour;
 const on=enabled();if(!on.includes(profileFocus))profileFocus='';
 const rows=on.map(k=>{
 const [lo,hi]=profileScale(k),color=profileColors[k],v=profileValue(k,hour),norm=i=>90-80*(profileValue(k,i)-lo)/(hi-lo);
 let paths='',segment=[];
 const flush=()=>{if(segment.length)paths+='<polyline points="'+segment.join(' ')+'" fill="none" stroke="'+color+'" stroke-width="1.5" vector-effect="non-scaling-stroke"/>';segment=[]};
 instants.forEach((_,i)=>{if(profileValue(k,i)==null){flush();return}if(k==='precipitation')paths+='<rect x="'+i+'" y="'+norm(i)+'" width=".8" height="'+(90-norm(i))+'" fill="'+color+'"/>';else segment.push(i+','+norm(i))});flush();
 const text=v==null?profileStatus(k):formatLayerValue(k,v);
 return {k,color,paths,text,lo,hi,y:v==null?null:norm(hour)}
 });
 const legend=rows.map(r=>'<button id="focus-'+r.k+'" aria-pressed="'+(profileFocus===r.k)+'" style="color:'+r.color+'" onclick="profileFocus=profileFocus===\''+r.k+'\'?\'\':\''+r.k+'\';drawProfiles()">'+label(r.k)+' <b>'+r.text+'</b><small>'+r.lo+'–'+r.hi+unit(r.k)+' · '+src(r.k).replace('WeatherNext 3','WN3')+'</small></button>').join('');
 const svg=r=>'<g opacity="'+(!profileFocus||profileFocus===r.k?1:.18)+'">'+r.paths+(r.y==null?'':'<circle cx="'+hour+'" cy="'+r.y+'" r="2" fill="'+r.color+'"/>')+'</g>';
 const graphic=rs=>'<svg viewBox="0 0 '+(instants.length-1)+' 100" preserveAspectRatio="none" aria-hidden="true">'+rs.map(svg).join('')+'<path d="M'+hour+' 0V100" stroke="#fff" stroke-width="1" vector-effect="non-scaling-stroke"/></svg>';
 const oldRange=$('.clock input');
 let stable=$('#profile-track');
 if(!stable){stable=document.createElement('div');stable.id='profile-track';stable.innerHTML='<div class="profile-dates"></div><div class="profile-ticks" aria-label="Forecast time scrubber"></div>';box.before(stable);stable.querySelector('.profile-ticks').append(oldRange)}
 const captureSaved=$('#captures');if(captureSaved)captureSaved.remove();
 box.innerHTML=
  '<div class="profile-toolbar"><b>'+selectionLabel()+'</b><button id="profile-back" aria-label="Previous hour" onclick="setTime(hour-1)">−1h</button><button id="profile-reference" onclick="setTime(instants.indexOf(forecastTimeline.anchor))">'+(dataMode==='archive'?'Now':'Reference')+'</button><button id="profile-next" aria-label="Next hour" onclick="setTime(hour+1)">+1h</button><button id="profile-layout" aria-pressed="'+(profileLayout==='rows')+'" onclick="profileLayout=profileLayout===\'overlay\'?\'rows\':\'overlay\';drawProfiles()">'+(profileLayout==='overlay'?'Separate graphs':'Overlay graphs')+'</button></div>'+
  '<div id="profile-chart" class="'+profileLayout+'"><div class="profile-keys">'+legend+'</div><div class="profile-lines">'+(profileLayout==='overlay'?graphic(rows):rows.map(r=>'<div>'+graphic([r])+'</div>').join(''))+'</div></div>'+
  '';
 positionProfileTrack();
 stable.querySelector('.profile-dates').innerHTML=profileDates();
 oldRange.removeAttribute('list');oldRange.oninput=()=>setTime(oldRange.value);
 oldRange.onkeydown=e=>{if(e.key==='PageUp'||e.key==='PageDown'){e.preventDefault();setTime(hour+(e.key==='PageUp'?24:-24))}};
 const capturesBox=captureSaved;
 if(capturesBox){box.append(capturesBox);capturesBox.querySelectorAll('.capture-row,.capture-title').forEach(e=>e.hidden=true);}
 const pending=on.filter(k=>site<0?pointReading(k).status==='loading':profilePending.has(model(k)+'/'+field(k))).length;
 const failed=on.filter(k=>site<0?pointReading(k).status==='load_failed':profileErrors.has(model(k)+'/'+field(k))).length;
 const receiptStatus=pending?' · Loading '+pending+' layers…':failed?' · '+failed+' layer loads failed':'';
 const receipts=on.map(k=>profileValue(k,hour)==null?null:site<0?captureInfo(pointReading(k).evidence)?.captured:profileData(k)?.frames?.[hour]?.receipt).filter(Boolean).sort((a,b)=>Date.parse(a)-Date.parse(b));
 if(capturesBox&&receipts.length){const summary=capturesBox.querySelector('summary');if(summary)summary.textContent='Captured '+stampLabel(receipts[0])+(receipts[0]===receipts.at(-1)?'':' – '+stampLabel(receipts.at(-1)))+' · '+receipts.length+' of '+on.length+' layers'+receiptStatus;}
 else if(capturesBox){const summary=capturesBox.querySelector('summary');if(summary)summary.textContent=pending?'Loading captured values…':failed?'Profile load failed · retry on interaction':'No captured values at this hour · 0 of '+on.length+' layers';}
 for(const el of box.querySelectorAll('.profile-lines,.profile-ticks'))el.onclick=e=>{if(e.target.tagName==='INPUT')return;const r=el.getBoundingClientRect();setTime(Math.round((instants.length-1)*(e.clientX-r.left)/r.width))};
 if(focusPick!=null)box.querySelector('[data-hour="'+focusPick+'"]')?.focus({preventScroll:true});
 else if(focusId&&box.contains(document.getElementById(focusId)))document.getElementById(focusId).focus({preventScroll:true});
}
function profileDates(){
 const formatter=new Intl.DateTimeFormat('en-CA',{timeZone:'America/St_Johns',month:'short',day:'numeric'});
 const width=$('#profile-track .profile-ticks')?.clientWidth||0,step=width<400?4:width<750?2:1;
 const ticks=[];let last='',day=0,lastTick=-Infinity;
 instants.forEach((t,i)=>{const d=formatter.format(new Date(t));if(d!==last){if(day++%step===0&&(i===0||i>12)&&i-lastTick>=(instants.length-1)*55/Math.max(width,1)){lastTick=i;ticks.push('<span style="left:'+i/(instants.length-1)*100+'%">'+safe(d)+'</span>');}last=d}});
 return ticks.join('')
}

let profileResize;addEventListener('resize',()=>{clearTimeout(profileResize);profileResize=setTimeout(drawProfiles,100)});

function positionProfileTrack(){
 const track=$('#profile-track'),plot=$('.profile-lines'),clock=$('.clock');
 if(!track||!plot||!clock)return;
 const r=plot.getBoundingClientRect(),c=clock.getBoundingClientRect();
 Object.assign(track.style,{left:(r.left-c.left-clock.clientLeft)+'px',top:(r.top-c.top-clock.clientTop)+'px',width:r.width+'px',height:r.height+'px'});
}
addEventListener('DOMContentLoaded',()=>{const clock=$('.clock');if(clock)new ResizeObserver(positionProfileTrack).observe(clock)});
