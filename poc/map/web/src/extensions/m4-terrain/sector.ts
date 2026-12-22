// Spherical display rays. Distance conveys direction only, never terrain coverage.
export function destination(lat:number,lon:number,bearing:number,distance=10000):[number,number]{
 if(![lat,lon,bearing,distance].every(Number.isFinite)||Math.abs(lat)>90||Math.abs(lon)>180||distance<0)throw Error('Invalid ray');
 const rad=Math.PI/180,p=lat*rad,l=lon*rad,b=bearing*rad,d=distance/6371008.8;
 const q=Math.asin(Math.sin(p)*Math.cos(d)+Math.cos(p)*Math.sin(d)*Math.cos(b));
 const r=l+Math.atan2(Math.sin(b)*Math.sin(d)*Math.cos(p),Math.cos(d)-Math.sin(p)*Math.sin(q));
 return [((r/rad+540)%360)-180,q/rad];
}
export function sector(lat:number,lon:number,bearing:number){
 const az=((bearing%360)+360)%360,left=Math.floor(az/7.5)*7.5;
 return {left,right:(left+7.5)%360,rays:[left,az,left+7.5].map(b=>[[lon,lat],destination(lat,lon,b)])};
}
