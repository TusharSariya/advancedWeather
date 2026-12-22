import { validateEnvelope, type Adapter } from '../api';
import { cellForCoordinate, FieldsClient, frameForUTC } from '../fields/client';
import { createTargetAdapter } from '../targets/catalogue';
import type { EvidenceRecord } from './model';

/** Local source readings. Historical receipt is never inferred from today's fetch. */
export function createEvidenceAdapter(): Adapter<EvidenceRecord[]> {
  const fields = new FieldsClient();
  const targets = createTargetAdapter();
  return { id: 'evidence', async load(selection, signal) {
    const common = {
      site: selection.site, validTime: selection.validUTC, cutoff: selection.cutoff,
      release: null, receipt: null, units: null,
      limitations: 'Actual historical receipt unknown; excluded from frozen decisions.',
      missingReason: null,
    };
    const records: EvidenceRecord[] = [
      { ...common, label: 'Synthetic fog', kind: 'simulated', sourceId: 'local-fields-v2', value: null, coverage: 'Nearest surface grid cell', method: 'Fields v2 categorical fog flag' },
      { ...common, label: 'Target angle', kind: 'computed', sourceId: 'NASA/JPL Horizons retained samples (#18)', value: null, coverage: 'Exact retained site/time samples only', method: 'Topocentric AIRLESS altitude; true-north azimuth' },
      { ...common, label: 'Verified file metadata', kind: 'verified', sourceId: 'local-fields-v2/catalogue', value: null, coverage: 'Local catalogue metadata only', method: 'Check version 2 and simulated marker', limitations: 'Local metadata check only; not site conditions or source skill.' },
      { ...common, label: 'Site access', kind: 'unknown', sourceId: null, value: null, coverage: null, method: null, missingReason: 'Real access and local clearance unknown' },
    ];
    const coordinates = selection.site === 'st-johns' ? [-52.71, 47.56] : selection.site === 'whitbourne' ? [-53.55, 47.42] : null;
    const scenario = selection.scenario === 'coastal-band-01' ? 'A' : selection.scenario;
    const unavailable = scenario !== 'A' && scenario !== 'B' ? 'Selected scenario unsupported' : !coordinates ? 'Selected site unsupported' : !selection.validUTC ? 'Active valid time unavailable' : null;
    if (unavailable) {
      for (const r of records.slice(0, 3)) r.missingReason = unavailable;
    } else {
      await Promise.all([
        (async () => {
          try {
            const [c, r] = cellForCoordinate(coordinates![0], coordinates![1])!;
            const frame = frameForUTC(selection.validUTC!);
            const point = await fields.point(scenario === 'B' ? 'B' : 'A', frame, c, r, 0, signal);
            records[0].value = point.values.fog === null ? null : point.values.fog === 1 ? 'Present (1)' : 'Absent (0)';
            records[0].coverage = `Scenario ${point.scenario}, frame ${frame}, cell ${c},${r}, surface`;
            if (point.values.fog === null) records[0].missingReason = 'Fog unavailable in selected grid cell';
          } catch { records[0].missingReason = 'Local fog data request failed'; }
        })(),
        (async () => {
          try {
            const result = validateEnvelope(await targets.load(selection, signal), selection);
            if (result.status === 'unavailable') records[1].missingReason = result.reason;
            else {
              records[1].kind = result.record.evidence;
              records[1].sourceId = result.record.evidence === 'computed' ? `NASA/JPL Horizons ${result.record.sourceVersion}` : result.record.provenance;
              records[1].value = `${result.record.altitudeDeg.toFixed(2)}° AIRLESS altitude; ${result.record.azimuthDeg.toFixed(2)}° azimuth`;
            }
          } catch { records[1].missingReason = 'Local target data request failed'; }
        })(),
        (async () => {
          try {
            const catalogue = await fields.catalogue(signal);
            if (catalogue.version !== 2 || catalogue.simulated !== true) throw Error('Invalid catalogue');
            records[2].value = 'Version 2; simulated fields';
          } catch { records[2].missingReason = 'Local catalogue unavailable or invalid'; }
        })(),
      ]);
    }
    return { version: 1, selection: { ...selection }, data: records };
  } };
}
