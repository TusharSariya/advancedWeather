import type { Extension, Selection } from "../api";
import { frameForUTC, sampleRaster } from "../fields/client";
import { formatValue } from "../cloud/model";
import type { Raster } from "../cloud/raster";
import { vector } from "../wind/model";
import { panel, textElement } from "../kit/primitives";
import { BlendCache, ids, resetBlend, type BlendId } from "./model";
import { blendStyle, mountBlendRenderer } from "./renderer";
export default {
  id: "blend",
  version: 1,
  activate(context) {
    return context.panel({
      id: "blend",
      title: "Weather blend",
      group: "Weather",
      mount(host) {
        const view = panel(
          "Weather blend",
          "Simulated fields, not observations. Colours combine visually; numeric values remain independent. Release and availability unknown.",
        );
        view.classList.add("blend-panel");
        const style = document.createElement("style");
        style.textContent =
          ".blend-panel fieldset{min-width:0;margin:12px 0;padding:10px;border:1px solid #627584;border-radius:8px}.blend-panel label{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.blend-panel input[type=range]{width:100%;min-width:0}.blend-panel p{overflow-wrap:anywhere}.blend-panel :focus-visible{outline:2px solid #edcf83;outline-offset:3px}";
        view.append(
          style,
          textElement(
            "p",
            "Stack bottom → top: total cloud → fog → wind speed → place names.",
          ),
        );
        let state = resetBlend(),
          data: Partial<Record<BlendId, Raster>> = {},
          errors: Partial<Record<BlendId, string>> = {};
        const controls = {} as Record<
          BlendId,
          {
            visible: HTMLInputElement;
            opacity: HTMLInputElement;
            reading: HTMLElement;
            legend: HTMLElement;
          }
        >;
        const names = {
          cloud_total: "Total cloud",
          fog: "Fog",
          wind: "Wind speed",
        };
        const status = textElement("p", "");
        status.setAttribute("role", "status");
        status.dataset.blendStatus = "";
        for (const id of ids) {
          const field = document.createElement("fieldset");
          field.dataset.blendField = id;
          field.append(textElement("legend", names[id]));
          const visible = document.createElement("input");
          visible.type = "checkbox";
          visible.checked = state[id].visible;
          const toggle = textElement("label", `Show ${names[id]}`);
          toggle.prepend(visible);
          const opacity = document.createElement("input");
          opacity.type = "range";
          opacity.min = "0";
          opacity.max = "100";
          opacity.value = String(state[id].opacity * 100);
          const label = textElement("label", `${names[id]} opacity`);
          label.append(opacity);
          const reading = textElement("p", ""),
            legend = textElement("p", "");
          reading.dataset.blendReading = id;
          controls[id] = { visible, opacity, reading, legend };
          field.append(toggle, label, reading, legend);
          view.append(field);
          visible.onchange = opacity.oninput = () => {
            state[id] = {
              visible: visible.checked,
              opacity: Number(opacity.value) / 100,
            };
            render();
          };
        }
        const reset = textElement("button", "Reset blend");
        reset.className = "kit-control";
        reset.onclick = () => {
          state = resetBlend();
          for (const id of ids) {
            controls[id].visible.checked = state[id].visible;
            controls[id].opacity.value = String(state[id].opacity * 100);
          }
          render();
        };
        view.append(reset, status);
        host.append(view);
        const cache = new BlendCache(),
          renderer = mountBlendRenderer(context);
        let request: AbortController | undefined,
          generation = 0,
          selection = context.getSelection();
        let detached = () => {};
        const hidden = new Map<
          string,
          import("maplibre-gl").VisibilitySpecification | undefined
        >();
        function suppress() {
          if (
            context.app.dataset.replayMode ||
            selection.source === "retained-m1"
          )
            return;
          const map = context.basemap.getMap();
          for (const id of ["weather-cloud", "weather-fog"])
            if (map?.getLayer(id)) {
              if (!hidden.has(id))
                hidden.set(id, map.getLayoutProperty(id, "visibility"));
              if (map.getLayoutProperty(id, "visibility") !== "none")
                map.setLayoutProperty(id, "visibility", "none");
            }
        }
        function render() {
          const cell =
            selection.site === "st-johns"
              ? [234, 198]
              : selection.site === "whitbourne"
                ? [209, 204]
                : null;
          for (const id of ids) {
            const value =
              data[id] && cell
                ? sampleRaster(data[id]!, cell[0], cell[1])
                : null;
            controls[id].reading.textContent =
              `${selection.site ?? "Select a site"} · ${id === "wind" ? (value === null ? "Unknown" : `${value.toFixed(1)} m/s`) : formatValue(id, value)} · ${errors[id] ?? (!data[id] ? "Loading" : !state[id].visible ? "Hidden (off)" : state[id].opacity === 0 ? "Hidden (0%)" : `Visible (${Math.round(state[id].opacity * 100)}%)`)}`;
            controls[id].legend.textContent =
              data[id] && state[id].visible && state[id].opacity > 0
                ? blendStyle(id).legend
                : "";
          }
          try {
            renderer.show(state, data);
          } catch {
            status.textContent +=
              " · Rendering unavailable; numeric data retained";
          }
        }
        async function update(s: Readonly<Selection>) {
          selection = s;
          const epoch = ++generation;
          request?.abort();
          request = new AbortController();
          data = {};
          errors = {};
          renderer.clear();
          status.textContent = `${s.validUTC ?? "No active time"} · Simulated`;
          if (context.app.dataset.replayMode || s.source === "retained-m1") {
            ids.forEach((id) => (errors[id] = "Unavailable in M1 replay"));
            render();
            return;
          }
          suppress();
          render();
          try {
            const scenario = [
              "A",
              "coastal",
              "coastal-fog",
              "coastal-band-01",
            ].includes(s.scenario)
              ? "A"
              : ["B", "inland"].includes(s.scenario)
                ? "B"
                : null;
            if (!scenario) throw Error("Unsupported scenario");
            const frame = frameForUTC(s.validUTC ?? "");
            const signal = request.signal;
            await Promise.all(
              ids.map(async (id) => {
                try {
                  let raster: Raster;
                  if (id === "wind") {
                    const [east, north] = await Promise.all(
                      ["wind_east", "wind_north"].map((field) =>
                        cache.get(
                          scenario,
                          frame,
                          field as "wind_east" | "wind_north",
                          signal,
                        ),
                      ),
                    );
                    const values = new Float32Array(65536),
                      validity = new Uint8Array(65536);
                    for (let i = 0; i < 65536; i++) {
                      const v = vector(
                        east.validity[i] ? east.values[i] : null,
                        north.validity[i] ? north.values[i] : null,
                      );
                      if (v) {
                        values[i] = v.speed;
                        validity[i] = 1;
                      }
                    }
                    raster = { ...east, values, validity };
                  } else raster = await cache.get(scenario, frame, id, signal);
                  if (epoch === generation) data[id] = raster;
                } catch {
                  if (epoch === generation) errors[id] = "Missing slice";
                }
              }),
            );
            if (epoch === generation) render();
          } catch (error) {
            if (epoch === generation) {
              ids.forEach((id) => (errors[id] = String(error)));
              render();
            }
          }
        }
        const bind = () => {
          detached();
          const map = context.basemap.getMap();
          map?.on("styledata", suppress);
          detached = () => {
            map?.off("styledata", suppress);
          };
          void update(context.getSelection());
        };
        bind();
        context.app.addEventListener("mapstate", bind);
        const unsubscribe = context.subscribe(update);
        return () => {
          generation++;
          request?.abort();
          unsubscribe();
          detached();
          context.app.removeEventListener("mapstate", bind);
          renderer.dispose();
          cache.clear();
          const map = context.basemap.getMap();
          hidden.forEach((v, id) => {
            if (map?.getLayer(id))
              map.setLayoutProperty(id, "visibility", v ?? "visible");
          });
          host.replaceChildren();
        };
      },
    });
  },
} satisfies Extension;
