import { LatestRequest, type Adapter, type Selection } from '../api';
export const presets = ['healthy', 'timeout', 'missing', 'expired', 'out-of-order', 'recovery'] as const;
export type Preset = typeof presets[number];
export const revisions = Object.freeze([
  Object.freeze({id:'earlier', run:'2027-01-09T18:00:00Z', release:'2027-01-09T22:00:00Z', receipt:'2027-01-09T23:00:00Z', valid:'2027-01-10T01:30:00Z'}),
  Object.freeze({id:'replacement', run:'2027-01-09T21:00:00Z', release:'2027-01-09T23:50:00Z', receipt:'2027-01-10T00:10:00Z', valid:'2027-01-10T01:30:00Z'}),
]);
export function decision(cutoff: string) {
  if (!Number.isFinite(Date.parse(cutoff))) throw Error('Invalid cutoff');
  const excluded = revisions.filter(r => Date.parse(r.receipt)>Date.parse(cutoff)).map(r => Object.freeze({id:r.id, reason:'Actual receipt after cutoff'}));
  return Object.freeze({cutoff, selected:revisions.filter(r => Date.parse(r.receipt)<=Date.parse(cutoff)).at(-1)?.id ?? null, excluded:Object.freeze(excluded)});
}
/** Virtual delay queue: never sleeps and never replaces the wrapped validator. */
export class ScriptedTransport<T> implements Adapter<T> {
  id = 'faults';
  preset: Preset = 'healthy';
  private pending: Array<() => void> = [];
  private generation = 0;
  private local: Adapter<T>;
  constructor(local: Adapter<T>) { this.local = local; }
  async load(selection: Readonly<Selection>, signal: AbortSignal) {
    const preset = this.preset;
    const generation = this.generation;
    if (preset === 'timeout' || preset === 'missing' || preset === 'expired') throw Error(`Simulated ${preset}`);
    const response = await this.local.load(selection, signal);
    if (preset === 'out-of-order' && generation === this.generation && !signal.aborted) await new Promise<void>(resolve => this.pending.push(resolve));
    return response;
  }
  flush() { this.pending.splice(0).reverse().forEach(resolve => resolve()); }
  reset() { this.generation++; this.preset = 'healthy'; this.flush(); }
}
export class FaultSession<T> {
  readonly transport: ScriptedTransport<T>;
  private latest = new LatestRequest();
  requested: string | null = null;
  displayed: string | null = null;
  trace: Readonly<{requested:string; result:string}>[] = [];
  private epoch = 0;
  private resetGeneration = 0;
  private clear: () => void;
  private show: (data:T) => void;
  constructor(adapter: Adapter<T>, clear: () => void, show: (data:T) => void) {
    this.clear = clear; this.show = show;
    this.transport = new ScriptedTransport(adapter);
  }
  async request(selection: Selection) {
    const epoch = ++this.epoch;
    const resetGeneration = this.resetGeneration;
    const id = `${selection.scene}/${selection.scenario}/${selection.validUTC}/${selection.generation}`;
    this.requested = id; this.displayed = null; this.clear();
    try {
      const committed = await this.latest.load(this.transport, selection, data => { this.show(data); this.displayed = id; });
      if (resetGeneration !== this.resetGeneration) return;
      this.trace.push(Object.freeze({requested:id,result:committed ? 'displayed' : 'obsolete response excluded'}));
    } catch (error) {
      if (epoch === this.epoch) this.trace.push(Object.freeze({requested:id,result:String(error)}));
    }
  }
  reset() { this.resetGeneration++; this.epoch++; this.latest.dispose(); this.transport.reset(); this.requested = this.displayed = null; this.trace = []; this.clear(); }
}
