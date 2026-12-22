let profileRows=new Map(),profilePending=new Map(),profileErrors=new Map(),profileLayout='overlay',profileFocus='',profileLens=false;
const profileColors={cloud:'#93d8ff',wind:'#c3a5ff',humidity:'#ffcf78',temperature:'#ff9482',precipitation:'#62e2bf'};
function profileData(k){const d=profileRows.get(model(k)+'/'+field(k));return d&&d.expires*1000>Date.now()?d:null}
function profileValue(k,i){
 const a=profileData(k)?.frames?.[i],v=a?.values?.[site];
 if(!a||Date.parse(a.valid)!==Date.parse(instants[i]))return null;
 return Number.isFinite(v)?k==='temperature'?v-273.15:v:null
}
function profileScale(k){
 const values=instants.map((_,i)=>profileValue(k,i)).filter(Number.isFinite);
 let lo=k==='temperature'?-10:0,hi=k==='temperature'?10:k==='wind'?20:k==='precipitation'?2:100;
 if(values.length){lo=Math.min(lo,...values);hi=Math.max(hi,...values)}
 return [lo,hi]
}
function profileStatus(k){
 const key=model(k)+'/'+field(k);
 return profilePending.has(key)?'Loading…':profileErrors.has(key)?'Load failed · retry on interaction':'Unavailable';
}
function loadProfiles(){
 for(const k of enabled()){
  const requestedModel=model(k),requestedField=field(k),key=requestedModel+'/'+requestedField;
  if(profileData(k)||profilePending.has(key))continue;
  profileRows.delete(key);profileErrors.delete(key);
  const request=fetch('/profile?model='+requestedModel+'&field='+requestedField)
   .then(r=>{if(!r.ok)throw Error('Profile request failed');return r.json()})
   .then(d=>{
    const valid=d.model===requestedModel&&d.field===requestedField&&d.expires*1000>Date.now()
     &&Array.isArray(d.frames)&&d.frames.length===instants.length
     &&d.frames.every((f,i)=>Date.parse(f.valid)===Date.parse(instants[i]));
    if(!valid)throw Error('Invalid or expired profile');
    profileRows.set(key,d);
   }).catch(()=>{profileErrors.set(key,true)})
   .finally(()=>{profilePending.delete(key);drawProfiles(false)});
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
 const text=v==null?profileStatus(k):v.toFixed(k==='precipitation'?3:1)+unit(k);
 return {k,color,paths,text,lo,hi,y:v==null?null:norm(hour)}
 });
 const legend=rows.map(r=>'<button id="focus-'+r.k+'" aria-pressed="'+(profileFocus===r.k)+'" style="color:'+r.color+'" onclick="profileFocus=profileFocus===\''+r.k+'\'?\'\':\''+r.k+'\';drawProfiles()">'+label(r.k)+' <b>'+r.text+'</b><small>'+r.lo+'–'+r.hi+unit(r.k)+' · '+src(r.k)+'</small></button>').join('');
 const svg=r=>'<g opacity="'+(!profileFocus||profileFocus===r.k?1:.18)+'">'+r.paths+(r.y==null?'':'<circle cx="'+hour+'" cy="'+r.y+'" r="2" fill="'+r.color+'"/>')+'</g>';
 const graphic=rs=>'<svg viewBox="0 0 '+(instants.length-1)+' 100" preserveAspectRatio="none" aria-hidden="true">'+rs.map(svg).join('')+'<path d="M'+hour+' 0V100" stroke="#fff" stroke-width="1" vector-effect="non-scaling-stroke"/></svg>';
 const ticks=instants.map((_,i)=>'<span>'+on.map(k=>'<i style="background:'+(profileValue(k,i)==null?'#253a48':profileColors[k])+'"></i>').join('')+'</span>').join('');
 const count=Math.max(3,Math.min(15,2*Math.floor(($('.clock').clientWidth-35)/108)+1)),first=Math.max(0,Math.min(instants.length-count,hour-Math.floor(count/2)));
 const oldRange=$('.clock input');
 let stable=$('#profile-track');
 if(!stable){stable=document.createElement('div');stable.id='profile-track';stable.innerHTML='<div class="profile-dates"></div><div class="profile-ticks" aria-label="Hourly layer availability"><div class="profile-bands"></div></div>';box.before(stable);stable.querySelector('.profile-ticks').append(oldRange)}
 const captureSaved=$('#captures');if(captureSaved)captureSaved.remove();
 box.innerHTML=
  '<div class="profile-toolbar"><b>'+town[site]+'</b><button id="profile-back" aria-label="Previous hour" onclick="setTime(hour-1)">−1h</button><button id="profile-reference" onclick="setTime(instants.indexOf(forecastTimeline.anchor))">Reference</button><button id="profile-next" aria-label="Next hour" onclick="setTime(hour+1)">+1h</button><button id="profile-layout" aria-pressed="'+(profileLayout==='rows')+'" onclick="profileLayout=profileLayout===\'overlay\'?\'rows\':\'overlay\';drawProfiles()">'+(profileLayout==='overlay'?'Separate graphs':'Overlay graphs')+'</button><button id="profile-hours" aria-expanded="'+profileLens+'" onclick="profileLens=!profileLens;drawProfiles()">Hours</button></div>'+
  '<div id="profile-chart" class="'+profileLayout+'"><div class="profile-keys">'+legend+'</div><div class="profile-lines">'+(profileLayout==='overlay'?graphic(rows):rows.map(r=>'<div>'+graphic([r])+'</div>').join(''))+'</div></div>'+
  (profileLens?'<div class="profile-hours" style="--count:'+count+'">'+Array.from({length:count},(_,j)=>{const i=first+j;return '<button class="profile-pick" data-hour="'+i+'" aria-pressed="'+(hour===i)+'" onclick="setTime('+i+')">'+safe(new Intl.DateTimeFormat('en-CA',{timeZone:'America/St_Johns',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(instants[i])))+'<span>'+on.map(k=>'<i style="background:'+(profileValue(k,i)==null?'#253a48':profileColors[k])+'"></i>').join('')+'</span></button>'}).join('')+'</div>':'');
 if(stable._ticks!==ticks){stable.querySelector('.profile-bands').innerHTML=ticks;stable._ticks=ticks;}stable.querySelector('.profile-dates').innerHTML=profileDates();
 oldRange.removeAttribute('list');oldRange.oninput=()=>setTime(oldRange.value);oldRange.onpointerup=()=>{profileLens=true;drawProfiles()};
 oldRange.onkeydown=e=>{if(e.key==='PageUp'||e.key==='PageDown'){e.preventDefault();setTime(hour+(e.key==='PageUp'?24:-24))}};
 const capturesBox=captureSaved;
 if(capturesBox){box.append(capturesBox);capturesBox.querySelectorAll('.capture-row,.capture-title').forEach(e=>e.hidden=true);}
 const pending=on.filter(k=>profilePending.has(model(k)+'/'+field(k))).length;
 const failed=on.filter(k=>profileErrors.has(model(k)+'/'+field(k))).length;
 const receiptStatus=pending?' · Loading '+pending+' layers…':failed?' · '+failed+' layer loads failed':'';
 const receipts=on.map(k=>profileValue(k,hour)==null?null:profileData(k)?.frames?.[hour]?.receipt).filter(Boolean).sort((a,b)=>Date.parse(a)-Date.parse(b));
 if(capturesBox&&receipts.length){const summary=capturesBox.querySelector('summary');if(summary)summary.textContent='Captured '+stampLabel(receipts[0])+(receipts[0]===receipts.at(-1)?'':' – '+stampLabel(receipts.at(-1)))+' · '+receipts.length+' of '+on.length+' layers'+receiptStatus;}
 else if(capturesBox){const summary=capturesBox.querySelector('summary');if(summary)summary.textContent=pending?'Loading captured values…':failed?'Profile load failed · retry on interaction':'No captured values at this hour · 0 of '+on.length+' layers';}
 for(const el of box.querySelectorAll('.profile-lines,.profile-ticks'))el.onclick=e=>{if(e.target.tagName==='INPUT')return;const r=el.getBoundingClientRect();profileLens=true;setTime(Math.round((instants.length-1)*(e.clientX-r.left)/r.width))};
 if(focusPick!=null)box.querySelector('[data-hour="'+focusPick+'"]')?.focus({preventScroll:true});
 else if(focusId&&box.contains(document.getElementById(focusId)))document.getElementById(focusId).focus({preventScroll:true});
}
function profileDates(){
 const formatter=new Intl.DateTimeFormat('en-CA',{timeZone:'America/St_Johns',month:'short',day:'numeric'});
 const width=$('#profile-track .profile-ticks')?.clientWidth||0,step=width<400?4:width<750?2:1;
 const ticks=[];let last='',day=0;
 instants.forEach((t,i)=>{const d=formatter.format(new Date(t));if(d!==last){if(day++%step===0&&(i===0||i>12))ticks.push('<span style="left:'+i/(instants.length-1)*100+'%">'+safe(d)+'</span>');last=d}});
 return ticks.join('')
}

let profileResize;addEventListener('resize',()=>{clearTimeout(profileResize);profileResize=setTimeout(drawProfiles,100)});
