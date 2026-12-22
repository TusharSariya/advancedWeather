export interface EvidenceRecord {
  sourceId: string | null;
  label: string;
  kind: 'simulated' | 'computed' | 'verified' | 'unknown';
  value: string | number | null;
  units: string | null;
  site: string | null;
  coverage: string | null;
  validTime: string | null;
  release: string | null;
  receipt: string | null;
  cutoff: string;
  method: string | null;
  limitations: string;
  missingReason: string | null;
}
const instant = (s: string | null) => s && /Z$|[+-]\d\d:\d\d$/.test(s) && Number.isFinite(Date.parse(s)) ? Date.parse(s) : null;
export function assessEvidence(record: EvidenceRecord) {
  const cutoff = instant(record.cutoff), receipt = instant(record.receipt), release = instant(record.release);
  let reason = record.missingReason;
  if (cutoff === null) reason = 'Invalid decision cutoff';
  else if (receipt === null) reason ||= 'Actual historical receipt unknown';
  else if (receipt > cutoff) reason = 'Received after frozen decision cutoff';
  else if (release !== null && release > receipt) reason = 'Release follows actual receipt';
  else if (!record.sourceId?.trim() || !record.method?.trim() || !record.coverage?.trim()) reason = 'Missing provenance';
  else if (record.value === null || (typeof record.value === 'number' && !Number.isFinite(record.value))) reason ||= 'Value unknown';
  else if (record.kind === 'unknown') reason ||= 'Evidence unknown';
  const accepted = !reason;
  return { state: accepted ? record.kind : 'unknown' as const, value: accepted ? record.value : null, reason,
    sourceAgeMinutes: accepted && release !== null && cutoff !== null ? (cutoff - release) / 60000 : null };
}
export function exampleEvidence(site: string | null, validTime: string | null, cutoff: string): EvidenceRecord[] {
  const supported = site === 'st-johns' || site === 'whitbourne';
  const base = { site, validTime, cutoff, release: '2027-01-09T23:00:00Z', receipt: '2027-01-09T23:30:00Z', coverage: 'Illustrative St John’s and Whitbourne only', limitations: 'Local fixture; no field validation.', missingReason: !supported ? 'Selected site unsupported' : !validTime ? 'Active valid time unavailable' : null };
  return [
    { ...base, label: 'Synthetic fog', kind: 'simulated', sourceId: 'local-fog-fixture', value: 20, units: '% raw synthetic score', method: 'Invented constant for disclosure demonstration' },
    { ...base, label: 'Jupiter angle', kind: 'computed', sourceId: 'local-angle-fixture', value: 90 - 55, units: 'degrees', method: '90° minus synthetic zenith distance 55°; not an ephemeris' },
    { ...base, label: 'Verified file metadata', kind: 'verified', sourceId: 'evidence/model.ts', value: '4 example records', units: null, method: 'Local example array length checked by test', limitations: 'Verification is of this local file structure only; no site conditions, provider coverage or forecast skill verified.' },
    { ...base, label: 'Site access', kind: 'unknown', sourceId: null, value: null, units: null, release: null, receipt: null, method: null, missingReason: 'Real access and local clearance unknown' },
  ];
}
