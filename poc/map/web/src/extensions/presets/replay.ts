/** Synthetic replay only. No network, wall-clock timers, or observations. */
export const CUTOFF = '2027-01-10T00:00:00.000Z';
export const END = '2027-01-10T04:30:00.000Z';
export const FIELDS = ['fog', 'front', 'conflict', 'delay', 'blocked', 'receipt', 'outage'] as const;
export type Field = typeof FIELDS[number];
export interface Event {
  id: string; at: string; release: string; available: string; valid: string;
  scenario: 'coastal' | 'inland'; member: 'a' | 'b';
  site: 'st-johns' | 'whitbourne'; field: Field; value: boolean | number;
  expected: boolean | number;
}
export interface Preset {
  version: 1; name: Field; mode: 'weather' | 'trip'; baseScene: 'synthetic-m2'; seed: number;
  cutoff: typeof CUTOFF; reset: 'initial'; events: Event[];
}
const fail = (): never => { throw Error('Unsupported synthetic preset'); };
function object(value: unknown, keys: string[]): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return fail();
  const obj = value as Record<string, unknown>;
  if (Object.getPrototypeOf(obj) !== Object.prototype ||
      Object.keys(obj).length !== keys.length || keys.some(k => !Object.hasOwn(obj, k))) return fail();
  return obj;
}
function utc(value: unknown): number {
  if (typeof value !== 'string' || !/^2027-01-\d\dT\d\d:\d\d:\d\d\.000Z$/.test(value)) return fail();
  const ms = Date.parse(value);
  if (!Number.isFinite(ms) || new Date(ms).toISOString() !== value) return fail();
  return ms;
}
/** Validates everything before a detached copy is returned. Unknown keys are rejected. */
export function validatePreset(input: unknown): Preset {
  const p = object(input, ['version','name','mode','baseScene','seed','cutoff','reset','events']);
  if (p.mode !== (['delay','blocked'].includes(p.name as string) ? 'trip' : 'weather') || p.version !== 1 || !FIELDS.includes(p.name as Field) || p.baseScene !== 'synthetic-m2' ||
      !Number.isSafeInteger(p.seed) || Number(p.seed) < 0 || Number(p.seed) > 4294967295 ||
      p.cutoff !== CUTOFF || p.reset !== 'initial' || !Array.isArray(p.events) || p.events.length > 1000) return fail();
  let previous = -Infinity;
  const ids = new Set(), writes = new Set();
  for (const raw of p.events) {
    const e = object(raw, ['id','at','release','available','valid','scenario','member','site','field','value','expected']);
    const at = utc(e.at), release = utc(e.release), available = utc(e.available), valid = utc(e.valid);
    if (at < previous || at < utc(CUTOFF) || at > utc(END) || release > available || available > at ||
        valid < utc(CUTOFF) || valid > utc(END) || typeof e.id !== 'string' || !/^[a-z0-9-]{1,48}$/.test(e.id) || ids.has(e.id) ||
        typeof e.scenario !== 'string' || !['coastal','inland'].includes(e.scenario) || typeof e.member !== 'string' || !['a','b'].includes(e.member) ||
        typeof e.site !== 'string' || !['st-johns','whitbourne'].includes(e.site) || e.field !== p.name || !FIELDS.includes(e.field as Field)) return fail();
    const numeric = e.field === 'delay' || e.field === 'front';
    if (numeric ? typeof e.value !== 'number' || !Number.isFinite(e.value) || e.value < 0 || e.value > 10000 : typeof e.value !== 'boolean') return fail();
    if (e.expected !== e.value) return fail();
    const key = JSON.stringify([e.at,e.scenario,e.member,e.site,e.valid,e.field]);
    if (writes.has(key)) return fail();
    writes.add(key); ids.add(e.id); previous = at;
  }
  return JSON.parse(JSON.stringify(p)) as Preset;
}
export interface Snapshot { now: string; cutoff: string; seed: number; applied: string[]; state: Record<string, boolean | number> }
/** Canonical semantic fingerprint, deliberately not a cryptographic digest. */
export function stateHash(snapshot: Snapshot): string {
  return JSON.stringify({...snapshot, state: Object.fromEntries(Object.entries(snapshot.state).sort(([a],[b]) => a.localeCompare(b)))});
}
export class Replay {
  private preset: Preset;
  private current: Snapshot;
  constructor(input: unknown, options: { mode: 'development' | 'test' | 'production'; enabled: boolean }) {
    if (!options.enabled || !['development','test'].includes(options.mode)) throw Error('Replay requires explicit development/test opt in');
    this.preset = validatePreset(input);
    this.current = this.initial();
  }
  private initial(): Snapshot { return {now:CUTOFF,cutoff:CUTOFF,seed:this.preset.seed,applied:[],state:{}}; }
  snapshot(): Snapshot { return structuredClone(this.current); }
  reset(): Snapshot { this.current = this.initial(); return this.snapshot(); }
  step(): Snapshot {
    const next = this.preset.events[this.current.applied.length];
    return next ? this.advanceTo(next.at) : this.snapshot();
  }
  advanceTo(time: string): Snapshot {
    const ms = utc(time);
    if (ms < utc(this.current.now) || ms > utc(END)) throw Error('Clock must advance within the reference evening');
    for (const e of this.preset.events.slice(this.current.applied.length)) {
      if (utc(e.at) > ms) break;
      // Actual receipt and release must both precede the immutable historical cutoff.
      if (utc(e.available) <= utc(CUTOFF) && utc(e.release) <= utc(CUTOFF)) {
        this.current.state[JSON.stringify([e.scenario,e.member,e.site,e.valid,e.field])] = e.value;
      }
      this.current.applied.push(e.id);
    }
    this.current.now = time;
    return this.snapshot();
  }
}
