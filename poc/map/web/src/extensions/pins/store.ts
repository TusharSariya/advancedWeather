export interface Pin {
  readonly id: string;
  readonly name: string;
  readonly coordinates: readonly [number, number];
  readonly coverage: 'illustrative' | 'outside';
}
export const examples: readonly Pin[] = [
  { id: 'st-johns', name: 'St. John’s', coordinates: [-52.71, 47.56], coverage: 'illustrative' },
  { id: 'whitbourne', name: 'Whitbourne', coordinates: [-53.55, 47.42], coverage: 'illustrative' },
  { id: 'unsupported', name: 'Unsupported test point', coordinates: [0, 0], coverage: 'outside' },
];
export interface PinSnapshot { readonly pins: readonly Pin[]; readonly active: Pin | null }
export function createPinStore() {
  let pins: Pin[] = [], active: string | null = null, sequence = 0;
  const ids = new Map<string, string>();
  const listeners = new Set<(state: PinSnapshot) => void>();
  const snapshot = (): PinSnapshot => Object.freeze({ pins: Object.freeze([...pins]), active: pins.find(p => p.id === active) ?? null });
  const publish = () => { const state = snapshot(); listeners.forEach(fn => fn(state)); };
  return {
    snapshot,
    subscribe(fn: (state: PinSnapshot) => void) { listeners.add(fn); fn(snapshot()); return () => { listeners.delete(fn); }; },
    add(coordinates: readonly [number, number]) {
      const [lon, lat] = coordinates;
      if (!Number.isFinite(lon) || !Number.isFinite(lat) || Math.abs(lon) > 180 || Math.abs(lat) > 90) throw Error('Invalid coordinates');
      const example = examples.find(p => p.coordinates[0] === lon && p.coordinates[1] === lat);
      const key = `${lon},${lat}`;
      const id = example?.id ?? ids.get(key) ?? `pin-${++sequence}`;
      ids.set(key, id);
      if (!pins.some(p => p.id === id)) pins.push(Object.freeze({ id, name: example?.name ?? `Map point ${id}`, coordinates: Object.freeze([lon, lat]) as readonly [number, number], coverage: example?.coverage ?? 'outside' }));
      if (active !== id) { active = id; publish(); } return id;
    },
    select(id: string | null) {
      if (id !== null && !pins.some(p => p.id === id)) return false;
      if (active !== id) { active = id; publish(); }
      return true;
    },
    remove(id: string) { const index = pins.findIndex(p => p.id === id); if (index < 0) return; pins = pins.filter(p => p.id !== id); if (active === id) active = pins[Math.min(index, pins.length - 1)]?.id ?? null; publish(); },
    clear() { pins = []; active = null; ids.clear(); publish(); },
  };
}
export const sessionPins = createPinStore();
