// Shared in-flight local read. Every later read rechecks server retention.
let pending:Promise<any>|undefined;
let requested:{utc:string;field:string}|undefined;
export function selectScan(utc:string,field:string){requested={utc,field};}
export function takeScan(){const value=requested;requested=undefined;return value;}
export function readEvidence():Promise<any>{
 if(!pending)pending=fetch('/api/extensions/v1/m4_satellite/evidence').then(async r=>{if(!r.ok)throw Error('Unavailable');return r.json();}).finally(()=>{pending=undefined;});
 return pending;
}
