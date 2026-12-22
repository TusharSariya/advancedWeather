import type { Extension } from "../api";
import { panel, textElement as el, evidenceBadge } from "../kit/primitives";
import { specs, type Field } from "../fields/client";
import {
  loadProfile,
  localTime,
  utcForFrame,
  linePath,
  type ProfileEvidence,
} from "./model";
import "./profiles.css";
export { loadProfile, localTime, utcForFrame, linePath } from "./model";
export type { ProfileEvidence } from "./model";
export default {
  id: "profiles",
  version: 1,
  activate(context) {
    return context.panel({
      id: "profiles",
      title: "Time & altitude",
      group: "Weather",
      mount(host) {
        const root = panel(
          "Time & altitude",
          "Exploratory fields at one nearest grid cell. All heights above ground; gaps mean unavailable.",
        );
        root.classList.add("profiles");
        root.append(
          evidenceBadge("simulated"),
          el(
            "p",
            "Release and actual availability unknown. These are simulated inputs, not observations or replay evidence.",
          ),
        );
        const site = el("select", "");
        site.setAttribute("aria-label", "Profile site");
        for (const [value, label] of [
          ["", "Select a site"],
          ["st-johns", "St. John’s (illustrative)"],
          ["whitbourne", "Whitbourne (illustrative)"],
        ])
          site.add(new Option(label, value));
        site.onchange = () => context.select({ site: site.value || null });
        const field = el("select", "");
        field.setAttribute("aria-label", "Profile field");
        for (const key of Object.keys(specs) as Field[])
          field.add(
            new Option(`${key.replaceAll("_", " ")} (${specs[key][0]})`, key),
          );
        field.value = "cloud_total";
        const status = el("p", "");
        status.setAttribute("role", "status");
        const output = el("div", "");
        root.append(site, field, status, output);
        host.append(root);
        let controller: AbortController | undefined;
        let data: ProfileEvidence | null = null;
        function render() {
          output.replaceChildren();
          if (!data) return;
          const d = data;
          const key = field.value as Field;
          const unit = specs[key][0];
          const chart = (values: (number | null)[], vertical = false) => {
            const svg = document.createElementNS(
              "http://www.w3.org/2000/svg",
              "svg",
            );
            svg.setAttribute("viewBox", "0 0 300 160");
            svg.setAttribute("role", "img");
            svg.setAttribute(
              "aria-label",
              `${vertical ? "Altitude" : "Time"} profile of ${key}; exact values and gaps in the following table`,
            );
            const x = (i: number) =>
              vertical
                ? 20 +
                  (((values[i] ?? 0) - specs[key][1]) /
                    (specs[key][2] - specs[key][1])) *
                    260
                : 20 + (i * 260) / 18;
            const y = (v: number, i: number) =>
              vertical
                ? 140 - (d.levels[i].height / 1500) * 120
                : 140 -
                  ((v - specs[key][1]) / (specs[key][2] - specs[key][1])) * 120;
            const path = document.createElementNS(svg.namespaceURI, "path");
            path.setAttribute("d", linePath(values, x, y));
            svg.append(path);
            values.forEach((v, i) => {
              if (v === null) return;
              const dot = document.createElementNS(svg.namespaceURI, "circle");
              dot.setAttribute("cx", String(x(i)));
              dot.setAttribute("cy", String(y(v, i)));
              dot.setAttribute("r", !vertical && i === d.frame ? "5" : "2");
              svg.append(dot);
            });
            return svg;
          };
          function table(title: string, headers: string[]) {
            const wrap = el("div", "", "profiles-table");
            wrap.tabIndex = 0;
            wrap.setAttribute("role", "region");
            wrap.setAttribute("aria-label", title);
            const t = el("table", "");
            t.append(el("caption", title));
            const head = el("thead", "");
            const tr = el("tr", "");
            headers.forEach((h) => {
              const th = el("th", h);
              th.scope = "col";
              tr.append(th);
            });
            head.append(tr);
            const body = el("tbody", "");
            t.append(head, body);
            wrap.append(t);
            output.append(wrap);
            return body;
          }
          output.append(
            el(
              "p",
              `Cell ${d.cell.join(", ")} · scenario ${d.scenario} · selected ${localTime(utcForFrame(d.frame))} NST`,
            ),
            el("h3", `Surface time series · ${unit}`),
            el(
              "p",
              `Horizontal: Jan 9 20:30–Jan 10 01:00 NST. Vertical: ${specs[key][1]}–${specs[key][2]} ${unit}. Larger dot marks the selected time.`,
            ),
            chart(d.series.map((p) => p?.values[key] ?? null)),
          );
          const body = table("Surface samples · America/St_Johns", [
            "Select local time",
            "Value",
          ]);
          d.series.forEach((p, i) => {
            const row = el("tr", "");
            row.dataset.frame = String(i);
            if (i === d.frame) row.setAttribute("aria-current", "true");
            const cell = el("th", "");
            cell.scope = "row";
            const button = el(
              "button",
              `${localTime(utcForFrame(i))}${i === d.frame ? " · selected" : ""}`,
            );
            button.onclick = () => context.controls.clock.seek(i);
            cell.append(button);
            row.append(
              cell,
              el(
                "td",
                p?.values[key] == null
                  ? "Unavailable"
                  : `${p.values[key]} ${unit}`,
              ),
            );
            body.append(row);
          });
          output.append(
            el("h3", `Altitude samples · ${unit}`),
            el(
              "p",
              `Horizontal: ${specs[key][1]}–${specs[key][2]} ${unit}. Vertical: 0–1500 m AGL.`,
            ),
            chart(
              d.levels.map((l) => l.point?.values[key] ?? null),
              true,
            ),
          );
          const levels = table("Altitude profile at selected time", [
            "Height AGL",
            "Value",
          ]);
          d.levels.forEach((l) => {
            const row = el("tr", "");
            const th = el("th", `${l.height} m`);
            th.scope = "row";
            row.append(
              th,
              el(
                "td",
                l.point?.values[key] == null
                  ? "Unavailable"
                  : `${l.point.values[key]} ${unit}`,
              ),
            );
            levels.append(row);
          });
        }
        field.onchange = render;
        const unsubscribe = context.subscribe((selection) => {
          controller?.abort();
          controller = new AbortController();
          const signal = controller.signal;
          data = null;
          output.replaceChildren();
          site.value = selection.site ?? "";
          status.textContent = "Loading profile…";
          void loadProfile(selection, signal)
            .then((result) => {
              if (signal.aborted) return;
              data = result;
              status.textContent = result
                ? result.series.some(Boolean)
                  ? "Simulated profile ready."
                  : "Data unavailable for every frame."
                : "Profile unavailable: select a supported site, scenario and exploratory valid time.";
              render();
            })
            .catch(() => {
              if (!signal.aborted)
                status.textContent =
                  "Profile unavailable: invalid time or data request.";
            });
        });
        return () => {
          controller?.abort();
          unsubscribe();
          root.remove();
        };
      },
    });
  },
} satisfies Extension;
