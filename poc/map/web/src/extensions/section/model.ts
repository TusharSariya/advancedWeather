/** Metric, synthetic terrain only. Never accept a PVGIS angular profile here. */
export interface HeightGrid {
  datum: string;
  cellM: number;
  originEastM: number;
  originNorthM: number;
  rows: (number | null)[][];
}
export interface RayParameters {
  datum: string;
  eastM: number;
  northM: number;
  bearingDeg: number;
  rangeM: number;
  stepM: number;
  instrumentHeightM: number;
}
export interface SectionSample { distanceM: number; elevationM: number; angleDeg: number }
export type SectionResult = { status: 'computed'; groundM: number; instrumentM: number; samples: SectionSample[]; highest: SectionSample } | { status: 'unknown'; reason: string };
export const DATUM = 'SYNTHETIC-LOCAL-ZERO-v1';
export const ridgeGrid: HeightGrid = {
  datum: DATUM, cellM: 10, originEastM: -100, originNorthM: -100,
  rows: Array.from({ length: 31 }, (_, row) => Array.from({ length: 21 }, () => row === 20 ? 11 : 0)),
};
export const defaultRay: RayParameters = { datum: DATUM, eastM: 0, northM: 0, bearingDeg: 0, rangeM: 150, stepM: 10, instrumentHeightM: 1 };
export function solveSection(grid: HeightGrid, ray: RayParameters): SectionResult {
  const unknown = (reason: string): SectionResult => ({ status: 'unknown', reason });
  if (!grid.datum || grid.datum !== ray.datum) return unknown('Conflicting or missing vertical datum');
  if (![grid.cellM, grid.originEastM, grid.originNorthM, ...Object.values(ray).filter(v => typeof v === 'number')].every(Number.isFinite) || grid.cellM <= 0 || ray.rangeM <= 0 || ray.stepM <= 0 || ray.instrumentHeightM < 0 || ray.rangeM / ray.stepM > 10000) return unknown('Invalid height, grid or positive range/step');
  const cell = (east: number, north: number) => {
    const column = Math.round((east - grid.originEastM) / grid.cellM);
    const row = Math.round((north - grid.originNorthM) / grid.cellM);
    const value = grid.rows[row]?.[column];
    return typeof value === 'number' && Number.isFinite(value) ? value : null;
  };
  const groundM = cell(ray.eastM, ray.northM);
  if (groundM === null) return unknown('Missing observer cell');
  const instrumentM = groundM + ray.instrumentHeightM;
  const radians = ray.bearingDeg * Math.PI / 180;
  const samples: SectionSample[] = [];
  for (let i = 1; i <= Math.ceil(ray.rangeM / ray.stepM); i++) {
    const distanceM = Math.min(i * ray.stepM, ray.rangeM);
    const elevationM = cell(ray.eastM + Math.sin(radians) * distanceM, ray.northM + Math.cos(radians) * distanceM);
    if (elevationM === null) return unknown(`Missing terrain cell at ${distanceM} m`);
    samples.push({ distanceM, elevationM, angleDeg: Math.atan2(elevationM - instrumentM, distanceM) * 180 / Math.PI });
  }
  return { status: 'computed', groundM, instrumentM, samples, highest: samples.reduce((a, b) => a.angleDeg >= b.angleDeg ? a : b) };
}
/** Shared immutable snapshots for section/3D consumers. No site or clock override. */
export function createRaySelection(initial: RayParameters = defaultRay) {
  let ray = { ...initial };
  const listeners = new Set<(ray: Readonly<RayParameters>) => void>();
  return {
    get: () => ({ ...ray }),
    set(patch: Partial<RayParameters>) { ray = { ...ray, ...patch }; for (const fn of listeners) fn({ ...ray }); },
    subscribe(fn: (ray: Readonly<RayParameters>) => void) { listeners.add(fn); fn({ ...ray }); return () => { listeners.delete(fn); }; },
  };
}
export const sectionSelection = createRaySelection();
