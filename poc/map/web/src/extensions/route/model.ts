import { calculate, instant, type Inputs, type Option } from '../timeline/model';
export interface Sample { scenario: string; passageUTC: string; condition: 'dry' | 'fog'; releaseUTC: string; availableUTC: string }
export const samples: readonly Sample[] = Object.freeze([
  { scenario: 'baseline', passageUTC: '2027-01-10T00:30:00Z', condition: 'dry', releaseUTC: '2027-01-09T23:00:00Z', availableUTC: '2027-01-09T23:05:00Z' },
  { scenario: 'baseline', passageUTC: '2027-01-10T00:45:00Z', condition: 'fog', releaseUTC: '2027-01-09T23:00:00Z', availableUTC: '2027-01-09T23:05:00Z' },
]);
export interface Journey { option: Option; passageUTC: string; condition: 'dry' | 'fog' | 'unknown'; sample?: Sample }
/** Exact scenario/time lookup. No interpolation or grid fallback. */
export function journeyTrace(inputs: Inputs, scenario: string, cutoff: string, evidence: readonly Sample[] = samples): Journey[] {
  const cutoffTime = instant(cutoff);
  return calculate(inputs).filter(option => option.id !== 'home').map(option => {
    const departure = option.phases.find(phase => phase.name === 'travel')!.start;
    const passageUTC = new Date(instant(departure) + 30 * 60000).toISOString().replace('.000', '');
    const sample = evidence.find(row => row.scenario === scenario && row.passageUTC === passageUTC && instant(row.releaseUTC) <= cutoffTime && instant(row.availableUTC) <= cutoffTime);
    return { option, passageUTC, condition: sample?.condition ?? 'unknown', sample };
  });
}
