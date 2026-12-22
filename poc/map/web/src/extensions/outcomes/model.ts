import { calculate, instant, type Inputs } from '../timeline/model';
import type { Replay } from '../replay/trace';
export type Counterfactual = 'baseline' | 'home-cloudy' | 'unobserved';
/** Synthetic computed comparison; null never means failure. */
export function explain(inputs: Inputs, scenario: Counterfactual = 'baseline') {
  const options = calculate(inputs);
  const home = scenario === 'home-cloudy' ? 0 : options[0].usableMinutes;
  return options.map(option => {
    const unknown = scenario === 'unobserved' && option.id !== 'home';
    const usable = unknown ? null : option.id === 'home' ? home : option.usableMinutes;
    const binding = unknown ? 'Alternative unobserved; outcome unknown.' :
      scenario === 'home-cloudy' && option.id === 'home' ? 'Home loses the entire stipulated clear gap.' :
      instant(option.ready) > instant(option.latestEnd) ? 'Setup conflicts with pack-up and return.' :
      instant(option.latestEnd) < instant('2027-01-10T01:50:00Z') ? 'Return deadline limits observing.' :
      instant(option.ready) > instant('2027-01-10T01:30:00Z') ? 'Travel and setup miss the beginning of the clear gap.' : 'The stipulated clear interval ends after 20 minutes.';
    return { id: option.id, usableMinutes: usable, extraMinutes: usable === null ? null : usable - home,
      travelMinutes: option.id === 'home' ? 0 : 150 + inputs.delay,
      success: unknown ? null : option.id === 'home' && scenario === 'home-cloudy' ? false : option.success, binding };
  });
}
export function pairedCounts(replay: Replay) {
  const scoring = replay.retained.trace.scoring as { independent_of_ensemble?: boolean; scenarios?: {home:string;away:string;weight:string}[] };
  if (!scoring?.independent_of_ensemble || !Array.isArray(scoring.scenarios)) throw Error('Independent paired evidence unavailable');
  const counts = { both: 0, rescues: 0, losses: 0, neither: 0, unknown: 0, total: 0 };
  for (const row of scoring.scenarios) {
    const weight = Number(row.weight);
    if (!Number.isFinite(weight) || weight < 0) throw Error('Invalid scenario weight');
    const key = row.home === '1' ? row.away === '1' ? 'both' : row.away === '0' ? 'losses' : 'unknown' : row.home === '0' ? row.away === '1' ? 'rescues' : row.away === '0' ? 'neither' : 'unknown' : 'unknown';
    counts[key] += weight; counts.total += weight;
  }
  return counts;
}
