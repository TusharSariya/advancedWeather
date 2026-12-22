type Bounds=[number,number,number,number];
export type Cell={sourceCode?:number|null;elevationM:number|null;mask:'valid'|'void'|'outside';row:number|null;col:number|null;bounds:Bounds|null;nativeBounds?:Bounds|null;geometry?:{type:'Polygon';coordinates:number[][][]}|null};
export type Evidence={site:string;bearing:number;source:string;edition:string|null;receipt:string;expires:number;digest:string;attribution:string;limitations:string;resolutionMetres:30|1;crs:string;datum:string;units:'m';coverage:Bounds;center:Cell;ray:(Cell&{distanceM:number})[];sourceRequests:0};
const finite=(n:unknown):n is number=>typeof n==='number'&&Number.isFinite(n);
const bounds=(b:unknown):b is Bounds=>Array.isArray(b)&&b.length===4&&b.every(finite)&&b[0]<b[2]&&b[1]<b[3];
const geographic=(b:unknown)=>bounds(b)&&b[0]>=-180&&b[2]<=180&&b[1]>=-90&&b[3]<=90;
const geometry=(g:Cell['geometry'])=>!g||(g.type==='Polygon'&&Array.isArray(g.coordinates)&&g.coordinates.length===1&&g.coordinates[0].length===5&&g.coordinates[0].every(p=>Array.isArray(p)&&p.length===2&&p.every(finite)&&p[0]>=-180&&p[0]<=180&&p[1]>=-90&&p[1]<=90)&&g.coordinates[0][0].every((v,i)=>v===g.coordinates[0][4][i]));
const cell=(c:Cell)=>c&&geometry(c.geometry)&&(!c.nativeBounds||bounds(c.nativeBounds))&&(c.mask==='outside'?c.elevationM===null&&(c.bounds===null||geographic(c.bounds))&&(c.row===null||Number.isInteger(c.row))&&(c.col===null||Number.isInteger(c.col)):geographic(c.bounds)&&Number.isInteger(c.row)&&Number.isInteger(c.col)&&(c.mask==='valid'?finite(c.elevationM):c.mask==='void'&&c.elevationM===null));
export function qualified(value:unknown,site:string,bearing:number,resolution:30|1=30):Evidence{
 const r=value as Evidence;
 if(!r||r.site!==site||r.bearing!==bearing%360||r.resolutionMetres!==resolution||r.units!=='m'||r.sourceRequests!==0||!finite(r.expires)||r.expires*1000<=Date.now()||!Number.isFinite(Date.parse(r.receipt))||!geographic(r.coverage)||!cell(r.center)||!Array.isArray(r.ray)||!r.ray.length||r.ray.length>1000||!r.ray.every((p,i)=>cell(p)&&finite(p.distanceM)&&p.distanceM>=0&&(i===0||p.distanceM>r.ray[i-1].distanceM))||![r.source,r.crs,r.datum,r.digest,r.attribution,r.limitations].every(s=>typeof s==='string'&&s.trim().length>0)||!(r.edition===null||typeof r.edition==='string'))throw Error('Unqualified MRDEM record');
 return r;
}
