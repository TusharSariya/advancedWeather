import { validateEnvelope, type Selection } from '../api';
import type { SiteDetails } from '../details/adapter';
import { utcForFrame, sites } from '../profiles/model';
import type { Pin } from '../pins/store';
export interface Comparison { selection: Readonly<Selection>; sites: {pin: Pin; details: SiteDetails | null}[] }
export async function loadComparison(selection: Readonly<Selection>, pins: readonly Pin[], signal: AbortSignal, adapter?: import('../api').Adapter<SiteDetails>): Promise<Comparison> {
  adapter ??= (await import('../details/adapter')).createDetailsAdapter();
  const reader = adapter;
  const sites = await Promise.all(pins.map(async pin => {
    const key = {...selection, site: pin.id};
    try { return {pin, details: validateEnvelope(await reader.load(key, signal), key)}; }
    catch (error) { if (signal.aborted) throw error; return {pin, details: null}; }
  }));
  return {selection: {...selection}, sites};
}
export function cloudAt(d: SiteDetails | null, frame: number): number | null {
  const p = d?.profile, point = p?.series[frame];
  const cell = d?.key.site ? sites[d.key.site as keyof typeof sites] : null;
  const scenario = d?.key.scenario === 'coastal-band-01' ? 'A' : d?.key.scenario;
  if (!d || d.key.scene !== 'newfoundland-evening-v1' || d.key.source === 'retained-m1' ||
      !cell || !p || p.evidence !== 'simulated' || p.scenario !== scenario ||
      p.cell[0] !== cell[0] || p.cell[1] !== cell[1] || !point ||
      point.c !== cell[0] || point.r !== cell[1] || point.level_m_agl !== 0) return null;
  return point && point.scenario === p?.scenario && point.frame === frame && Date.parse(point.valid_utc) === Date.parse(utcForFrame(frame)) && point.simulated && point.validity.cloud_total ? point.values.cloud_total : null;
}
export function difference(a: SiteDetails | null, b: SiteDetails | null, frame: number): number | null {
  if (!a || !b || ['scenario','source','scene','validUTC','cutoff','target'].some(k => a.key[k as keyof Selection] !== b.key[k as keyof Selection]) || a.profile?.evidence !== b.profile?.evidence) return null;
  const x = cloudAt(a,frame), y = cloudAt(b,frame);
  return x === null || y === null ? null : x-y;
}
