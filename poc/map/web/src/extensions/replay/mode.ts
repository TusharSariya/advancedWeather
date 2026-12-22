import type { ExtensionContext, Selection } from "../api";
import { REPLAY_SCENE } from "./trace";
const modes = new WeakMap<HTMLElement, ReturnType<typeof createMode>>();
/** Shared mode lifetime survives panel changes. Entry is UI state, not a trace edit. */
export function replayMode(context: ExtensionContext) {
  let mode = modes.get(context.app);
  if (!mode) { mode = createMode(context); modes.set(context.app, mode); }
  return mode;
}
function createMode(context: ExtensionContext) {
  let saved: Readonly<Selection> | undefined;
  let frame = 6;
  let playing = false;
  const badge = document.createElement("button");
  badge.className = "replay-mode-exit"; badge.hidden = true;
  badge.textContent = "M1 trip mode · Exit"; badge.onclick = exit;
  context.app.append(badge);
  const nodes = new Map<HTMLElement, boolean | "until-found">();
  const listeners = new Set<() => void>();
  function exit() {
    if (!saved) return;
    const prior = saved; saved = undefined;
    badge.hidden = true;
    delete context.app.dataset.replayMode;
    nodes.forEach((hidden, node) => { node.hidden = hidden; }); nodes.clear();
    context.select(prior);
    context.app.dispatchEvent(new CustomEvent("mapstate"));
    context.controls.clock.seek(frame);
    if (playing) context.controls.clock.play();
    listeners.forEach(fn => fn());
  }
  const detach = () => { if (saved) context.controls.clock.setRenderer(null); };
  context.app.addEventListener("mapstate", detach);
  context.onCleanup(() => { context.app.removeEventListener("mapstate", detach); exit(); badge.remove(); });
  return {
    get active() { return !!saved; },
    enter() {
      if (saved) return;
      saved = context.getSelection();
      frame = context.controls.clock.state.requestedIndex;
      playing = context.controls.clock.state.playing;
      context.controls.clock.pause();
      context.controls.clock.setRenderer(null);
      for (const selector of ["#timeline", "#readout", "#layer-controls"]) {
        const node = context.app.querySelector<HTMLElement>(selector);
        if (node) { nodes.set(node, node.hidden); node.hidden = true; }
      }
      badge.hidden = false;
      context.app.dataset.replayMode = "active";
      context.select({ scene: REPLAY_SCENE, source: "retained-m1", scenario: "baseline", target: "jupiter", cutoff: "2027-01-10T00:00:00Z", validUTC: null });
      listeners.forEach(fn => fn());
    },
    exit,
    subscribe(fn: () => void) { listeners.add(fn); fn(); return () => { listeners.delete(fn); }; },
  };
}
