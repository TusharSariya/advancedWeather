import "./style.css";

import type { Extension } from "../api";
import { loadReplay, type Replay } from "../replay/trace";
import type { Overrides } from "./model";
import { local } from "../timeline/model";

export type { Overrides } from "./model";
export default {
  id: "disrupt",
  version: 1,
  activate(context) {
    const params = new URLSearchParams(location.search);
    if (
      !import.meta.env.DEV ||
      params.get("offline") !== "1" ||
      params.get("lab") !== "1"
    )
      return;
    return context.panel({
      id: "disrupt",
      title: "Road and obstacle lab",
      group: "Lab",
      mount(host) {
        let compare: typeof import("./model").compare;
        const initial = (): Overrides => ({ delay: false, obstacle: "clear" });
        const root = document.createElement("section");
        root.className = "disrupt";
        root.innerHTML =
          '<h2>Road and obstacle lab</h2><p>Simulated Jupiter telescope trip; not observations or forecast skill. Separate from the exploratory map grid. Coastal member a; home St. John’s, away Whitbourne. Clear window Jan 9 22:00–22:20 America/St_Johns (01:30–01:50 UTC). Cutoff Jan 10 00:00 UTC.</p><fieldset disabled><legend>Independent synthetic overrides</legend><label><input type="checkbox"> Delay outbound drive 15 minutes</label><br><label>Local obstacle <select><option value="clear">Clear</option><option value="blocked">Full window blocked</option><option value="unknown">Unknown clearance</option></select></label><br><button type="button">Reset overrides</button></fieldset><p role="status">Loading retained evidence…</p><div data-results></div>';
        host.append(root);
        const abort = new AbortController();
        let replay: Replay;
        let overrides = initial();
        const checkbox = root.querySelector("input")!,
          select = root.querySelector("select")!,
          status = root.querySelector("[role=status]")!,
          results = root.querySelector("[data-results]")!;
        function render() {
          const result = compare(replay, overrides);
          results.replaceChildren();
          for (const [i, row] of result.after.entries()) {
            const card = document.createElement("article");
            card.dataset.option = row.id;
            card.textContent = `${row.id}: ${result.before[i].usableMinutes} → ${row.usableMinutes ?? "Unknown"} usable minutes. Clearance: ${row.clearance}. ${row.binding} Ready: ${local(row.option.ready)}. ${row.option.phases.map((p) => `${p.name} ${local(p.start)}–${local(p.end)}`).join("; ")}`;
            results.append(card);
          }
          status.textContent =
            "Computed before → after; retained evidence unchanged.";
        }
        checkbox.onchange = () => {
          overrides.delay = checkbox.checked;
          render();
        };
        select.onchange = () => {
          overrides.obstacle = select.value as Overrides["obstacle"];
          render();
        };
        root.querySelector("button")!.onclick = () => {
          overrides = initial();
          checkbox.checked = false;
          select.value = "clear";
          render();
        };
        void Promise.all([loadReplay(abort.signal), import("./model")])
          .then(([value, model]) => {
            compare = model.compare;
            if (abort.signal.aborted) return;
            replay = value;
            render();
            root.querySelector("fieldset")!.disabled = false;
          })
          .catch(() => {
            if (!abort.signal.aborted) {
              results.replaceChildren();
              status.textContent =
                "Retained evidence missing or incompatible. Comparison unavailable.";
            }
          });
        return () => {
          abort.abort();
          checkbox.onchange = null;
          select.onchange = null;
          root.querySelector("button")!.onclick = null;
          overrides = initial();
          root.remove();
        };
      },
    });
  },
} satisfies Extension;
