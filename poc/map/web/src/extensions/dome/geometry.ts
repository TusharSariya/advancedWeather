export interface DomeRecord { site: string; target: string; validUTC: string; azimuthDeg: number; altitudeDeg: number; evidence: 'computed' | 'simulated'; provenance?: string; }
export function project(azimuthDeg: number, altitudeDeg: number) {
  if (!Number.isFinite(azimuthDeg) || !Number.isFinite(altitudeDeg) || Math.abs(altitudeDeg) > 90) throw Error('Invalid angle');
  if (altitudeDeg < 0) return null;
  const radius = 140 * (90 - altitudeDeg) / 90;
  const angle = azimuthDeg * Math.PI / 180;
  return { x: 170 + radius * Math.sin(angle), y: 170 - radius * Math.cos(angle) };
}
export function trajectory(records: (DomeRecord | null)[]) {
  let previous: DomeRecord | null = null;
  return records.map(record => {
    const point = record && project(record.azimuthDeg, record.altitudeDeg);
    if (!point) { previous = null; return ''; }
    const command = previous && Date.parse(record!.validUTC) - Date.parse(previous.validUTC) === 1800000 ? 'L' : 'M';
    previous = record;
    return `${command}${point.x},${point.y}`;
  }).join(' ');
}
export type SelectedRay = DomeRecord | null;
export type DomeOverlay = (layer: SVGGElement, ray: SelectedRay) => void | (() => void);
const overlays = new Set<DomeOverlay>();
export function registerDomeOverlay(overlay: DomeOverlay) { overlays.add(overlay); return () => { overlays.delete(overlay); }; }
export function renderOverlays(layer: SVGGElement, ray: SelectedRay) {
  const cleanups = [...overlays].map(overlay => overlay(layer, ray));
  return () => cleanups.forEach(cleanup => cleanup?.());
}
