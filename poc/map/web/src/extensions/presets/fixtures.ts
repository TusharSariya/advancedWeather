// @ts-ignore Node strip-types tests require the source extension; Vite also resolves it.
import { CUTOFF, FIELDS, type Preset, type Field } from './replay.ts';
/** Seed is stable scenario metadata; no random or wall-time inputs are used. */
export function preset(name: Field, seed = 296): Preset {
  if (!FIELDS.includes(name)) throw Error('Unknown preset');
  return {
    version: 1, name, baseScene: 'synthetic-m2', seed, cutoff: CUTOFF, reset: 'initial',
    events: [0,1].map(i => ({
      id: `${name}-${i}`, at: `2027-01-10T0${i}:00:00.000Z`,
      release: CUTOFF, available: name === 'receipt' && i === 1 ? '2027-01-10T00:30:00.000Z' : CUTOFF,
      valid: '2027-01-10T01:30:00.000Z', scenario: i === 0 ? 'coastal' : 'inland',
      member: i === 0 ? 'a' : 'b', site: i === 0 ? 'st-johns' : 'whitbourne',
      field: name, value: name === 'front' || name === 'delay' ? 30 * (i+1) : i === 0,
      expected: name === 'front' || name === 'delay' ? 30 * (i+1) : i === 0,
    })),
  };
}
