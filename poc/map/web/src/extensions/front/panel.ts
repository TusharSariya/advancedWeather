import type { ExtensionContext } from "../api";
import type { ComparisonSelection } from "../weatherdemo";
import { FieldsClient, frameForUTC, sampleRaster } from "../fields/client";
import { mountRaster, type Raster } from "../cloud/raster";
import { fieldStyle } from "../cloud/model";
import { panel, textElement as el } from "../kit/primitives";
import { overlay, changes, leadingColumn, type Change } from "./model";
export interface FrontReport {
  experiment: "moving-front";
  sequence: {
    frame: number;
    fog: boolean;
    heldB: boolean;
    droppedB: boolean;
  }[];
  version: 1;
  simulated: true;
  validUTC: string;
  release: null;
  actualAvailability: null;
  scenarios: ["A", "B"];
  members: ["a", "b"];
  leading: [number, number];
  fog: boolean;
  heldB: boolean;
  bValidUTC: string | null;
  droppedB: boolean;
  difference: number | null;
  changes: Change[];
}
export function register(context: ExtensionContext) {
  if (
    !import.meta.env.DEV ||
    new URLSearchParams(location.search).get("lab") !== "1"
  )
    throw Error("Explicit development opt-in required");
  return context.panel({
    id: "front",
    title: "Moving front lab",
    group: "Lab",
    mount(host) {
      const root = panel(
        "Moving front lab",
        "Simulated experiments, not observations. Shared application clock; release and actual availability unknown.",
      );
      root.classList.add("front");
      root.addEventListener("click", (e) => e.stopPropagation());
      root.addEventListener("pointerdown", (e) => e.stopPropagation());
      const status = el("p", "Select a supported site to begin.");
      status.setAttribute("role", "status");
      const result = el("pre", "");
      result.style.whiteSpace = "pre-wrap";
      result.style.overflowWrap = "anywhere";
      const details = el("details", "");
      const more = el("button", "Next 100 changed cells");
      let visibleChanges: Change[] = [],
        offset = 0;
      const showPage = () => {
        result.textContent = JSON.stringify(
          visibleChanges.slice(offset, offset + 100),
          null,
          2,
        );
        more.textContent = `Changed cells ${offset + 1}–${Math.min(offset + 100, visibleChanges.length)} of ${visibleChanges.length}; next page`;
        more.disabled = visibleChanges.length <= 100;
      };
      more.onclick = () => {
        offset = (offset + 100) % visibleChanges.length;
        showPage();
      };
      details.append(el("summary", "Exact changed cells"), more, result);
      const check = (name: string) => {
        const label = el("label", name),
          input = el("input", "");
        input.type = "checkbox";
        label.append(input);
        root.append(label);
        return input;
      };
      const fog = check("Coastal fog"),
        hold = check("Hold B at frame 6"),
        drop = check("Drop B for this step");
      const select = el("select", "");
      select.setAttribute("aria-label", "Front site");
      for (const s of ["Select site", "st-johns", "whitbourne"])
        select.add(new Option(s, s));
      select.onchange = () =>
        context.select({
          site: select.value === "Select site" ? null : select.value,
        });
      const side = el("select", "");
      side.setAttribute("aria-label", "Front map scenario");
      for (const value of ["A", "B"]) side.add(new Option(value, value));
      const reset = el("button", "Reset front"),
        compare = el("button", "Compare base weather");
      compare.onclick = () => context.openPanel("weatherdemo");
      const style = el(
        "style",
        ".front label{display:block;margin:12px 0}.front button,.front select{min-height:44px;max-width:100%}.front{overflow-wrap:anywhere}",
      );
      root.append(select, side, reset, compare, status, details, style);
      host.append(root);
      const renderer = mountRaster(context, "front-overlay"),
        client = new FieldsClient();
      let generation = 0,
        controller: AbortController | undefined,
        previous: Raster | undefined,
        previousB: Raster | undefined;
      let sequence: FrontReport["sequence"] = [];
      let droppedFrame: number | undefined;
      const hidden = new Map<
        string,
        import("maplibre-gl").VisibilitySpecification | undefined
      >();
      const suppress = () => {
        const map = context.basemap.getMap();
        for (const id of ["weather-cloud", "weather-fog"])
          if (map?.getLayer(id)) {
            if (!hidden.has(id))
              hidden.set(id, map.getLayoutProperty(id, "visibility"));
            map.setLayoutProperty(id, "visibility", "none");
          }
      };
      const restore = () => {
        const map = context.basemap.getMap();
        hidden.forEach((v, id) => {
          if (map?.getLayer(id))
            map.setLayoutProperty(id, "visibility", v ?? "visible");
        });
        hidden.clear();
      };
      const clear = () => {
        generation++;
        controller?.abort();
        renderer.clear();
        delete root.dataset.report;
        result.textContent = "";
        visibleChanges = [];
        offset = 0;
        more.disabled = true;
        restore();
        context.app.dispatchEvent(
          new CustomEvent("frontreport", { detail: null }),
        );
      };
      async function update() {
        clear();
        const epoch = generation;
        const s = context.getSelection();
        if (s.frameStatus !== "ready") {
          status.textContent = "Waiting for shared frame";
          return;
        }
        select.value = s.site ?? "Select site";
        let frame: number;
        try {
          frame = frameForUTC(s.validUTC ?? "");
        } catch {
          status.textContent = "Unavailable valid time";
          return;
        }
        if (
          context.app.dataset.replayMode ||
          s.source === "retained-m1" ||
          !["st-johns", "whitbourne"].includes(s.site ?? "")
        ) {
          status.textContent =
            "Unavailable: select a supported exploratory site";
          return;
        }
        if (
          drop.checked &&
          droppedFrame !== undefined &&
          droppedFrame !== frame
        ) {
          drop.checked = false;
          droppedFrame = undefined;
        }
        status.textContent = "Loading synthetic front…";
        controller = new AbortController();
        const signal = controller.signal;
        const intent: ComparisonSelection = {
          version: 1,
          scenarios: ["A", "B"],
          field: "cloud_total",
          validUTC: s.validUTC,
          site: s.site,
        };
        context.app.dispatchEvent(
          new CustomEvent("weathercomparison", { detail: intent }),
        );
        try {
          const [a, b] = await Promise.all([
            client.raster("A", frame, "cloud_total", 0, signal),
            drop.checked
              ? Promise.resolve(undefined)
              : client
                  .raster(
                    "B",
                    hold.checked ? 6 : frame,
                    "cloud_total",
                    0,
                    signal,
                  )
                  .catch(() => undefined),
          ]);
          if (epoch !== generation) return;
          const next = overlay(a, frame),
            nextB = b ? overlay(b, frame, hold.checked) : undefined,
            coast = s.site === "st-johns",
            cell = coast ? [234, 198] : [209, 204];
          const av = sampleRaster(a, cell[0], cell[1]),
            bv = b ? sampleRaster(b, cell[0], cell[1]) : null;
          sequence = [
            ...sequence.slice(-99),
            {
              frame,
              fog: fog.checked,
              heldB: hold.checked,
              droppedB: drop.checked,
            },
          ];
          const report: FrontReport = {
            experiment: "moving-front",
            sequence: structuredClone(sequence),
            version: 1,
            simulated: true,
            validUTC: s.validUTC!,
            release: null,
            actualAvailability: null,
            scenarios: ["A", "B"],
            members: ["a", "b"],
            leading: [leadingColumn(frame), leadingColumn(frame, hold.checked)],
            fog: fog.checked,
            heldB: hold.checked,
            bValidUTC: b?.meta.valid_utc ?? null,
            droppedB: drop.checked,
            difference:
              av === null || bv === null || (hold.checked && frame !== 6)
                ? null
                : av - bv,
            changes: [
              ...changes(previous, next, "A"),
              ...(nextB ? changes(previousB, nextB, "B") : []),
            ],
          };
          previous = next;
          previousB = nextB;
          root.dataset.report = JSON.stringify({
            ...report,
            changes: report.changes.slice(0, 100),
            changedCellCount: report.changes.length,
          });
          visibleChanges = report.changes;
          offset = 0;
          showPage();
          status.textContent = `Frame ${frame} · leading column ${report.leading[0]} · A ${av ?? "unknown"}% · B ${bv ?? "unknown"}% · Difference ${report.difference ?? "unavailable"} · Coastal fog ${fog.checked ? "on" : "off"} · A valid ${report.validUTC} · B valid ${report.bValidUTC ?? "unknown"}`;
          try {
            suppress();
            const visible = side.value === "A" ? next : nextB;
            if (visible)
              renderer.show(visible, {
                ...fieldStyle("cloud_total"),
                color(v, c, r) {
                  return fog.checked && c === 234 && r === 198
                    ? [255, 100, 180, 255]
                    : fieldStyle("cloud_total").color(v, c, r);
                },
              });
          } catch {
            status.textContent += " · Rendering unavailable";
          }
          context.app.dispatchEvent(
            new CustomEvent("frontreport", { detail: report }),
          );
        } catch {
          if (epoch === generation)
            status.textContent = "Front data unavailable";
        }
      }
      side.onchange = () => void update();
      fog.onchange = hold.onchange = () => void update();
      drop.onchange = () => {
        try {
          droppedFrame = frameForUTC(context.getSelection().validUTC ?? "");
        } catch {
          drop.checked = false;
          status.textContent = "Unavailable valid time";
          return;
        }
        void update();
      };
      reset.onclick = () => {
        clear();
        sequence = [];
        previous = undefined;
        previousB = undefined;
        fog.checked = hold.checked = drop.checked = false;
        droppedFrame = undefined;
        context.controls.clock.pause();
        context.controls.clock.seek(6);
        status.textContent = "Reset: overlay cleared";
      };
      const unsubscribe = context.subscribe(() => void update());
      void update();
      return () => {
        clear();
        unsubscribe();
        renderer.dispose();
        root.remove();
      };
    },
  });
}
