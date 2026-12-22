export type Run={status:string;readiness?:string;receipt:string;initialization:string;sentinelCreated?:string;revision:string;expires:number;times:string[];members:number[]};
export function reason(r:Run,start:number,end:number,cutoff:number,now=Date.now()){
 if(![start,end,cutoff,now].every(Number.isFinite)||end<=start)return 'Choose an end after the start and a valid decision time.';
 if(r.status!=='available'||r.readiness!=='complete')return 'Readiness is unknown or incomplete.';
 if(!Number.isFinite(r.expires)||r.expires*1000<=now)return 'Retained evidence expired.';
 if(!r.revision||!Number.isFinite(Date.parse(r.receipt))||Date.parse(r.receipt)>cutoff||Date.parse(r.initialization)>cutoff)return 'Run arrived after the frozen decision.';
 if(!Number.isFinite(Date.parse(r.initialization))||r.members.length!==64||r.members.some((v,i)=>v!==i))return 'Member identity is incomplete.';
 const times=r.times.map(Date.parse);
 if(times.length<2||times.some((t,i)=>!Number.isFinite(t)||(i>0&&t-times[i-1]!==3600000))||times[0]>start||times.at(-1)!<end)return 'Retained hours do not cover the entire window.';
 return null;
}
