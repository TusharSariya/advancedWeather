export interface Sector {
  id: string;
  kind: 'building' | 'vegetation' | 'light';
  start: number | null;
  end: number | null;
  height: number | null;
  provenance: string;
}
export const sectors: readonly Sector[] = Object.freeze([
  { id: 'building', kind: 'building', start: 70, end: 100, height: 12, provenance: 'Synthetic angular building experiment; no surveyed structure' },
  { id: 'vegetation', kind: 'vegetation', start: null, end: null, height: 15, provenance: 'Synthetic canopy with unknown extent' },
  { id: 'light', kind: 'light', start: 70, end: 120, height: null, provenance: 'Synthetic directional glare; no measured radiance' },
]);
function bearing(value: number | null): value is number {
  return value !== null && Number.isFinite(value) && value >= 0 && value < 360;
}
export function evaluateSector(sector: Sector, azimuth: number | null, altitude: number | null) {
  let inside: boolean | null = null;
  if (bearing(azimuth) && bearing(sector.start) && bearing(sector.end)) {
    inside = sector.start <= sector.end ? azimuth >= sector.start && azimuth <= sector.end : azimuth >= sector.start || azimuth <= sector.end;
  }
  const geometry = sector.kind === 'light' ? 'not-applicable' : inside === false ? 'outside-sector' : inside === null || altitude === null || !Number.isFinite(altitude) || altitude < -90 || altitude > 90 || sector.height === null || !Number.isFinite(sector.height) || sector.height < 0 || sector.height > 90 ? 'unknown' : altitude <= sector.height ? 'blocked' : 'above-obstacle';
  return { id: sector.id, geometry, glare: sector.kind !== 'light' ? 'not-applicable' : inside === null ? 'unknown' : inside ? 'warning' : 'outside-sector', actualClearance: 'unknown' as const };
}
export function evaluateSectors(azimuth: number | null, altitude: number | null, enabled: readonly string[], input: readonly Sector[] = sectors) {
  return input.filter(s => enabled.includes(s.id)).map(s => evaluateSector(s, azimuth, altitude));
}
