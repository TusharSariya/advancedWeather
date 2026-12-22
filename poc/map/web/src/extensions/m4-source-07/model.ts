// Shared in-flight local read. Every later read rechecks server retention.
let pending:Promise<any>|undefined;
let requested:{utc:string;field:string}|undefined;
export function selectScan(utc:string,field:string){requested={utc,field};}
export function takeScan(){const value=requested;requested=undefined;return value;}
export function readEvidence():Promise<any>{
 if(!pending)pending=fetch('/api/extensions/v1/m4_satellite/evidence').then(async r=>{if(!r.ok)throw Error('Unavailable');return r.json();}).finally(()=>{pending=undefined;});
 return pending;
}

export function validCenter(product:any):boolean{
 const site=product?.site,center=product?.grid_5x5?.[2]?.[2];
 return site?.dqf===0&&center?.dqf===0&&Number.isFinite(site?.value)&&site.value===center?.value
  &&Array.isArray(site?.lat_lon)&&site.lat_lon.length===2&&site.lat_lon.every((v:number,i:number)=>Number.isFinite(v)&&v===center?.lat_lon?.[i]);
}
export function correctionEligible(product:any,comparison:any):boolean{
 const apparent=comparison?.shifts?.find((s:any)=>s.height_m===0)?.cloud_subpoint;
 return ['CMI','ACM'].includes(product?.field)&&validCenter(product)&&Array.isArray(apparent)
  &&apparent.length===2&&apparent.every((v:number,i:number)=>Number.isFinite(v)&&Math.abs(v-product.site.lat_lon[i])<1e-8);
}
export function requestedIndex(products:any[],request:{utc:string;field:string}|undefined):number{
 if(!request)return 0;
 const index=products.findIndex(p=>p.metadata.time_coverage_start===request.utc&&p.field===request.field);
 if(index<0)throw Error('Requested scan unavailable');
 return index;
}
