import { BASELINE, calculate, type Inputs } from './model';
const stores = new WeakMap<HTMLElement, ReturnType<typeof createStore>>();
function createStore() {
  let inputs = { ...BASELINE };
  const listeners = new Set<() => void>();
  return {
    get inputs() { return { ...inputs }; },
    get options() { return calculate(inputs); },
    set(next: Inputs) { calculate(next); inputs = { ...next }; listeners.forEach(fn => fn()); },
    reset() { this.set({ ...BASELINE }); },
    subscribe(fn: () => void) { listeners.add(fn); fn(); return () => { listeners.delete(fn); }; },
  };
}
/** Shared per application; sandbox values never mutate the retained M1 trace. */
export function timelineState(app: HTMLElement) { let state=stores.get(app); if(!state) { state=createStore(); stores.set(app,state); } return state; }
