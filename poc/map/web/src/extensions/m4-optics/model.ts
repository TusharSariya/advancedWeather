export const sources = [
  {id:'astronomy', name:'Canadian RDPS astronomy', fields:'Seeing index; sky transparency index', level:'Entire atmosphere (EAtm)', unit:'Provider index (dimensionless; scale not yet qualified)', status:'Raw retained evidence available on explicit inspection; category semantics unqualified', note:'Operational 10 km product documented in June 2025. Legacy 35 km alpha is not a current feed. Seeing describes turbulence; cloud alone cannot infer telescope sharpness.'},
  {id:'cams', name:'CAMS composition', fields:'Aerosol optical depth by wavelength and species', level:'Atmospheric column; wavelength required', unit:'Dimensionless optical depth', status:'Blocked: licence and authenticated acquisition not qualified', note:'Aerosol optical depth is not a calibrated observing probability or a seeing index.'},
  {id:'firework', name:'ECCC FireWork', fields:'PM2.5 concentration / smoke contribution', level:'Surface or column only when explicitly encoded', unit:'Must match field and vertical support; unverified', status:'Blocked: current official documentation marks dataset retired', note:'Surface particulate concentration cannot establish column transparency. No replacement feed adopted.'},
];
export type Sample = {level:string; unit:string; value:number; initialized:string; released:string; received:string; valid:string; quality:string};
export function qualify(s:Sample | null, cutoff:string, valid:string, expectedLevel:string, expectedUnit:string):string {
 if (!s) return 'missing';
 const times = [s.initialized,s.released,s.received,s.valid,cutoff,valid].map(Date.parse);
 if (times.some(t=>!Number.isFinite(t)) || !Number.isFinite(s.value)) return 'malformed';
 if (!expectedLevel || !s.level || s.level !== expectedLevel || s.level === 'unknown') return 'unknown or mismatched level';
 if (!expectedUnit || s.unit !== expectedUnit) return 'unit mismatch';
 if (s.quality !== 'verified') return 'unqualified quality';
 if (times[0]>times[1] || times[1]>times[2] || times[2]>times[4]) return 'unavailable at cutoff';
 if (times[4]-times[0]>24*3600*1000) return 'stale';
 if (times[3]!==times[5]) return 'validity mismatch';
 return 'qualified';
}
