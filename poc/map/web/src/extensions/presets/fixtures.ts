// @ts-ignore Node strip-types tests require the source extension; Vite also resolves it.
import { CUTOFF, FIELDS, type Preset, type Field } from './replay.ts';
/** Seed is stable scenario metadata; no random or wall-time inputs are used. */
export function preset(name: Field, seed = 296): Preset {
  if (!FIELDS.includes(name)) throw Error('Unknown preset');
  return {
    version: 1, name, mode: ['delay','blocked'].includes(name) ? 'trip' : 'weather', baseScene: 'synthetic-m2', seed, cutoff: CUTOFF, reset: 'initial',
    events: [0,1].map(i => ({
      id: `${name}-${i}`, at: `2027-01-10T0${i}:00:00.000Z`,
      release: CUTOFF, available: name === 'receipt' && i === 1 ? '2027-01-10T00:10:00.000Z' : CUTOFF,
      valid: '2027-01-10T01:30:00.000Z', scenario: 'coastal',
      member: name === 'conflict' && i === 1 ? 'b' : 'a', site: 'st-johns',
      field: name, value: name === 'front' ? i : name === 'delay' ? 15 * i : i === 0,
      expected: name === 'front' ? i : name === 'delay' ? 15 * i : i === 0,
    })),
  };
}
