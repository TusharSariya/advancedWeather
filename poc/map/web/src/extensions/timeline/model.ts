export const START = '2027-01-10T00:00:00Z';
export interface Inputs { departure: string; laterDeparture: string; setup: number; delay: number; deadline: string }
export const BASELINE: Readonly<Inputs> = Object.freeze({ departure: START, laterDeparture: '2027-01-10T00:15:00Z', setup: 15, delay: 0, deadline: '2027-01-10T04:30:00Z' });
export interface Phase { name: string; start: string; end: string }
export interface Option { id: string; site: string; ready: string; latestEnd: string; usableMinutes: number; continuousMinutes: number; success: boolean; reasons: string[]; phases: Phase[] }
export function instant(value: string): number {
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(value) || !Number.isFinite(Date.parse(value)) || new Date(value).toISOString().replace('.000','') !== value) throw Error('Use an unambiguous UTC date: YYYY-MM-DDTHH:mm:ssZ');
  return Date.parse(value);
}
const iso = (n: number) => new Date(n).toISOString().replace('.000','');
export function calculate(input: Inputs, clear: string[][] = [['2027-01-10T01:30:00Z','2027-01-10T01:50:00Z']]): Option[] {
  for (const n of [input.setup,input.delay]) if (!Number.isFinite(n) || n < 0 || n > 1440) throw Error('Durations must be between 0 and 1440 minutes');
  const start = instant(START), deadline = instant(input.deadline);
  if (deadline <= start) throw Error('Return deadline must follow the reference evening start');
  const intervals = clear.map(([a,b]) => { const x=instant(a), y=instant(b); if(y<x) throw Error('Clear interval ends before it starts'); return [x,y]; }).sort((a,b)=>a[0]-b[0]);
  const merged: number[][]=[];
  for(const pair of intervals) { const last=merged.at(-1); if(last && pair[0]<=last[1]) last[1]=Math.max(last[1],pair[1]); else merged.push([...pair]); }
  return [['home','st-johns',START],['leave-now','whitbourne',input.departure],['leave-later','whitbourne',input.laterDeparture]].map(([id,site,departure])=>{
    const depart=instant(departure); if(depart<start) throw Error('Departure precedes the reference evening');
    const travel=id==='home'?0:75, outbound=travel+(travel?input.delay:0);
    const ready=depart+(outbound+input.setup)*60000, latest=deadline-(travel+10)*60000;
    const usable=merged.map(([a,b])=>Math.max(0,Math.min(b,latest)-Math.max(a,ready))/60000);
    const continuous=Math.max(0,...usable), total=usable.reduce((a,b)=>a+b,0);
    const reasons=ready>latest?['Setup cannot finish before pack-up and return must begin.']:continuous<10?['No continuous ten-minute clear interval fits before the return deadline.']:['Continuous ten-minute goal fits the stipulated clear interval.'];
    const phases: Phase[]=[];
    const add=(name:string,a:number,b:number)=>{if(b>a)phases.push({name,start:iso(a),end:iso(b)});};
    add('waiting',start,depart); add('travel',depart,depart+outbound*60000); add('setup',depart+outbound*60000,ready);
    if(ready<=latest) { add('observing opportunity',ready,latest); add('pack-up',latest,latest+600000); add('return',latest+600000,deadline); }
    return {id,site,ready:iso(ready),latestEnd:iso(latest),usableMinutes:total,continuousMinutes:continuous,success:continuous>=10,reasons,phases};
  });
}
export function local(value: string) { return new Intl.DateTimeFormat('en-CA',{timeZone:'America/St_Johns',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(value)); }
