import { instant, type Option } from '../timeline/model';
import { assessEvidence, type EvidenceRecord } from '../evidence/model';
export type Scenario = 'assumed' | 'closed' | 'short' | 'withheld' | 'expired' | 'late' | 'sightline';
export interface AccessInput { evidence: EvidenceRecord; start: string; end: string; expires: string; closed: boolean; sightline: boolean | null }
export interface AccessResult { option: string; state: 'excluded' | 'confirmation-required' | 'assumed'; reasons: string[]; visit: { start: string; end: string } | null; failedInterval: { start: string; end: string } | null }
export function fixture(site: string, cutoff: string, validTime: string | null, scenario: Scenario): AccessInput {
  return { start: '2027-01-10T00:00:00Z', end: scenario === 'short' ? '2027-01-10T03:05:00Z' : '2027-01-10T05:00:00Z', expires: scenario === 'expired' ? '2027-01-09T23:59:00Z' : '2027-01-10T05:00:00Z', closed: scenario === 'closed', sightline: scenario === 'sightline' ? null : true,
    evidence: { sourceId: 'synthetic-access', label: 'Illustrative access interval', kind: 'simulated', value: scenario === 'closed' ? 'Closure stipulated' : 'Availability assumed', units: null, site, coverage: 'Illustrative sites only', validTime, release: '2027-01-09T23:00:00Z', receipt: scenario === 'late' ? '2027-01-10T00:01:00Z' : '2027-01-09T23:30:00Z', cutoff, method: 'Synthetic interval compared with complete sandbox visit', limitations: 'No real access, sightline or permission verified.', missingReason: scenario === 'withheld' ? 'Access evidence withheld' : null } };
}
export function evaluateAccess(option: Option, input: AccessInput): AccessResult {
  const setup = option.phases.find(p => p.name === 'setup');
  const arrival = option.phases.find(p => p.name === 'travel')?.end ?? setup?.start ?? option.ready;
  const end = option.phases.find(p => p.name === 'pack-up')?.end;
  const result: AccessResult = { option: option.id, state: 'confirmation-required', reasons: [], visit: end ? { start: arrival, end } : null, failedInterval: null };
  if (!end) { result.reasons.push('VISIT_INFEASIBLE'); return result; }
  if (!['st-johns', 'whitbourne'].includes(option.site) || input.evidence.site !== option.site) result.reasons.push('UNSUPPORTED_SITE');
  if (assessEvidence(input.evidence).value === null) result.reasons.push('EVIDENCE_UNAVAILABLE');
  try {
    if (instant(input.expires) <= instant(input.evidence.cutoff)) result.reasons.push('EVIDENCE_EXPIRED');
    if (instant(input.end) < instant(input.start)) result.reasons.push('INVALID_INTERVAL');
    if (result.reasons.length) return result;
    const a = instant(arrival), b = instant(end), x = instant(input.start), y = instant(input.end);
    if (input.closed && x < b && y > a) { result.state = 'excluded'; result.reasons.push('CONFIRMED_SYNTHETIC_CLOSURE'); result.failedInterval = { start: new Date(Math.max(a,x)).toISOString(), end: new Date(Math.min(b,y)).toISOString() }; return result; }
    if (x > a || y < b || input.closed) { result.reasons.push('INCOMPLETE_VISIT_COVERAGE'); result.failedInterval = x > a ? { start: arrival, end: input.start } : { start: input.end, end }; }
    if (input.sightline !== true) result.reasons.push('SIGHTLINE_UNKNOWN');
    if (!result.reasons.length) { result.state = 'assumed'; result.reasons.push('SIMULATED_AVAILABILITY_ONLY'); }
  } catch { result.reasons.push('INVALID_TIME'); }
  return result;
}
