import "./style.css";
import type { Extension } from "../api";
import { textElement as el } from "../kit/primitives";
export interface Cell {
  index: number;
  lat: number;
  lon: number;
  corners: [number, number][];
  value: number | null;
}
export interface ProviderState {
  packageId: string | null;
  generation: number;
  run: string | null;
  validUtc: string | null;
  cutoffUtc: string | null;
  receipt: string | null;
  issueUtc: string | null;
  releaseUtc: string | null;
  loading: boolean;
  error: string | null;
  area: {
    cells: Cell[];
    sites: Record<string, number>;
    provenance: { synthetic: boolean; source: string };
  } | null;
}
export function color(value: number | null) {
  return value === null
    ? "#ba9770"
    : `rgb(${Math.round(12 + value * 2.25)},${Math.round(40 + value * 1.98)},${Math.round(68 + value * 1.72)})`;
}
export default {
  id: "m3-cloud",
  version: 1,
  activate(context) {
    const entry = el("button", "Forecast");
    entry.className = "kit-control";
    entry.dataset.forecastEntry = "";
    const anchor = context.app.querySelector('[aria-label="Explorer panel"]');
    (anchor?.parentElement ?? context.app).append(entry);
    entry.onclick = () => context.openPanel("m3-cloud");
    const unregister = context.panel({
      id: "m3-cloud",
      title: "Provider forecast",
      group: "Weather",
      mount(host) {
        const root = el("section", "");
        root.className = "m3-cloud";
        root.append(
          el(
            "style",
            ".m3-cloud{overflow-wrap:anywhere}.m3-cloud button,.m3-cloud select,.m3-cloud input{min-height:44px;max-width:100%}.m3-cloud label{display:block;margin:8px 0}.m3-cloud h2{margin:0 0 8px}.m3-cloud p{line-height:1.5}.m3-cloud :focus-visible{outline:2px solid #edcf83}.m3-legend{height:12px;background:linear-gradient(to right,#2d4e63,#c8cbd1);border-radius:3px}",
          ),
        );
        root.append(el("h2", "Cloud forecast"));
        const clock = el("div", ""),
          status = el("p", "Connecting to local forecast…"),
          details = el("div", ""),
          failure = el("p", "");
        clock.dataset.persistentClock = "";
        status.setAttribute("role", "status");
        failure.setAttribute("role", "status");
        const legend = el("div", "");
        legend.className = "m3-legend";
        context.app.classList.add("m3-provider-active");
        root.append(
          status,
          details,
          clock,
          legend,
          el(
            "p",
            "Total cloud: 0% clear → 100% overcast. Amber outlines: missing. Outside the outlined crop: unavailable.",
          ),
          failure,
          el(
            "p",
            "Data Source: Environment and Climate Change Canada. Historical forecast, not an observation or a calibrated success probability.",
          ),
        );
        const exit = el("button", "Back to explorer");
        exit.onclick = () => context.openPanel("sitedemo");
        root.append(exit);
        host.append(root);
        const nodes = new Map<HTMLElement, boolean | "until-found">();
        for (const selector of [
          "#timeline",
          "#readout",
          "#layer-controls",
          ".site-marker",
          ".intro",
          ".sites",
        ])
          context.app
            .querySelectorAll<HTMLElement>(selector)
            .forEach((node) => {
              nodes.set(node, node.hidden);
              node.hidden = true;
            });
        const playing = context.controls.clock.state.playing;
        context.controls.clock.pause();
        const canvas = document.createElement("canvas");
        canvas.dataset.providerCloud = "";
        Object.assign(canvas.style, {
          position: "absolute",
          inset: "0",
          pointerEvents: "none",
          zIndex: "1",
        });
        const initialMap = context.basemap.getMap();
        const camera = initialMap?.getCenter
          ? {
              center: initialMap.getCenter(),
              zoom: initialMap.getZoom(),
              bearing: initialMap.getBearing(),
              pitch: initialMap.getPitch(),
              padding: initialMap.getPadding(),
            }
          : null;
        let state: ProviderState | undefined,
          attached: ReturnType<typeof context.basemap.getMap>,
          framed = false;
        const hidden = new Map<
          string,
          import("maplibre-gl").VisibilitySpecification | undefined
        >();
        function draw() {
          const ctx = canvas.getContext("2d");
          if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
          failure.textContent = "";
          try {
            const map = context.basemap.getMap();
            if (!map || !ctx) throw Error("Renderer unavailable");
            if (attached !== map) {
              attached?.off("move", draw);
              attached?.off("resize", draw);
              attached = map;
              map.getContainer().append(canvas);
              map.on("move", draw);
              map.on("resize", draw);
              framed = false;
            }
            for (const layer of map.getStyle().layers ?? [])
              if (/weather|cloud|fog/.test(layer.id)) {
                if (!hidden.has(layer.id))
                  hidden.set(
                    layer.id,
                    map.getLayoutProperty(layer.id, "visibility"),
                  );
                map.setLayoutProperty(layer.id, "visibility", "none");
              }
            if (!framed) {
              framed = true;
              map.fitBounds(
                [
                  [-53.75, 47.2],
                  [-52.5, 47.8],
                ],
                {
                  padding:
                    window.innerWidth > 1000
                      ? { top: 110, bottom: 65, left: 45, right: 470 }
                      : { top: 65, bottom: 40, left: 28, right: 28 },
                  duration: 0,
                },
              );
            }
            const width = map.getContainer().clientWidth,
              height = map.getContainer().clientHeight,
              ratio = window.devicePixelRatio || 1;
            canvas.style.width = width + "px";
            canvas.style.height = height + "px";
            canvas.width = Math.round(width * ratio);
            canvas.height = Math.round(height * ratio);
            ctx.scale(ratio, ratio);
            if (!state?.area || state.loading || state.error) return;
            for (const cell of state.area.cells) {
              const points = cell.corners.map((c) => map.project(c));
              ctx.beginPath();
              points.forEach((p, i) =>
                i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y),
              );
              ctx.closePath();
              ctx.fillStyle = color(cell.value);
              ctx.globalAlpha = cell.value === null ? 0 : 0.6;
              ctx.fill();
              if (cell.value === null) {
                ctx.globalAlpha = 0.8;
                ctx.strokeStyle = "#ba9770";
                ctx.lineWidth = 1;
                ctx.stroke();
              }
            }
            const edges = new Map<string, [number, number][]>();
            for (const cell of state.area.cells)
              for (let i = 0; i < 4; i++) {
                const a = cell.corners[i],
                  b = cell.corners[(i + 1) % 4];
                const key = [
                  a.map((v) => v.toFixed(6)).join(","),
                  b.map((v) => v.toFixed(6)).join(","),
                ]
                  .sort()
                  .join("|");
                if (edges.has(key)) edges.delete(key);
                else edges.set(key, [a, b]);
              }
            ctx.globalAlpha = 0.7;
            ctx.strokeStyle = "#90afc0";
            ctx.lineWidth = 1;
            ctx.beginPath();
            for (const [a, b] of edges.values()) {
              const pa = map.project(a as [number, number]),
                pb = map.project(b as [number, number]);
              ctx.moveTo(pa.x, pa.y);
              ctx.lineTo(pb.x, pb.y);
            }
            ctx.stroke();
            ctx.globalAlpha = 1;
            ctx.font = "bold 12px sans-serif";
            for (const [label, lon, lat] of [
              ["St. John’s", -52.71, 47.56],
              ["Whitbourne", -53.55, 47.42],
            ] as const) {
              const p = map.project([lon, lat]);
              ctx.fillStyle = "#edcf83";
              ctx.beginPath();
              ctx.arc(p.x, p.y, 4, 0, Math.PI * 2);
              ctx.fill();
              ctx.strokeStyle = "#101e2b";
              ctx.lineWidth = 4;
              ctx.strokeText(label, p.x + 8, p.y - 8);
              ctx.fillText(label, p.x + 8, p.y - 8);
            }
          } catch {
            ctx?.clearRect(0, 0, canvas.width, canvas.height);
            failure.textContent =
              "Map renderer unavailable. Current numeric readings remain below.";
          }
        }
        function update(next: ProviderState) {
          state = next;
          details.replaceChildren();
          status.textContent = next.loading
            ? "Loading selected forecast…"
            : (next.error ??
              (next.validUtc
                ? `${next.area?.provenance.synthetic ? "Synthetic fixture" : "Historical " + next.area?.provenance.source} · ${new Intl.DateTimeFormat("en-CA", { timeZone: "America/St_Johns", dateStyle: "medium", timeStyle: "short" }).format(new Date(next.validUtc))} America/St_Johns`
                : "No forecast available"));
          if (next.area && !next.loading && !next.error)
            for (const [key, label] of [
              ["stjohns", "St. John’s"],
              ["whitbourne", "Whitbourne"],
            ]) {
              const cell = next.area.cells.find(
                (c) => c.index === next.area!.sites[key],
              );
              details.append(
                el(
                  "p",
                  `${label}: ${!cell ? "Outside crop" : cell.value === null ? "Missing" : Number(cell.value.toFixed(3)) + "% total cloud"}${cell ? ` · native cell ${cell.index} · ${cell.lat.toFixed(3)}, ${cell.lon.toFixed(3)}` : ""}`,
                ),
              );
            }
          draw();
        }
        const request: {
          host: HTMLElement;
          onFrame: (s: ProviderState) => void;
          dispose?: () => void;
        } = { host: clock, onFrame: update };
        const connect = () => {
          if (!request.dispose)
            window.dispatchEvent(
              new CustomEvent("m3:mount-clock", { detail: request }),
            );
        };
        connect();
        const retry = setInterval(connect, 500);
        context.app.addEventListener("mapstate", draw);
        draw();
        return () => {
          clearInterval(retry);
          request.dispose?.();
          attached?.off("move", draw);
          attached?.off("resize", draw);
          context.app.removeEventListener("mapstate", draw);
          canvas.remove();
          context.app.classList.remove("m3-provider-active");
          if (camera && attached && attached === initialMap)
            attached.jumpTo(camera);
          hidden.forEach((v, id) => {
            if (attached?.getLayer(id))
              attached.setLayoutProperty(id, "visibility", v ?? "visible");
          });
          nodes.forEach((v, n) => (n.hidden = v));
          if (playing) context.controls.clock.play();
          root.remove();
        };
      },
    });
    return () => {
      unregister();
      entry.remove();
    };
  },
} satisfies Extension;
