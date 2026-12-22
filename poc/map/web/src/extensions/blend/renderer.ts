import type { ExtensionContext } from "../api";
import { mountRaster, type Raster, type RasterStyle } from "../cloud/raster";
import { fieldStyle } from "../cloud/model";
import { ids, type BlendId, type BlendState } from "./model";
export const windStyle: RasterStyle = {
  legend:
    "Surface speed: teal <5 · blue <15 · gold ≥15 m/s · unknown transparent",
  color: (v) =>
    v === null
      ? [0, 0, 0, 0]
      : v < 5
        ? [30, 150, 130, 255]
        : v < 15
          ? [60, 120, 230, 255]
          : [240, 190, 60, 255],
};
export function blendStyle(id: BlendId) {
  return id === "wind" ? windStyle : fieldStyle(id);
}
/** Fixed bottom-to-top order; labels remain above all fields. */
export function mountBlendRenderer(
  context: ExtensionContext,
  prefix = "blend",
) {
  const layers = Object.fromEntries(
    ids.map((id) => [id, mountRaster(context, `${prefix}-${id}`)]),
  ) as Record<BlendId, ReturnType<typeof mountRaster>>;
  const clear = () => ids.forEach((id) => layers[id].clear());
  return {
    clear,
    dispose: clear,
    show(state: BlendState, data: Partial<Record<BlendId, Raster>>) {
      clear();
      for (const id of ids)
        if (state[id].visible && state[id].opacity > 0 && data[id])
          layers[id].show(data[id]!, {
            ...blendStyle(id),
            opacity: state[id].opacity,
          });
    },
  };
}
