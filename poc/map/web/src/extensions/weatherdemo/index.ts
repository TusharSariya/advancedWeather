import type { Extension } from "../api";
import { BlendCache } from "../blend/model";
import { mountRaster, type Raster } from "../cloud/raster";
import { fieldStyle } from "../cloud/model";
import {
  frameForUTC,
  sampleRaster,
  specs,
  type Field,
  type Scenario,
} from "../fields/client";
import { panel, textElement as el } from "../kit/primitives";
export interface ComparisonSelection {
  version: 1;
  scenarios: [Scenario, Scenario];
  field: Field;
  validUTC: string | null;
  site: string | null;
}
export default {
  id: "weatherdemo",
  version: 1,
  activate(context) {
    return context.panel({
      id: "weatherdemo",
      title: "Compare weather",
      group: "Weather",
      mount(host) {
        const root = panel(
          "Compare weather",
          "Simulated inputs, not observations. Release and actual availability unknown.",
        );
        root.classList.add("weatherdemo");
        const style = el(
          "style",
          ".weatherdemo{overflow-wrap:anywhere}.weatherdemo label{display:block;margin:12px 0}.weatherdemo select,.weatherdemo button{min-height:44px;max-width:100%}.weatherdemo table{width:100%;border-collapse:collapse}.weatherdemo td,.weatherdemo th{padding:8px;border-bottom:1px solid #637586;text-align:left}.weatherdemo :focus-visible{outline:2px solid #edcf83;outline-offset:3px}",
        );
        const choose = (name: string, options: string[]) => {
          const label = el("label", name),
            select = el("select", "");
          options.forEach((v) =>
            select.add(new Option(v.replaceAll("_", " "), v)),
          );
          label.append(select);
          root.append(label);
          return select;
        };
        const a = choose("Left scenario", ["A", "B"]),
          b = choose("Right scenario", ["B", "A"]);
        const field = choose("Shared field", [
          "cloud_total",
          "cloud_low",
          "cloud_middle",
          "cloud_high",
          "fog",
          "visibility",
          "wind_east",
          "wind_north",
        ]);
        const side = choose("Map scenario", ["Left", "Right"]);
        const site = choose("Shared site", [
          "Select a site",
          "st-johns",
          "whitbourne",
        ]);
        site.onchange = () =>
          context.select({
            site: site.value === "Select a site" ? null : site.value,
          });
        const status = el("p", "");
        status.setAttribute("role", "status");
        const table = el("table", "");
        table.innerHTML =
          "<caption>Same cell, valid time and units</caption><thead><tr><th scope='col'>Left</th><th scope='col'>Right</th></tr></thead><tbody><tr><td data-side='left'></td><td data-side='right'></td></tr></tbody>";
        const difference = el("p", "");
        difference.dataset.difference = "";
        for (const [id, title] of [
          ["profiles", "Inspect time and altitude"],
          ["wind", "Inspect wind movement"],
          ["blend", "Inspect blended layers"],
        ]) {
          const button = el("button", title);
          button.onclick = () => context.openPanel(id);
          root.append(button);
        }
        root.append(style, status, table, difference);
        host.append(root);
        const cache = new BlendCache(),
          renderers = [
            mountRaster(context, "weatherdemo-left"),
            mountRaster(context, "weatherdemo-right"),
          ];
        const wide = matchMedia("(min-width: 900px)");
        const legend = el("p", "");
        root.append(legend);
        const divider = el("div", "Left / Right");
        divider.dataset.weatherSplit = "";
        Object.assign(divider.style, {
          position: "absolute",
          left: "50%",
          top: "100px",
          bottom: "10px",
          borderLeft: "2px solid #edcf83",
          pointerEvents: "none",
          zIndex: "2",
          color: "#fff",
          textShadow: "0 1px 3px #000",
        });
        const hidden = new Map<
          string,
          import("maplibre-gl").VisibilitySpecification | undefined
        >();
        let attached: ReturnType<typeof context.basemap.getMap>;
        const detach = () => {
          attached?.off("move", render);
          attached?.off("resize", render);
          divider.remove();
        };
        let generation = 0,
          controller: AbortController | undefined,
          data: (Raster | undefined)[] = [];
        let current = context.getSelection();
        const publish = () => {
          const detail: ComparisonSelection = {
            version: 1,
            scenarios: [a.value as Scenario, b.value as Scenario],
            field: field.value as Field,
            validUTC: current.validUTC,
            site: current.site,
          };
          root.dataset.selection = JSON.stringify(detail);
          context.app.dispatchEvent(
            new CustomEvent("weathercomparison", { detail }),
          );
        };
        function render() {
          const cell =
            current.site === "st-johns"
              ? [234, 198]
              : current.site === "whitbourne"
                ? [209, 204]
                : null;
          const values = data.map((r) =>
            r && cell ? sampleRaster(r, cell[0], cell[1]) : null,
          );
          table
            .querySelectorAll("td")
            .forEach(
              (td, i) =>
                (td.textContent = `${i === 0 ? a.value : b.value}: ${values[i] == null ? "Unavailable" : Number(values[i]!.toFixed(1))} ${specs[field.value as Field][0]}`),
            );
          difference.textContent =
            values[0] != null && values[1] != null
              ? `Left minus right: ${(values[0] - values[1]).toFixed(1)} ${specs[field.value as Field][0] === "%" ? "percentage points" : specs[field.value as Field][0]}`
              : "Difference unavailable until both fields are ready.";
          const map = context.basemap.getMap();
          if (
            context.app.dataset.replayMode ||
            current.source === "retained-m1"
          ) {
            renderers.forEach((r) => r.clear());
            divider.hidden = true;
            return;
          }
          if (map && attached !== map) {
            detach();
            attached = map;
            map.on("move", render);
            map.on("resize", render);
            map.getContainer().append(divider);
          }
          divider.hidden = !wide.matches;
          side.parentElement!.hidden = wide.matches;
          divider.textContent = `Left ${a.value} / Right ${b.value}`;
          for (const id of ["weather-cloud", "weather-fog"])
            if (map?.getLayer(id)) {
              if (!hidden.has(id))
                hidden.set(id, map.getLayoutProperty(id, "visibility"));
              map.setLayoutProperty(id, "visibility", "none");
            }
          const base = fieldStyle(field.value as Field);
          legend.textContent = field.value.startsWith("wind")
            ? "Wind component: negative blue, positive gold; m/s."
            : base.legend;
          const midpoint = (map?.getContainer().clientWidth ?? 0) / 2;
          const projectedColumns =
            wide.matches && map
              ? Array.from(
                  { length: 256 },
                  (_, c) =>
                    map.project([-60.5 + ((c + 0.5) / 256) * 8.5, 49]).x,
                )
              : [];
          renderers.forEach((renderer, i) => {
            renderer.clear();
            const raster = data[i];
            if (
              !raster ||
              (!wide.matches && i !== (side.value === "Left" ? 0 : 1))
            )
              return;
            try {
              renderer.show(raster, {
                ...base,
                color(v, c, r) {
                  if (wide.matches && map) {
                    if (projectedColumns[c] < midpoint !== (i === 0))
                      return [0, 0, 0, 0];
                  }
                  return field.value.startsWith("wind") && v !== null
                    ? v < 0
                      ? [70, 135, 185, 210]
                      : [230, 190, 70, 210]
                    : base.color(v, c, r);
                },
              });
            } catch {
              status.textContent +=
                " · Rendering unavailable; numeric data retained";
            }
          });
        }
        async function update() {
          const epoch = ++generation;
          controller?.abort();
          controller = new AbortController();
          data = [undefined, undefined];
          current = context.getSelection();
          site.value = current.site ?? "Select a site";
          publish();
          render();
          status.textContent = `${current.validUTC ?? "No valid time"} · Shared map viewport · ${side.value} scenario`;
          if (
            context.app.dataset.replayMode ||
            current.source === "retained-m1"
          ) {
            status.textContent = "Unavailable in M1 replay";
            return;
          }
          let frame: number;
          try {
            frame = frameForUTC(current.validUTC ?? "");
          } catch {
            status.textContent = "Unavailable valid time";
            return;
          }
          await Promise.all(
            [a.value, b.value].map(async (s, i) => {
              try {
                const result = await cache.get(
                  s as Scenario,
                  frame,
                  field.value as Field,
                  controller!.signal,
                );
                if (epoch === generation) {
                  data[i] = result;
                  render();
                }
              } catch {
                if (epoch === generation) {
                  status.textContent += ` · ${i === 0 ? "Left" : "Right"} data unavailable`;
                  render();
                }
              }
            }),
          );
        }
        a.onchange = b.onchange = field.onchange = () => void update();
        side.onchange = render;
        wide.addEventListener("change", render);
        const unsubscribe = context.subscribe(() => void update());
        const redraw = () => render();
        context.app.addEventListener("mapstate", redraw);
        return () => {
          generation++;
          controller?.abort();
          unsubscribe();
          context.app.removeEventListener("mapstate", redraw);
          wide.removeEventListener("change", render);
          detach();
          renderers.forEach((r) => r.dispose());
          const map = context.basemap.getMap();
          hidden.forEach((v, id) => {
            if (map?.getLayer(id))
              map.setLayoutProperty(id, "visibility", v ?? "visible");
          });
          cache.clear();
          root.remove();
        };
      },
    });
  },
} satisfies Extension;
