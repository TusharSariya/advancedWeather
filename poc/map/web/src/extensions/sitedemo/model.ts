import type { Selection } from '../api';
import type { Pin } from '../pins/store';
export interface TripHandoff {
  version: 1;
  origin: 'st-johns';
  destination: 'whitbourne';
  context: Pick<Selection, 'scene' | 'scenario' | 'source' | 'target' | 'cutoff' | 'validUTC'>;
  resets: readonly ['trip assumptions', 'trip results'];
}
export type TripReceiver = (handoff: TripHandoff) => void;
export function prepareHandoff(origin: string, destination: string, pins: readonly Pin[], selection: Readonly<Selection>): TripHandoff {
  if (!pins.some(p => p.id === origin) || !pins.some(p => p.id === destination)) throw Error('Add both selected pins before continuing.');
  if (origin === destination) throw Error('Origin and destination must differ.');
  if (origin !== 'st-johns' || destination !== 'whitbourne') throw Error('Only St. John’s to Whitbourne is supported by the illustrative trip.');
  if (!selection.validUTC) throw Error('Choose a valid map time before continuing.');
  const { scene, scenario, source, target, cutoff, validUTC } = selection;
  return { version: 1, origin, destination, context: { scene, scenario, source, target, cutoff, validUTC }, resets: ['trip assumptions', 'trip results'] };
}
