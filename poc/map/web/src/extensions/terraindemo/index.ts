import { LatestRequest, type Extension } from "../api";
import { trajectory } from "../dome/geometry";
import dome, { createDomeAdapter } from "../dome";
import { mesh, project } from "../relief/model";
import { terrainEvidence } from "./model";
import "./style.css";
export { terrainEvidence } from "./model";
export default {
  id: "terraindemo",
  version: 1,
  activate(context) {
    return context.panel({
      id: "terraindemo",
      title: "Terrain comparison demo",
      group: "Terrain",
      mount(host) {
        const view = document.createElement("section");
        view.className = "terraindemo";
        view.innerHTML = `<h2>Terrain comparison</h2><p>Computed evidence, not observations. Actual clearance unknown; height compatibility unverified. PVGIS / European Commission JRC coarse terrain is separate from the SIMULATED local ridge. The 50 m ellipsoid assumption is not a terrain reference.</p><label>Terrain site<select data-site aria-label="Terrain site"><option value="">Choose site</option><option value="st-johns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label><label>Synthetic instrument height (m)<input data-height type="number" min="0" max="10" step="1" value="1"></label><label><input data-gap type="checkbox">Hide east sector / synthetic strip</label><fieldset><legend>Separate simulated layers</legend><label><input type="checkbox" value="building" checked>Building</label><label><input type="checkbox" value="vegetation" checked>Vegetation</label><label><input type="checkbox" value="light" checked>Directional glare</label></fieldset><p data-status role="status"></p><div data-output></div><div data-dome></div>`;
        host.append(view);
        const site = view.querySelector<HTMLSelectElement>("[data-site]")!,
          height = view.querySelector<HTMLInputElement>("[data-height]")!,
          gap = view.querySelector<HTMLInputElement>("[data-gap]")!;
        const output = view.querySelector<HTMLElement>("[data-output]")!,
          status = view.querySelector<HTMLElement>("[data-status]")!;
        const request = new LatestRequest();
        const render = () => {
          const s = context.getSelection();
          site.value = s.site ?? "";
          output.replaceChildren();
          status.textContent = "Loading exact target sample…";
          void request
            .load(createDomeAdapter(), { ...s }, (data) => {
              const record = data.current[s.site === "whitbourne" ? 1 : 0];
              const e = terrainEvidence(
                s.site,
                record ? s.validUTC : null,
                height.valueAsNumber,
                gap.checked,
                Array.from(
                  view.querySelectorAll<HTMLInputElement>(
                    "fieldset input:checked",
                  ),
                ).map((n) => n.value),
                s.target,
              );
              status.textContent = `${s.validUTC ?? "Time unavailable"} · ${s.validUTC ? new Date(s.validUTC).toLocaleString("en-CA", { timeZone: "America/St_Johns" }) : ""} · release and availability unknown. Actual clearance unknown.`;
              const n = (x: number | null) =>
                x === null ? "unknown" : x.toFixed(3);
              output.innerHTML = `<h3>Coarse PVGIS mode</h3><p>Bearing ${n(e.bearing)}°; altitude ${n(e.altitude)}°. Terrain ${n(e.terrain)}°; margin ${n(e.margin)}°. Height compatibility unverified.</p><p>Brackets: ${e.pair ? `${e.pair.left.bearing}° / ${e.pair.left.altitude}° and ${e.pair.right.bearing}° / ${e.pair.right.altitude}°` : "unknown; no numeric margin"}</p><svg data-horizon viewBox="0 0 340 340" role="img" aria-label="Circular coarse horizon and target bearing"></svg><h3>SIMULATED metric ridge mode</h3><p data-synthetic>Instrument ${n(height.valueAsNumber)} m; highest angle ${e.section.status === "computed" ? n(e.section.highest.angleDeg) : "unknown"}°; synthetic margin ${n(e.syntheticMargin)}°. Actual clearance unknown.</p><svg data-mesh viewBox="0 0 440 350" role="img" aria-label="Synthetic 3D ridge and selected ray"></svg><svg data-section viewBox="0 0 440 160" role="img" aria-label="Same ray synthetic section"></svg><p data-samples></p><h3>Independent layers</h3><p>${e.layers.map((l) => `${l.id}: geometry ${l.geometry}; glare ${l.glare}`).join("; ") || "No layers enabled"}. Actual clearance unknown.</p>`;
              const table = document.createElement("table");
              table.innerHTML =
                '<caption>Bearing brackets · degrees</caption><thead><tr><th scope="col">Sample</th><th scope="col">Bearing</th><th scope="col">Terrain</th></tr></thead>';
              for (const [name, sample] of [
                ["Left", e.pair?.left],
                ["Right", e.pair?.right],
              ] as const) {
                const row = table.insertRow();
                for (const value of [
                  name,
                  sample ? String(sample.bearing) : "unknown",
                  sample ? String(sample.altitude) : "unknown",
                ]) {
                  const cell = row.insertCell();
                  cell.textContent = value;
                }
              }
              output.prepend(table);
              const svg = output.querySelector<SVGSVGElement>("[data-mesh]")!;
              const add = (
                parent: Element,
                tag: string,
                attrs: Record<string, string>,
              ) => {
                const node = document.createElementNS(
                  "http://www.w3.org/2000/svg",
                  tag,
                );
                Object.entries(attrs).forEach(([k, v]) =>
                  node.setAttribute(k, v),
                );
                parent.append(node);
              };
              const horizon = output.querySelector("[data-horizon]")!;
              const polar = (b: number, a: number) => {
                const r = (140 * (90 - a)) / 90,
                  t = (b * Math.PI) / 180;
                return [170 + r * Math.sin(t), 170 - r * Math.cos(t)];
              };
              add(horizon, "circle", {
                cx: "170",
                cy: "170",
                r: "140",
                fill: "none",
                stroke: "#91adb9",
              });
              if (e.profile)
                for (let i = 0; i < 48; i++) {
                  const a = e.profile.samples[i],
                    b = e.profile.samples[(i + 1) % 48];
                  if (a.altitude === null || b.altitude === null) continue;
                  add(horizon, "polyline", {
                    points: [
                      polar(a.bearing, a.altitude),
                      polar(b.bearing, b.altitude),
                    ]
                      .map((p) => p.join(","))
                      .join(" "),
                    fill: "none",
                    stroke: "#8ddbc8",
                    "stroke-width": "2",
                  });
                }
              if (s.target === null || s.target === "jupiter")
                add(horizon, "path", {
                  d: trajectory(data.track),
                  fill: "none",
                  stroke: "#ffffff",
                  "stroke-dasharray": "4 3",
                  "data-trajectory": "",
                });
              if (e.bearing !== null && e.altitude !== null) {
                const [cx, cy] = polar(e.bearing, e.altitude);
                add(horizon, "circle", {
                  cx: String(cx),
                  cy: String(cy),
                  r: "5",
                  fill: "#ffce6a",
                });
              }
              for (const face of mesh(e.grid))
                add(svg, "polygon", {
                  points: face
                    .map((p) => project(p, 35, 35, 1).slice(0, 2).join(","))
                    .join(" "),
                  fill: "#305b60",
                  stroke: "#80a3a8",
                  "stroke-width": ".4",
                });
              if (e.section.status === "computed") {
                const samples = e.section.samples,
                  angle = (e.ray.bearingDeg * Math.PI) / 180;
                const targetRise =
                  Math.tan((e.altitude! * Math.PI) / 180) * 150;
                add(svg, "polyline", {
                  points: [
                    [0, 0, e.section.instrumentM],
                    [
                      Math.sin(angle) * 150,
                      Math.cos(angle) * 150,
                      e.section.instrumentM + targetRise,
                    ],
                  ]
                    .map((p) =>
                      project(p as [number, number, number], 35, 35, 1)
                        .slice(0, 2)
                        .join(","),
                    )
                    .join(" "),
                  fill: "none",
                  stroke: "#ffffff",
                  "stroke-dasharray": "5 4",
                });

                add(svg, "polyline", {
                  points: samples
                    .map((p) =>
                      project(
                        [
                          Math.sin(angle) * p.distanceM,
                          Math.cos(angle) * p.distanceM,
                          p.elevationM,
                        ],
                        35,
                        35,
                        1,
                      )
                        .slice(0, 2)
                        .join(","),
                    )
                    .join(" "),
                  fill: "none",
                  stroke: "#ffce6a",
                  "stroke-width": "3",
                });
                add(output.querySelector("[data-section]")!, "polyline", {
                  points: samples
                    .map(
                      (p) =>
                        `${20 + p.distanceM * 2.5},${140 - p.elevationM * 8}`,
                    )
                    .join(" "),
                  fill: "none",
                  stroke: "#ffce6a",
                  "stroke-width": "3",
                });
                output.querySelector("[data-samples]")!.textContent = samples
                  .map((p) => `${p.distanceM} m: ${p.elevationM} m`)
                  .join("; ");
              }
            })
            .catch(() => {
              status.textContent =
                "Target data unavailable; margins suppressed. Actual clearance unknown.";
              output.replaceChildren();
            });
        };
        const abort = new AbortController();
        view.addEventListener(
          "change",
          (event) => {
            if (event.target === site)
              context.select({ site: site.value || null });
            else render();
          },
          { signal: abort.signal },
        );
        const stop = context.subscribe(render);
        let domeCleanup: (() => void) | void;
        const unregister = dome.activate({
          ...context,
          panel(panel) {
            domeCleanup = panel.mount(
              view.querySelector<HTMLElement>("[data-dome]")!,
            );
            return () => domeCleanup?.();
          },
        });
        return () => {
          abort.abort();
          stop();
          request.dispose();
          unregister?.();
          view.remove();
        };
      },
    });
  },
} satisfies Extension;
