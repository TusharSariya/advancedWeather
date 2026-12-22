import { setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
setWorkerUrl(workerUrl);
import { Map, Marker, type StyleSpecification } from "maplibre-gl";
export const sites = [
  {
    id: "st-johns",
    name: "St. John’s",
    coordinates: [-52.71, 47.56] as [number, number],
  },
  {
    id: "whitbourne",
    name: "Whitbourne",
    coordinates: [-53.55, 47.42] as [number, number],
  },
];
export type MapState = "loading" | "ready" | "unavailable";
export function createBasemap(
  container: HTMLElement,
  options: {
    style?: string | StyleSpecification;
    fail?: string;
    onState: (state: MapState) => void;
    onSelect: (site: (typeof sites)[number]) => void;
  },
) {
  let map: Map | undefined,
    generation = 0,
    timer: ReturnType<typeof setTimeout>;
  let state: MapState = "loading";
  const publish = (value: MapState) => {
    state = value;
    options.onState(value);
  };
  const fit = () => {
    const desired =
      container.clientWidth <= 600
        ? { top: 155, bottom: 335, left: 35, right: 55 }
        : { top: 90, bottom: 155, left: 40, right: 80 };
    const vertical = Math.min(
      1,
      Math.max(0, container.clientHeight - 100) /
        (desired.top + desired.bottom),
    );
    const horizontal = Math.min(
      1,
      Math.max(0, container.clientWidth - 100) / (desired.left + desired.right),
    );
    map?.fitBounds(
      [
        [-60.5, 46.25],
        [-52, 51.85],
      ],
      {
        padding: {
          top: desired.top * vertical,
          bottom: desired.bottom * vertical,
          left: desired.left * horizontal,
          right: desired.right * horizontal,
        },
        duration: 0,
      },
    );
  };
  const unavailable = () => {
    clearTimeout(timer);
    publish("unavailable");
    if (map) map.getContainer().style.visibility = "hidden";
  };
  function start() {
    generation++;
    const current = generation;
    clearTimeout(timer);
    map?.remove();
    map = undefined;
    container.style.visibility = "visible";
    publish("loading");
    timer = setTimeout(unavailable, 10000);
    try {
      if (options.fail === "renderer") throw Error("Fixture renderer failure");
      if (options.fail === "timeout") return;
      map = new Map({
        container,
        style: options.style ?? "https://tiles.openfreemap.org/styles/dark",
        center: [-56, 49],
        zoom: 5,
        bearing: 0,
        pitch: 0,
        maxPitch: 0,
        renderWorldCopies: false,
        dragRotate: false,
        touchPitch: false,
        attributionControl: false,
      });
      map.touchZoomRotate.disableRotation();
      map.keyboard.disableRotation();
      map.on("rotate", () => {
        if (map?.getBearing()) map.setBearing(0);
      });
      map.on("style.load", () => {
        // Adjust only known basemap paint types before downstream weather registration.
        for (const layer of map?.getStyle()?.layers ?? []) {
          if (layer.type === "background")
            map?.setPaintProperty(layer.id, "background-color", "#263b4b");
          if (
            layer.type === "fill" &&
            "source-layer" in layer &&
            layer["source-layer"] === "water"
          )
            map?.setPaintProperty(layer.id, "fill-color", "#101e2b");
          if (layer.type === "symbol" && layer.layout?.["text-field"]) {
            map?.setPaintProperty(layer.id, "text-color", "#c1d0d8");
            map?.setPaintProperty(layer.id, "text-halo-color", "#142533");
          }
        }
        map?.setPitch(0);
        map?.setBearing(0);
      });
      map.on("load", () => {
        if (current !== generation || state === "unavailable") return;
        clearTimeout(timer);
        publish("ready");
      });
      map.on("error", (event) => {
        if (
          current === generation &&
          (!map?.isStyleLoaded() || !("sourceId" in event))
        )
          unavailable();
      });
      map.getCanvas().addEventListener("webglcontextlost", () => {
        if (current === generation) unavailable();
      });
      fit();
      for (const site of sites) {
        const button = document.createElement("button");
        button.className = `site-marker marker-${site.id}`;
        button.setAttribute("aria-label", `Select ${site.name}`);
        button.textContent = site.id === "st-johns" ? "01" : "02";
        button.onclick = () => options.onSelect(site);
        new Marker({
          element: button,
          offset: site.id === "st-johns" ? [0, -20] : [0, 20],
        })
          .setLngLat(site.coordinates)
          .addTo(map);
      }
    } catch {
      unavailable();
    }
  }
  start();
  return {
    retry: start,
    fit,
    getMap: () => (state === "ready" ? map : undefined),
    getState: () => state,
    getGeneration: () => generation,
    labelLayer: () =>
      map?.getStyle()?.layers?.find((layer) => layer.type === "symbol")?.id,
    select: (id: string) => {
      const site = sites.find((s) => s.id === id);
      if (site) options.onSelect(site);
    },
    zoom: (amount: number) =>
      map?.zoomTo(map.getZoom() + amount, { duration: 0 }),
    destroy: () => {
      generation++;
      clearTimeout(timer);
      map?.remove();
      map = undefined;
    },
    fail: unavailable,
  };
}
