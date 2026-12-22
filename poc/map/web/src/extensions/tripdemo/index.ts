import type { Extension } from "../api";
import { registerTripReceiver } from "../sitedemo";
import { replayMode } from "../replay/mode";
import { BASELINE } from "../timeline/model";
import { loadReplay } from "../replay/trace";
import { timelineState } from "../timeline/state";
import { local } from "../timeline/model";
import { computeTrip } from "./model";
import type { Counterfactual } from "../outcomes/model";
import type { Scenario } from "../access/model";
import "./style.css";
export { computeTrip } from "./model";
export default {
  id: "tripdemo",
  version: 1,
  activate(context) {
    const mode = replayMode(context),
      state = timelineState(context.app);
    const unregister = registerTripReceiver((handoff) => {
      if (
        handoff.version !== 1 ||
        handoff.origin !== "st-johns" ||
        handoff.destination !== "whitbourne"
      )
        throw Error("Unsupported trip");
      state.reset();
      context.openPanel("tripdemo");
    });
    const unpanel = context.panel({
      id: "tripdemo",
      title: "Complete trip walkthrough",
      group: "Trip",
      mount(host) {
        const root = document.createElement("section");
        root.className = "tripdemo";
        root.innerHTML = `<h2 tabindex="-1">Complete Jupiter trip walkthrough</h2><p>Simulated M1 evidence, not observations or calibrated odds. Telescope goal: 10 continuous minutes. Visual detection, photography and resolved detail are separate outcomes and are not evaluated here. Independent of the map weather grid.</p><p>Jan 9, 2027 · clear interval 22:00–22:20 America/St_Johns (Jan 10 01:30–01:50 UTC). Cutoff 00:00 UTC. Travel 75 minutes each way; setup 15; pack-up 10.</p><label>Scenario <select disabled><option value="baseline">Baseline</option><option value="home-cloudy">Cloudy home</option><option value="deadline">Return by 23:25</option><option value="delay">Delay 15 minutes</option><option value="unknown">Unknown access</option><option value="clearance">Missing local clearance</option><option value="unobserved">Missing away evidence</option></select></label><button type="button" data-reset>Reset trip</button><button type="button" data-return>Return to map</button><p role="status">Loading retained replay…</p><div data-results></div>`;
        host.append(root);
        const abort = new AbortController(),
          select = root.querySelector("select")!,
          status = root.querySelector("[role=status]")!,
          results = root.querySelector("[data-results]")!;
        let loaded = false;
        const render = () => {
          results.replaceChildren();
          if (!loaded || !mode.active) {
            select.disabled = true;
            return;
          }
          select.disabled = false;
          status.textContent =
            "Retained snapshot A · computed sandbox trace. " +
            (select.value === "baseline"
              ? "Tie: driving adds zero minutes; leave later misses the continuous goal."
              : select.value === "home-cloudy"
                ? "Reversal: home loses the clear gap; leaving now gains 20 minutes."
                : "Changed simulated constraints; inspect each option below.");
          const scenario = select.value;
          const rows = computeTrip(
            state.inputs,
            (scenario === "home-cloudy" || scenario === "unobserved"
              ? scenario
              : "baseline") as Counterfactual,
            (scenario === "unknown"
              ? "withheld"
              : scenario === "clearance"
                ? "sightline"
                : "assumed") as Scenario,
          );
          for (const row of rows) {
            const card = document.createElement("article");
            card.dataset.option = row.id;
            const title = document.createElement("h3");
            title.textContent = (
              {
                home: "Stay home",
                "leave-now": "Leave now",
                "leave-later": "Leave later",
              } as Record<string, string>
            )[row.id];
            const summary = document.createElement("p");
            summary.textContent = `${row.usableMinutes ?? "Unknown"} usable minutes · ${row.extraMinutes ?? "Unknown"} extra minutes · ${row.success === null ? "Unknown outcome; no ranking" : row.success ? "Goal fits" : "Goal missed"} · ${row.access.state}. ${row.binding} ${row.access.state === "confirmation-required" ? "Confirm access and local clearance before considering this destination." : row.access.state === "excluded" ? "Destination excluded by access constraints." : "Access assumed for this simulation only."}`;
            const trace = document.createElement("p");
            trace.textContent =
              `Ready ${local(row.option.ready)}; latest observing end ${local(row.option.latestEnd)}. ` +
              row.option.phases
                .map((p) => `${p.name}: ${local(p.start)}–${local(p.end)}`)
                .join(" · ");
            card.append(title, summary, trace);
            if (row.journey) {
              const route = document.createElement("p");
              route.textContent = `St. John’s → synthetic waypoint → Whitbourne → St. John’s. Waypoint ${row.journey.passageUTC}: ${row.journey.condition}. Release ${row.journey.sample?.releaseUTC ?? "unknown"}; available ${row.journey.sample?.availableUTC ?? "unknown"}.`;
              card.append(route);
            }
            results.append(card);
          }
        };
        select.onchange = () => {
          state.reset();
          if (select.value === "delay")
            state.set({ ...state.inputs, delay: 15 });
          if (select.value === "deadline")
            state.set({ ...state.inputs, deadline: "2027-01-10T02:55:00Z" });
          render();
        };
        root.querySelector<HTMLButtonElement>("[data-reset]")!.onclick = () => {
          select.value = "baseline";
          state.reset();
          render();
        };
        root.querySelector<HTMLButtonElement>("[data-return]")!.onclick =
          () => {
            mode.exit();
            context.openPanel("sitedemo");
            queueMicrotask(() =>
              context.app
                .querySelector<HTMLButtonElement>(
                  ".sitedemo-panel button[type=submit]",
                )
                ?.focus(),
            );
          };
        const off = state.subscribe(render),
          offMode = mode.subscribe(() => {
            render();
            if (loaded && !mode.active) {
              state.reset();
              status.textContent = "Trip closed. No comparison displayed.";
            }
          });
        void loadReplay(abort.signal)
          .then((replay) => {
            if (abort.signal.aborted) return;
            const trace = replay.retained.trace;
            if (
              replay.target !== "jupiter" ||
              replay.site_aliases["st-johns"] !== "stjohns" ||
              replay.site_aliases.whitbourne !== "whitbourne" ||
              replay.success_rule.continuous_minutes !== 10 ||
              Date.parse(trace.decision_utc) !==
                Date.parse("2027-01-10T00:00:00Z") ||
              trace.forecast_selection.selected !== "A"
            )
              throw Error("Incompatible replay");
            const baseline = computeTrip(BASELINE);
            for (const [i, id] of ["home", "now", "later"].entries()) {
              const retained = trace.options.find((o) => o.option === id);
              if (
                !retained ||
                retained.usable_minutes !== baseline[i].usableMinutes ||
                retained.success !== baseline[i].success
              )
                throw Error("Baseline differs from retained trace");
            }
            loaded = true;
            state.reset();
            mode.enter();
            render();
            root.querySelector<HTMLElement>("h2")!.focus();
          })
          .catch(() => {
            if (!abort.signal.aborted) {
              loaded = false;
              results.replaceChildren();
              status.textContent =
                "Retained evidence missing or invalid. No comparison available.";
            }
          });
        return () => {
          abort.abort();
          off();
          offMode();
          mode.exit();
          state.reset();
          root.remove();
          queueMicrotask(() =>
            context.app
              .querySelector<HTMLSelectElement>('[aria-label="Explorer panel"]')
              ?.focus(),
          );
        };
      },
    });
    return () => {
      unregister();
      unpanel();
    };
  },
} satisfies Extension;
