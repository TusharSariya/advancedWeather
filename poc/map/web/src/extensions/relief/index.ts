import type { Extension } from "../api";
import { sectionSelection, solveSection } from "../section/model";
import { reliefGrid, mesh, project, sampleRay, type Point } from "./model";
import "./relief.css";
export * from "./model";
export default {
  id: "relief",
  version: 1,
  activate(context) {
    return context.panel({
      id: "relief",
      title: "3D terrain inset",
      group: "Terrain",
      mount(host) {
        const view = document.createElement("section");
        view.className = "relief-panel";
        view.innerHTML = `<h2>Terrain in perspective</h2><p>SIMULATED · Independent local north and east ridges. Actual clearance unknown. True scale by default.</p><div class="relief-controls"><label>Camera rotation (°)<input data-camera="yaw" type="range" min="0" max="360" value="35"></label><label>Camera elevation (°)<input data-camera="tilt" type="range" min="10" max="80" value="35"></label><label>Visual exaggeration<select data-exaggeration><option value="1">1× · true scale</option><option value="3">3× · exaggerated</option></select></label><label>Selected bearing (°)<input data-bearing type="number" min="0" max="360" step="1"></label><label><input data-gap type="checkbox">Remove elevation strips</label><label><input data-disabled type="checkbox">Disable graphics · 2D text fallback</label><button type="button" data-reset>Reset camera</button></div><p data-state aria-live="polite"></p><svg viewBox="0 0 440 350" role="img" aria-label="Rotatable synthetic terrain mesh, observer and selected section trace"></svg><p>Gold: observer and selected section. Mesh holes are unknown terrain. Rotation and exaggeration affect only this inset.</p><h3>2D section samples</h3><p data-result></p><div data-samples></div><p data-context></p><p>Local metric datum; not the 50 m ellipsoid assumption or a PVGIS panorama. No curvature, refraction or obstacles. No source release or availability: invented static grid.</p>`;
        host.append(view);
        const el = <T extends Element>(s: string) => view.querySelector<T>(s)!;
        const yaw = el<HTMLInputElement>("[data-camera=yaw]"),
          tilt = el<HTMLInputElement>("[data-camera=tilt]"),
          exaggeration = el<HTMLSelectElement>("[data-exaggeration]"),
          bearing = el<HTMLInputElement>("[data-bearing]"),
          gap = el<HTMLInputElement>("[data-gap]"),
          disabled = el<HTMLInputElement>("[data-disabled]");
        const svg = el<SVGSVGElement>("svg");
        const render = () => {
          const ray = sectionSelection.get(),
            grid = reliefGrid(gap.checked),
            result = solveSection(grid, ray),
            samples = sampleRay(grid, ray);
          bearing.value = String(ray.bearingDeg);
          el("[data-result]").textContent =
            result.status === "computed"
              ? `Computed highest sampled angle ${result.highest.angleDeg.toFixed(2)}° at ${result.highest.distanceM} m. Instrument ${result.instrumentM.toFixed(1)} m.`
              : `Unknown section: ${result.reason}. No numeric clearance.`;
          el("[data-samples]").textContent =
            samples
              .map(
                (s) =>
                  `${s.distanceM} m: ${s.elevationM === null ? "unknown (no bridging)" : s.elevationM + " m"}`,
              )
              .join("; ") || "Unknown: invalid sampling range.";
          el("[data-state]").textContent =
            `${disabled.checked ? "Graphics disabled; section fallback below." : `Camera ${yaw.value}° / ${tilt.value}°. Visual scale ${exaggeration.value}×.`} ${gap.checked ? "Missing strips; ray evidence remains unknown where affected." : ""}`;
          svg.replaceChildren();
          svg.toggleAttribute("hidden", disabled.checked);
          if (disabled.checked) return;
          const p = (v: Point) =>
            project(v, +yaw.value, +tilt.value, +exaggeration.value);
          const shape = (tag: string, attrs: Record<string, string>) => {
            const node = document.createElementNS(svg.namespaceURI, tag);
            for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
            svg.append(node);
            return node;
          };
          const faces = mesh(grid)
            .map((face) => ({ face, points: face.map(p) }))
            .sort(
              (a, b) =>
                b.points.reduce((s, v) => s + v[2], 0) -
                a.points.reduce((s, v) => s + v[2], 0),
            );
          for (const { face, points } of faces)
            shape("polygon", {
              points: points.map((v) => v.slice(0, 2).join(",")).join(" "),
              fill: face.some((v) => v[2] > 0) ? "#5d968d" : "#263e50",
              stroke: "#78949c",
              "stroke-width": ".5",
            });
          const angle = (ray.bearingDeg * Math.PI) / 180;
          let last: Point | null = null;
          for (const s of samples) {
            if (s.elevationM === null) {
              last = null;
              continue;
            }
            const v = p([
              ray.eastM + Math.sin(angle) * s.distanceM,
              ray.northM + Math.cos(angle) * s.distanceM,
              s.elevationM,
            ]);
            if (last)
              shape("line", {
                x1: String(last[0]),
                y1: String(last[1]),
                x2: String(v[0]),
                y2: String(v[1]),
                stroke: "#ffd479",
                "stroke-width": "3",
              });
            last = v;
          }
          if (result.status === "computed") {
            const observer = p([ray.eastM, ray.northM, result.instrumentM]);
            shape("circle", {
              cx: String(observer[0]),
              cy: String(observer[1]),
              r: "5",
              fill: "#ffd479",
            });
          }
          for (const [point, label] of [
            [[0, 200, 0], "N"],
            [[100, 0, 11], "E ridge"],
          ] as [Point, string][]) {
            const v = p(point);
            const node = shape("text", {
              x: String(v[0]),
              y: String(v[1] - 8),
              fill: "#fff",
            });
            node.textContent = label;
          }
        };
        const events = new AbortController();
        view.addEventListener(
          "input",
          (event) => {
            if (event.target === bearing)
              sectionSelection.set({
                bearingDeg: bearing.validity.valid
                  ? bearing.valueAsNumber
                  : NaN,
              });
            else render();
          },
          { signal: events.signal },
        );
        el("[data-reset]").addEventListener(
          "click",
          () => {
            yaw.value = "35";
            tilt.value = "35";
            exaggeration.value = "1";
            render();
          },
          { signal: events.signal },
        );
        const stop = sectionSelection.subscribe(render);
        const stopContext = context.subscribe((s) => {
          el("[data-context]").textContent =
            `Map context: ${s.site ?? "no site"} · ${s.validUTC ?? s.frameStatus}. Experiment independent of map location.`;
        });
        return () => {
          events.abort();
          stop();
          stopContext();
          view.remove();
        };
      },
    });
  },
} satisfies Extension;
