export function productMatches(p:any,start:string):boolean {
 try {
 const date=new Date(start),year=date.getUTCFullYear();
 const day=Math.floor((date.getTime()-Date.UTC(year,0,1))/86400000)+1;
 const pad=(v:number,n=2)=>String(v).padStart(n,'0');
 const stamp=String(year)+pad(day,3)+pad(date.getUTCHours())+pad(date.getUTCMinutes())+pad(date.getUTCSeconds())+Math.floor(date.getUTCMilliseconds()/100);
 const product=({CMI:'CMIPF-M6C13',ACM:'ACMF-M6',HT:'ACHAF-M6'} as Record<string,string>)[p.field];
 const url=new URL(p.source),file=url.pathname.split('/').pop()!;
 return Boolean(product)&&url.origin==='https://storage.googleapis.com'&&url.pathname.startsWith('/gcp-public-data-goes-19/ABI-L2-'+product.split('-')[0]+'/')
 &&file.startsWith('OR_ABI-L2-'+product+'_G19_s'+stamp+'_e')&&/^[0-9]+$/.test(url.searchParams.get('generation')||'')
 &&/^[a-f0-9]{64}$/.test(p.sha256)&&Number.isFinite(Date.parse(p.receipt))&&Number.isFinite(Date.parse(p.metadata.date_created))
 &&p.metadata.platform_ID==='G19'&&p.metadata.time_coverage_start===start&&Date.parse(p.metadata.time_coverage_end)>date.getTime()
 &&Date.parse(p.metadata.date_created)>=Date.parse(p.metadata.time_coverage_end)&&Date.parse(p.receipt)>=Date.parse(p.metadata.date_created)
 &&p.grid_5x5?.flat().length===25&&Boolean(p.quality?.flag_meanings);
 }catch{return false;}
}
