import { validateEnvelope, type Adapter, type Selection } from '../api';
import { examples, sessionPins, type Pin } from '../pins/store';
import { createEvidenceAdapter } from '../evidence/adapter';
import type { EvidenceRecord } from '../evidence/model';
import { loadProfile, type ProfileEvidence } from '../profiles/model';
import { skySelection } from '../skydemo/model';
import { createTargetAdapter, type CatalogueResult } from '../targets/catalogue';
import { terrainEvidence } from '../terraindemo/model';
export interface SiteDetails {
  key: Readonly<Selection>;
  pin: Pin | null;
  profile: ProfileEvidence | null;
  evidence: EvidenceRecord[];
  sky: ReturnType<typeof skySelection>;
  target: CatalogueResult;
  terrain: ReturnType<typeof terrainEvidence>;
  access: 'unknown';
  errors: string[];
}
/** One identity envelope for comparison consumers; never substitutes a nearby site/time. */
export function createDetailsAdapter(): Adapter<SiteDetails> {
  const evidence = createEvidenceAdapter(), targets = createTargetAdapter();
  return { id: 'details', async load(selection, signal) {
    const key = { ...selection };
    const pin = sessionPins.snapshot().pins.find(p => p.id === key.site) ?? examples.find(p => p.id === key.site) ?? null;
    const errors: string[] = [];
    const supported = pin?.coverage === 'illustrative' && key.scene === 'newfoundland-evening-v1' && key.source !== 'retained-m1';
    const safe = supported ? key : { ...key, site: null };
    const [records, profile, target] = await Promise.all([
      evidence.load(safe, signal).then(e => validateEnvelope(e, safe)),
      loadProfile(safe, signal).catch(() => { errors.push('Profile request failed'); return null; }),
      targets.load(safe, signal).then(e => validateEnvelope(e, safe)).catch((): CatalogueResult => ({ status: 'unavailable', reason: 'Target request failed', record: null })),
    ]);
    return { version: 1, selection: key, data: {
      key, pin, profile, evidence: records.map(r => ({ ...r, site: key.site })),
      sky: skySelection(key), target,
      terrain: terrainEvidence(supported ? key.site : null, target.status === 'ready' ? key.validUTC : null, 1, false, ['building', 'vegetation', 'light'], key.target),
      access: 'unknown', errors,
    }};
  }};
}
