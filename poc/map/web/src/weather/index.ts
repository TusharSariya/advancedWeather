import type { Map as LibreMap } from "maplibre-gl";
import type { Frame, Renderer, Ticket } from "../frames";

export const corners: [
  [number, number],
  [number, number],
  [number, number],
  [number, number],
] = [
  [-60.5, 51.85],
  [-52, 51.85],
  [-52, 46.25],
  [-60.5, 46.25],
];
const mercator = (latitude: number) =>
  Math.log(Math.tan(Math.PI / 4 + (latitude * Math.PI) / 360));
const north = mercator(51.85),
  south = mercator(46.25);
export function cellCentre(column: number, row: number): [number, number] {
  return [
    -60.5 + ((column + 0.5) * 8.5) / 256,
    ((2 * Math.atan(Math.exp(north - ((row + 0.5) * (north - south)) / 256)) -
      Math.PI / 2) *
      180) /
      Math.PI,
  ];
}
export function sample(frame: Frame, longitude: number, latitude: number) {
  if (
    !Number.isFinite(longitude) ||
    !Number.isFinite(latitude) ||
    longitude < -60.5 ||
    longitude >= -52 ||
    latitude > 51.85 ||
    latitude <= 46.25
  )
    return { state: "outside-coverage" as const };
  const column = Math.floor(((longitude + 60.5) / 8.5) * 256);
  const row = Math.floor(
    ((north - mercator(latitude)) / (north - south)) * 256,
  );
  const index = row * 256 + column;
  return {
    state: "inside" as const,
    column,
    row,
    cloud: frame.cloud[index] === 255 ? null : frame.cloud[index],
    fog: frame.fog[index] === 255 ? null : Boolean(frame.fog[index]),
    cloudUnit: "percent",
    fogUnit: "boolean",
    validTime: frame.validTime,
  };
}
export const legend = {
  cloud: "Simulated cloud fraction: transparent 0% to pale blue-white 100%",
  fog: "Simulated fog flag: amber hatching",
  missing: "Unknown: grey crosshatching (each plane independent)",
};
export type Plane = "cloud" | "fog";
export function raster(
  frame: Frame,
  plane: Plane,
): Uint8ClampedArray<ArrayBuffer> {
  // Four texture pixels per cell make categorical hatching visible without interpolation.
  const size = 1024,
    pixels = new Uint8ClampedArray(size * size * 4);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      const value = frame[plane][Math.floor(y / 4) * 256 + Math.floor(x / 4)];
      const offset = (y * size + x) * 4;
      const missing = value === 255;
      pixels[offset] = missing ? 145 : plane === "cloud" ? 215 : 245;
      pixels[offset + 1] = missing ? 145 : plane === "cloud" ? 235 : 174;
      pixels[offset + 2] = missing ? 145 : plane === "cloud" ? 250 : 55;
      pixels[offset + 3] = missing
        ? (x + y) % 4 === 0 || (x - y) % 4 === 0
          ? 230
          : 90
        : plane === "cloud"
          ? Math.round(value * 2.55)
          : value === 1 && (x + y) % 4 < 2
            ? 230
            : 0;
    }
  return pixels;
}
/** One renderer per map/style lifetime. Call hide on any basemap loss. */
export class WeatherRenderer implements Renderer {
  readonly instance: object;
  private epoch = 0;
  private ticket: Ticket | null = null;
  private shown = false;
  private settings = {
    cloud: { visible: true, opacity: 1 },
    fog: { visible: true, opacity: 1 },
  };
  private canvases = new Map<Plane, HTMLCanvasElement>();
  constructor(
    private map: LibreMap,
    private before?: string,
  ) {
    this.instance = map;
    map.on("style.load", this.invalidate);
    map.getCanvas().addEventListener("webglcontextlost", this.invalidate);
  }
  private invalidate = () => this.hide();
  dispose() {
    this.hide();
    this.map.off("style.load", this.invalidate);
    this.map
      .getCanvas()
      .removeEventListener("webglcontextlost", this.invalidate);
    for (const plane of ["cloud", "fog"] as const) {
      const id = `weather-${plane}`;
      if (this.map.getLayer(id)) this.map.removeLayer(id);
      if (this.map.getSource(id)) this.map.removeSource(id);
    }
    this.canvases.clear();
  }
  hide() {
    this.epoch++;
    this.ticket = null;
    this.shown = false;
    for (const plane of ["cloud", "fog"] as const)
      if (this.map.getLayer(`weather-${plane}`))
        this.map.setLayoutProperty(`weather-${plane}`, "visibility", "none");
  }
  async prepare(frame: Frame, ticket: Ticket): Promise<Ticket> {
    this.hide();
    const epoch = this.epoch;
    if (
      ticket.map !== this.instance ||
      ticket.scene !== frame.scene ||
      ticket.index !== frame.index
    )
      throw Error("Invalid weather ticket");
    const images = (["cloud", "fog"] as const).map((plane) => ({
      plane,
      pixels: raster(frame, plane),
    }));
    await Promise.resolve();
    if (epoch !== this.epoch) throw Error("Obsolete weather raster");
    this.map.setPitch(0);
    this.map.setBearing(0);
    for (const { plane, pixels } of images) {
      const id = `weather-${plane}`;
      let canvas = this.canvases.get(plane);
      if (!canvas) {
        canvas = document.createElement("canvas");
        canvas.width = canvas.height = 1024;
        this.canvases.set(plane, canvas);
      }
      canvas
        .getContext("2d")!
        .putImageData(new ImageData(pixels, 1024, 1024), 0, 0);
      // Recreate the source to invalidate MapLibre's cached canvas texture on every frame.
      if (this.map.getLayer(id)) this.map.removeLayer(id);
      if (this.map.getSource(id)) this.map.removeSource(id);
      this.map.addSource(id, {
        type: "canvas",
        canvas,
        coordinates: corners,
        animate: false,
      });
      this.map.addLayer(
        {
          id,
          type: "raster",
          source: id,
          layout: { visibility: "none" },
          paint: {
            "raster-resampling": "nearest",
            "raster-fade-duration": 0,
            "raster-opacity": this.settings[plane].opacity,
          },
        },
        this.before,
      );
    }
    this.ticket = ticket;
    return ticket;
  }
  reveal(ticket: Ticket) {
    if (this.ticket !== ticket) throw Error("Obsolete weather reveal");
    this.shown = true;
    this.apply();
  }
  setLayer(plane: Plane, visible: boolean, opacity: number) {
    if (!Number.isFinite(opacity) || opacity < 0 || opacity > 1)
      throw RangeError("Opacity");
    this.settings[plane] = { visible, opacity };
    this.apply();
  }
  private apply() {
    for (const plane of ["cloud", "fog"] as const) {
      const id = `weather-${plane}`,
        setting = this.settings[plane];
      if (this.map.getLayer(id)) {
        this.map.setLayoutProperty(
          id,
          "visibility",
          this.shown && setting.visible ? "visible" : "none",
        );
        this.map.setPaintProperty(id, "raster-opacity", setting.opacity);
      }
    }
    this.map.triggerRepaint();
  }
}

/** Selection is geographic and survives frame changes; values always come from bytes. */
export class WeatherSelection {
  coordinates: [number, number] | null = null;
  select(longitude: number, latitude: number) {
    this.coordinates = [longitude, latitude];
  }
  read(frame: Frame | null) {
    return frame && this.coordinates
      ? sample(frame, ...this.coordinates)
      : { state: "unavailable" as const };
  }
}
