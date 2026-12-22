export type Band = 'Day' | 'Civil twilight' | 'Nautical twilight' | 'Astronomical twilight' | 'Astronomical night';
export function twilight(altitude: number | null): Band | null {
  if (altitude === null || !Number.isFinite(altitude) || Math.abs(altitude) > 90) return null;
  return altitude >= 0 ? 'Day' : altitude >= -6 ? 'Civil twilight' : altitude >= -12 ? 'Nautical twilight' : altitude >= -18 ? 'Astronomical twilight' : 'Astronomical night';
}
export function horizon(altitude: number | null): string {
  if (altitude === null || !Number.isFinite(altitude) || Math.abs(altitude) > 90) return 'Unknown';
  return altitude > 0 ? 'Above horizon' : altitude === 0 ? 'On horizon' : 'Below horizon';
}
export interface LightSample {
  validUTC: string;
  solarAltitudeDeg: number | null;
  lunarAltitudeDeg: number | null;
  solarAzimuthDeg: number;
  lunarAzimuthDeg: number;
  illuminatedFraction: number;
  evidence: 'simulated';
  releaseUTC: null;
  availableUTC: null;
}
export const syntheticTrack: readonly LightSample[] = Array.from({ length: 10 }, (_, i) => ({
  validUTC: new Date(Date.UTC(2027, 0, 10, 0, i * 30)).toISOString(),
  solarAltitudeDeg: -9 - i * 10 / 3, lunarAltitudeDeg: -5 + i * 2,
  solarAzimuthDeg: 270 + i * 3, lunarAzimuthDeg: 80 + i * 4,
  illuminatedFraction: .75, evidence: 'simulated', releaseUTC: null, availableUTC: null,
}));
export function lightAt(site: string | null, validUTC: string | null): LightSample | null {
  if (!['st-johns', 'whitbourne'].includes(site ?? '') || !validUTC) return null;
  return syntheticTrack.find(row => Date.parse(row.validUTC) === Date.parse(validUTC)) ?? null;
}
export function lightSummary(sample: LightSample): string {
  return `${twilight(sample.solarAltitudeDeg) ?? 'Solar altitude unknown; twilight unknown'} · Moon ${Math.round(sample.illuminatedFraction * 100)}% illuminated · ${horizon(sample.lunarAltitudeDeg)}`;
}
