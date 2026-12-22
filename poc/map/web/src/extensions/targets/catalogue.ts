import type { Adapter } from '../api';
import { createTrackAdapter, type TargetRecord } from '../track';

const sites = ['st-johns', 'whitbourne'] as const;
export const catalogue = [
  { id: 'jupiter', name: 'Jupiter', type: 'planet', evidence: 'computed', provenance: 'NASA/JPL Horizons retained AIRLESS samples (#18)', sites },
  { id: 'saturn-demo', name: 'Saturn', type: 'planet', evidence: 'simulated', provenance: 'Invented catalogue demonstration v1', sites },
  { id: 'sirius-demo', name: 'Sirius', type: 'star', evidence: 'simulated', provenance: 'Invented catalogue demonstration v1', sites },
  { id: 'm31-demo', name: 'Andromeda Galaxy', type: 'deep-sky', evidence: 'simulated', provenance: 'Invented catalogue demonstration v1', sites },
  { id: 'jupiter-demo', name: 'Jupiter', type: 'planet', evidence: 'simulated', provenance: 'Duplicate-name invented demonstration v1', sites },
] as const;
export interface SyntheticRecord {
  site: string; target: string; validUTC: string;
  azimuthDeg: number; altitudeDeg: number;
  evidence: 'simulated'; provenance: string;
  convention: 'true-north-clockwise;topocentric;AIRLESS';
  releaseUTC: null; availableUTC: null;
}
export type CatalogueRecord = TargetRecord | SyntheticRecord;
export type CatalogueResult =
  | { status: 'ready'; reason: null; record: CatalogueRecord }
  | { status: 'unavailable'; reason: string; record: null };
export function filterTargets(query: string, type: string) {
  const q = query.trim().toLowerCase();
  return catalogue.filter(t => (type === 'all' || t.type === type) && `${t.name} ${t.id}`.toLowerCase().includes(q));
}
/** Exact 30-minute demo samples only. Synthetic coordinates never enter the computed adapter. */
export function createTargetAdapter(fetcher: typeof fetch = fetch): Adapter<CatalogueResult> {
  const computed = createTrackAdapter(fetcher);
  return { id: 'targets', async load(selection, signal) {
    const target = catalogue.find(t => t.id === (selection.target ?? 'jupiter'));
    const unavailable = (reason: string) => ({ version: 1 as const, selection: { ...selection }, data: { status: 'unavailable' as const, reason, record: null } });
    if (!target) return unavailable('Unknown target ID');
    if (!target.sites.some(site => site === selection.site)) return unavailable('No sample for this location');
    if (!selection.validUTC) return unavailable('Select a valid time');
    if (target.evidence === 'computed') return computed.load(selection, signal);
    const frame = (Date.parse(selection.validUTC) - Date.parse('2027-01-10T00:00:00Z')) / 1800000;
    if (!Number.isInteger(frame) || frame < 0 || frame > 9) return unavailable('No exact synthetic sample at this valid time');
    const index = catalogue.indexOf(target);
    return { version: 1, selection: { ...selection }, data: { status: 'ready', reason: null, record: {
      site: selection.site!, target: target.id, validUTC: selection.validUTC,
      azimuthDeg: (35 + index * 55 + frame * 9) % 360, altitudeDeg: 15 + index * 5 + frame * 2,
      evidence: 'simulated', provenance: target.provenance,
      convention: 'true-north-clockwise;topocentric;AIRLESS', releaseUTC: null, availableUTC: null,
    } } };
  } };
}
