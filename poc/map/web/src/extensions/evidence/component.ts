import { disclosure, statusRow, textElement } from '../kit/primitives';
import { assessEvidence, type EvidenceRecord } from './model';
import './evidence.css';
const time = (value: string | null) => value && Number.isFinite(Date.parse(value))
  ? `${new Date(value).toLocaleString('en-CA', { timeZone: 'America/St_Johns' })} America/St_Johns (${value})` : 'Unknown';
export function evidenceCard(record: EvidenceRecord): HTMLElement {
  const result = assessEvidence(record);
  const card = textElement('article', '', 'evidence-card');
  const hasOrigin = Boolean(record.sourceId?.trim() && record.method?.trim() && record.coverage?.trim() && record.value !== null && !record.missingReason);
  card.append(textElement('p', `Source kind: ${hasOrigin ? record.kind === 'verified' ? 'verified metadata' : record.kind : 'unknown'}`));
  card.append(textElement('p', `Frozen-decision eligibility: ${result.value === null ? 'unknown or excluded' : 'eligible'}`));
  card.append(statusRow(result.state, record.label, result.value === null ? null : `${result.value}${record.units ? ` ${record.units}` : ''}`));
  if (result.reason) card.append(textElement('p', result.reason, 'kit-warning'));
  const list = document.createElement('dl');
  if (record.value !== null && result.value === null && !record.missingReason) {
    list.append(textElement('dt', `Raw ${record.kind} source reading (excluded from frozen decision)`),
      textElement('dd', `${record.value}${record.units ? ` ${record.units}` : ''}`));
  }
  const fields = { Source: record.sourceId, Site: record.site, Coverage: record.coverage, 'Valid time': time(record.validTime), Release: time(record.release), 'Actual receipt': time(record.receipt), Cutoff: time(record.cutoff), Method: record.method, Limitations: record.limitations, 'Missing reason': result.reason };
  for (const [label, value] of Object.entries(fields)) list.append(textElement('dt', label), textElement('dd', value ?? 'Unknown'));
  if (result.sourceAgeMinutes !== null) list.append(textElement('dt', 'Source age at cutoff'), textElement('dd', `${result.sourceAgeMinutes} minutes since release`));
  card.append(disclosure(`${record.label}: origin and limits`, list));
  return card;
}
