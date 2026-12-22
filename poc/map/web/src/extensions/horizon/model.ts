import profiles from '../../../../../../docs/experiments/21-horizon-mask/coarse-profiles.json';
import comparison from '../../../../../../docs/experiments/21-horizon-mask/coarse-comparison.json';
export interface Sample { bearing: number; altitude: number | null }
export interface Profile { site: string; latitude: number; longitude: number; terrainElevationM: number; datum: 'unknown'; samples: readonly Readonly<Sample>[] }
export function normalize(rows: readonly { A: number; H_hor: number | null }[]): readonly Readonly<Sample>[] {
  const values = new Map<number, number | null>();
  for (const r of rows) {
    if (!Number.isFinite(r.A) || r.A < -180 || r.A > 180 || r.A % 7.5 !== 0) throw Error('Invalid bearing');
    const bearing = (r.A + 180) % 360;
    const altitude = r.H_hor !== null && Number.isFinite(r.H_hor) ? r.H_hor : null;
    if (values.has(bearing) && values.get(bearing) !== altitude) throw Error('Conflicting north endpoint');
    values.set(bearing, altitude);
  }
  return Object.freeze(Array.from({ length: 48 }, (_, i) => Object.freeze({ bearing: i * 7.5, altitude: values.get(i * 7.5) ?? null })));
}
export function getProfile(site: string | null): Readonly<Profile> | null {
  const key = site === 'st-johns' ? 'stjohns' : site === 'whitbourne' ? 'whitbourne' : null;
  if (!key) return null;
  const raw = profiles[key];
  const expected = key === 'stjohns' ? [47.56, -52.71] : [47.42, -53.55];
  if (raw.latitude !== expected[0] || raw.longitude !== expected[1]) throw Error('Profile location mismatch');
  return Object.freeze({ site: site!, latitude: raw.latitude, longitude: raw.longitude,
    terrainElevationM: raw.response.inputs.location.elevation, datum: 'unknown',
    samples: normalize(raw.response.outputs.horizon_profile) });
}
export function samplePair(profile: Readonly<Profile>, bearing: number) {
  if (!Number.isFinite(bearing)) return null;
  const normalized = ((bearing % 360) + 360) % 360;
  const index = Math.floor(normalized / 7.5);
  const left = profile.samples[index], right = profile.samples[(index + 1) % 48];
  if (!left || !right || left.altitude === null || right.altitude === null) return null;
  return Object.freeze({ left, right, fraction: (normalized - left.bearing) / 7.5, clearance: 'unknown' as const });
}
export function getComparison(site: string | null, validUTC: string | null, target: string | null = null) {
  if (target !== null && target !== "jupiter") return null;
  const key = site === 'st-johns' ? 'stjohns' : site === 'whitbourne' ? 'whitbourne' : null;
  const row = comparison.rows.find(r => key === r.site && validUTC !== null && Date.parse(r.utc) === Date.parse(validUTC));
  return row ? Object.freeze({ ...row }) : null;
}
