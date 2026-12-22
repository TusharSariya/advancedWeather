import "./style.css";
import type { Extension } from "../api";
import { loadReplay } from "./trace";
import { replayMode } from "./mode";
export default {
  id: "replay", version: 1,
  activate(context) {
    const mode = replayMode(context);
    return context.panel({ id: "replay", title: "Frozen Jupiter trip", group: "Trip", mount(host) {
      const priorPadding = host.style.padding;
      host.style.padding = "16px";
      const title = document.createElement("h2"); title.textContent = "Frozen Jupiter trip";
      const notice = document.createElement("p"); notice.textContent = "Simulated M1 evidence · independent of exploratory weather. No field observations or forecast accuracy claim.";
      const button = document.createElement("button"); button.disabled = true;
      const status = document.createElement("p"); status.setAttribute("role", "status"); status.textContent = "Loading retained trace…";
      const results = document.createElement("ul");
      host.append(title, notice, button, status, results);
      const unsubscribe = mode.subscribe(() => {
        button.textContent = mode.active ? "Exit trip mode" : "Enter trip mode";
        button.setAttribute("aria-pressed", String(mode.active));
      });
      button.onclick = () => mode.active ? mode.exit() : mode.enter();
      const abort = new AbortController();
      void loadReplay(abort.signal).then(replay => {
        if (abort.signal.aborted) return;
        button.disabled = false;
        status.textContent = "Snapshot A · Jupiter · 10-minute continuous goal. Jan 9, 2027: stipulated clear interval 22:00–22:20 NST. Cutoff Jan 10 00:00 UTC.";
        for (const option of replay.retained.trace.options) {
          const li = document.createElement("li");
          li.textContent = `${option.option}: ${option.usable_minutes ?? "unknown"} minutes · ${option.reason}`;
          results.append(li);
        }
      }).catch(() => { if (!abort.signal.aborted) status.textContent = "Retained trace unavailable. Trip mode cannot start."; });
      return () => { host.style.padding = priorPadding; abort.abort(); unsubscribe(); button.onclick = null; };
    } });
  },
} satisfies Extension;
