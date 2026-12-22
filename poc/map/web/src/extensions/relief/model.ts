import {
  ridgeGrid,
  solveSection,
  type HeightGrid,
  type RayParameters,
} from "../section/model";
export type Point = [number, number, number];
/** Independent invented experiment: north ridge retained, an east ridge added. */
export function reliefGrid(gap = false): HeightGrid {
  return {
    ...ridgeGrid,
    rows: ridgeGrid.rows.map((row, y) =>
      Array.from({ length: 31 }, (_, x) => {
        const z = row[x] ?? (y === 20 ? 11 : 0);
        return gap && (x === 15 || y === 15) ? null : x === 20 ? 11 : z;
      }),
    ),
  };
}
export function mesh(grid: HeightGrid): Point[][] {
  const faces: Point[][] = [];
  for (let y = 0; y < grid.rows.length - 1; y++)
    for (let x = 0; x < grid.rows[y].length - 1; x++) {
      const cells = [
        [x, y],
        [x + 1, y],
        [x + 1, y + 1],
        [x, y + 1],
      ];
      if (
        cells.some(
          ([a, b]) =>
            grid.rows[b]?.[a] == null || !Number.isFinite(grid.rows[b][a]),
        )
      )
        continue;
      faces.push(
        cells.map(([a, b]) => [
          grid.originEastM + a * grid.cellM,
          grid.originNorthM + b * grid.cellM,
          grid.rows[b][a]!,
        ]),
      );
    }
  return faces;
}
export function project(
  [x, y, z]: Point,
  yaw: number,
  tilt: number,
  exaggeration: number,
): Point {
  const a = (yaw * Math.PI) / 180,
    b = (tilt * Math.PI) / 180;
  const horizontal = x * Math.cos(a) - y * Math.sin(a),
    depth = x * Math.sin(a) + y * Math.cos(a);
  return [
    220 + horizontal,
    210 - depth * Math.sin(b) - z * exaggeration * Math.cos(b),
    depth * Math.cos(b) - z * exaggeration * Math.sin(b),
  ];
}
/** Prefix results preserve readable samples without interpolating across unknown cells. */
export function sampleRay(grid: HeightGrid, ray: RayParameters) {
  if (!(ray.stepM > 0 && ray.rangeM > 0) || ray.rangeM / ray.stepM > 1000)
    return [];
  return Array.from({ length: Math.ceil(ray.rangeM / ray.stepM) }, (_, i) => {
    const distanceM = Math.min((i + 1) * ray.stepM, ray.rangeM);
    const result = solveSection(grid, { ...ray, rangeM: distanceM });
    return {
      distanceM,
      elevationM:
        result.status === "computed" ? result.samples.at(-1)!.elevationM : null,
    };
  });
}
