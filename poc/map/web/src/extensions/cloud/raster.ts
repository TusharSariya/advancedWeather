import type { ExtensionContext } from "../api";
import type { FieldsClient } from "../fields/client";
import type { Map as LibreMap } from "maplibre-gl";
export type Raster = Awaited<ReturnType<FieldsClient["raster"]>>;
export interface RasterStyle {
  legend: string;
  opacity?: number;
  color(
    value: number | null,
    c: number,
    r: number,
  ): [number, number, number, number];
}
export function rasterPixels(raster: Raster, style: RasterStyle) {
  const pixels = new Uint8ClampedArray(256 * 256 * 4);
  for (let i = 0; i < 65536; i++)
    pixels.set(
      style.color(
        raster.validity[i] ? raster.values[i] : null,
        i % 256,
        Math.floor(i / 256),
      ),
      i * 4,
    );
  return pixels;
}
/** One active owner per id. Caller owns data cancellation and accessible legend. */
export function mountRaster(context: ExtensionContext, id: string) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 256;
  let map: LibreMap | undefined;
  const clear = () => {
    if (map?.getLayer(id)) map.removeLayer(id);
    if (map?.getSource(id)) map.removeSource(id);
    map = undefined;
  };
  return {
    clear,
    dispose: clear,
    show(raster: Raster, style: RasterStyle) {
      clear();
      map = context.basemap.getMap();
      if (!map) throw Error("Map renderer unavailable");
      const ctx = canvas.getContext("2d");
      if (!ctx) throw Error("Canvas unavailable");
      ctx.putImageData(
        new ImageData(rasterPixels(raster, style), 256, 256),
        0,
        0,
      );
      map.addSource(id, {
        type: "canvas",
        canvas,
        animate: false,
        coordinates: [
          [-60.5, 51.85],
          [-52, 51.85],
          [-52, 46.25],
          [-60.5, 46.25],
        ],
      });
      map.addLayer(
        {
          id,
          type: "raster",
          source: id,
          paint: {
            "raster-opacity": style.opacity ?? 0.75,
            "raster-resampling": "nearest",
            "raster-fade-duration": 0,
          },
        },
        context.basemap.labelLayer(),
      );
    },
  };
}
