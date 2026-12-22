import type { Extension, Selection } from "../api";
import {
  FieldsClient,
  frameForUTC,
  sampleRaster,
  cellForCoordinate,
  type Field,
} from "../fields/client";
import { cloudDescriptors, fieldStyle, formatValue } from "./model";
import { mountRaster, type Raster } from "./raster";
export default {
  id: "cloud",
  version: 1,
  activate(context) {
    return context.panel({
      id: "cloud",
      title: "Cloud, fog & visibility",
      group: "Weather",
      mount(host) {
        host.innerHTML =
          '<p>Simulated fields · no observations. Release and actual availability unknown.</p><label>Weather layer <select data-cloud-layer></select></label><label><input type="checkbox" data-cloud-mask> Mask middle deck (fixture)</label><p data-cloud-definition></p><p data-cloud-legend></p><p role="status" data-cloud-status></p>';
        const select = host.querySelector<HTMLSelectElement>("select")!;
        cloudDescriptors.forEach(([id, label]) =>
          select.add(new Option(label, id)),
        );
        const mask = host.querySelector<HTMLInputElement>("input")!;
        const status = host.querySelector<HTMLElement>("[data-cloud-status]")!;
        const legend = host.querySelector<HTMLElement>("[data-cloud-legend]")!;
        const definition = host.querySelector<HTMLElement>(
          "[data-cloud-definition]",
        )!;
        const layer = mountRaster(context, "cloud-raster");
        const client = new FieldsClient();
        let controller: AbortController | undefined,
          generation = 0,
          raster: Raster | undefined;
        let cell: [number, number] | null = null,
          pointName = "Select a site or map point";
        let detached = () => {};
        const hidden = new Map<
          string,
          import("maplibre-gl").VisibilitySpecification | undefined
        >();
        function suppress() {
          const map = context.basemap.getMap();
          if (!map) return;
          for (const id of ["weather-cloud", "weather-fog"])
            if (map.getLayer(id)) {
              if (!hidden.has(id))
                hidden.set(id, map.getLayoutProperty(id, "visibility"));
              if (map.getLayoutProperty(id, "visibility") !== "none")
                map.setLayoutProperty(id, "visibility", "none");
            }
        }
        function point() {
          status.textContent = raster
            ? `${pointName} · ${context.getSelection().validUTC} · ${cell ? formatValue(select.value as Field, sampleRaster(raster, ...cell)) : "Unknown point"}`
            : "Data unavailable";
        }
        async function update(s: Readonly<Selection>) {
          controller?.abort();
          controller = new AbortController();
          const epoch = ++generation;
          raster = undefined;
          layer.clear();
          legend.textContent = "Unknown";
          if (context.app.dataset.replayMode || s.source === "retained-m1") {
            status.textContent = "Unavailable in M1 replay";
            return;
          }
          suppress();
          status.textContent = "Loading simulated field…";
          const field = select.value as Field;
          definition.textContent = cloudDescriptors.find(
            (d) => d[0] === field,
          )![2];
          try {
            const scenario = [
              "coastal",
              "A",
              "coastal-fog",
              "coastal-band-01",
            ].includes(s.scenario)
              ? "A"
              : ["inland", "B"].includes(s.scenario)
                ? "B"
                : null;
            if (!scenario) throw Error("Unsupported scenario");
            const result = await client.raster(
              scenario,
              frameForUTC(s.validUTC ?? ""),
              field,
              0,
              controller.signal,
            );
            if (epoch !== generation) return;
            raster =
              mask.checked && field === "cloud_middle"
                ? { ...result, validity: new Uint8Array(65536) }
                : result;
            const style = fieldStyle(field);
            legend.textContent =
              mask.checked && field === "cloud_middle"
                ? "Unknown · middle deck masked"
                : style.legend;
            point();
            try {
              layer.show(raster, style);
            } catch {
              status.textContent +=
                " · Rendering unavailable (point data retained)";
            }
          } catch (error) {
            if (epoch === generation)
              status.textContent = `Data unavailable · ${String(error)}`;
          }
        }
        const bind = () => {
          detached();
          const map = context.basemap.getMap();
          if (!map) return;
          const click = (event: {
            lngLat: { lng: number; lat: number };
            originalEvent: MouseEvent;
          }) => {
            if (
              (event.originalEvent.target as Element)?.closest(".site-marker")
            )
              return;
            cell = cellForCoordinate(event.lngLat.lng, event.lngLat.lat);
            pointName = "Map point";
            point();
          };
          map.on("click", click);
          map.on("styledata", suppress);
          detached = () => {
            map.off("click", click);
            map.off("styledata", suppress);
          };
          void update(context.getSelection());
        };
        bind();
        context.app.addEventListener("mapstate", bind);
        const unsubscribe = context.subscribe((s) => {
          cell =
            s.site === "st-johns"
              ? [234, 198]
              : s.site === "whitbourne"
                ? [209, 204]
                : null;
          pointName = s.site ?? "Select a site or map point";
          void update(s);
        });
        select.onchange = mask.onchange = () =>
          void update(context.getSelection());
        return () => {
          generation++;
          controller?.abort();
          unsubscribe();
          detached();
          context.app.removeEventListener("mapstate", bind);
          layer.dispose();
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
