import type { Field } from "../fields/client";
import type { RasterStyle } from "./raster";
export const cloudDescriptors = [
  [
    "cloud_low",
    "Low cloud",
    "Low deck fraction; simulated layer, height unspecified",
  ],
  [
    "cloud_middle",
    "Middle cloud",
    "Middle deck fraction; simulated layer, height unspecified",
  ],
  [
    "cloud_high",
    "High cloud",
    "High deck fraction; simulated layer, height unspecified",
  ],
  ["cloud_total", "Total cloud", "Total column fraction; decks may overlap"],
  ["fog", "Fog", "Categorical surface flag; not a visibility measurement"],
  ["visibility", "Visibility", "Horizontal surface visibility in km"],
] as const;
export function formatValue(field: Field, value: number | null) {
  return value === null
    ? "Unknown"
    : field === "fog"
      ? value === 1
        ? "Present"
        : "Absent"
      : `${Number(value.toFixed(1))} ${field === "visibility" ? "km" : "%"}`;
}
export function fieldStyle(field: Field): RasterStyle {
  return {
    legend:
      field === "fog"
        ? "Absent: dark • Present: striped gold • Unknown: checkerboard"
        : field === "visibility"
          ? "0–1 km dark • 1–10 km blue • 10–50 km pale • Unknown: checkerboard"
          : "0–25% dark • 25–75% blue • 75–100% pale • Unknown: checkerboard",
    color(v, c, r) {
      if (v === null)
        return (c + r) % 2 ? [110, 110, 110, 220] : [40, 40, 40, 220];
      if (field === "fog")
        return v === 1
          ? (c + r) % 3
            ? [230, 190, 70, 220]
            : [90, 65, 20, 220]
          : [25, 60, 65, 190];
      const fraction = field === "visibility" ? v / 50 : v / 100;
      return fraction < (field === "visibility" ? 0.02 : 0.25)
        ? [30, 65, 90, 210]
        : fraction < (field === "visibility" ? 0.2 : 0.75)
          ? [70, 135, 185, 210]
          : [200, 220, 235, 210];
    },
  };
}
