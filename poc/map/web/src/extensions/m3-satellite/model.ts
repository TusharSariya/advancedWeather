export const scans = [
 {id:'earlier', start:'2026-12-23T01:19:00Z', end:'2026-12-23T01:20:00Z', receipt:'2026-12-23T01:24:00Z'},
 {id:'delayed', start:'2026-12-23T01:24:00Z', end:'2026-12-23T01:25:00Z', receipt:'2026-12-23T01:33:00Z'},
];
export const cutoff = '2026-12-23T01:30:00Z'; // 22:00 Newfoundland
export function selectScan(time: string, available = scans) {
 const eligible = available.filter(s => Date.parse(s.end) <= Date.parse(time) && Date.parse(s.receipt) <= Date.parse(time)).sort((a,b)=>Date.parse(b.end)-Date.parse(a.end));
 const scan = eligible[0];
 if (!scan) return {scan:null, reason:'No scan completely received by decision cutoff', age:null};
 const age = (Date.parse(time)-Date.parse(scan.end))/60000;
 return age > 15 ? {scan:null, reason:'Observation expired: older than 15 minutes',age} : {scan, reason:'Eligible synthetic scan',age};
}
export function local(time:string) { return new Intl.DateTimeFormat('en-CA',{timeZone:'America/St_Johns',dateStyle:'medium',timeStyle:'short'}).format(new Date(time))+' America/St_Johns'; }
