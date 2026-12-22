import { specs, type Field } from '../fields/client';
import type { RasterStyle } from '../cloud/raster';
export const scalarDescriptors = [
 ['temperature','Temperature','Air temperature; no universal direction of improvement'],
 ['dew_point','Dew point','Condensation temperature; interpret with air temperature'],
 ['relative_humidity','Relative humidity','Lower usually reduces condensation risk'],
 ['precipitation','Precipitation rate','Lower is better for exposed equipment'],
 ['smoke','Smoke','Absent is preferable; absence does not establish aerosol clarity'],
 ['aerosol_optical_depth','Aerosol optical depth','Dimensionless optical depth; lower is clearer'],
 ['transparency','Transparency','Synthetic raw index; higher is clearer, not success probability'],
 ['seeing','Seeing','Synthetic arcsec proxy; lower is steadier'],
] as const;
export function formatValue(field: Field, value: number | null): string {
 const [,lo,hi]=specs[field];
 if(value===null) return 'Unknown';
 if(!Number.isFinite(value)||value<lo||value>hi||(field==='smoke'&&value!==0&&value!==1)) throw Error('Invalid scalar value');
 if(field==='smoke') return value===0?'Absent':'Present';
 const unit=field==='transparency'?'synthetic index':field==='aerosol_optical_depth'?'(dimensionless)':specs[field][0];
 return `${Number(value.toFixed(2))} ${unit}`;
}
export function fieldStyle(field: Field): RasterStyle {
 const [,lo,hi]=specs[field];
 const a=lo+(hi-lo)/3,b=lo+2*(hi-lo)/3;
 return {legend: field==='smoke'?'Absent: dark blue · Present: pale · Unknown: checkerboard':`${formatValue(field,lo)} to <${formatValue(field,a)}: dark blue · <${formatValue(field,b)}: blue · through ${formatValue(field,hi)}: pale · Unknown: checkerboard`,
 color(v,c,r){
 if(v===null)return (c+r)%2?[110,110,110,220]:[40,40,40,220];
 formatValue(field,v);
 return v<a?[30,65,90,210]:v<b?[70,135,185,210]:[200,220,235,210];
 }};
}
