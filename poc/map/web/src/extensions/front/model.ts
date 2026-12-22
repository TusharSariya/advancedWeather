import { Replay, CUTOFF, type Preset } from "../presets/replay";
import { preset } from "../presets/fixtures";
import type { Raster } from "../cloud/raster";
export interface Change {
  scenario: string;
  member: string;
  c: number;
  r: number;
  before: number | null;
  after: number | null;
}
export function leadingColumn(frame: number, hold = false): number {
  if (!Number.isInteger(frame) || frame < 0 || frame > 18)
    throw Error("Unsupported frame");
  const p: Preset = preset("front");
  p.events = Array.from({ length: 19 }, (_, i) => ({
    ...p.events[0],
    id: `front-${i}`,
    at: new Date(Date.parse(CUTOFF) + i * 900000).toISOString(),
    value: i,
    expected: i,
  }));
  const replay = new Replay(p, { mode: "development", enabled: true });
  const s = replay.advanceTo(
    new Date(Date.parse(CUTOFF) + (hold ? 6 : frame) * 900000).toISOString(),
  );
  return 220 + Number(Object.values(s.state)[0]);
}
export function overlay(base: Raster, frame: number, hold = false): Raster {
  const col = leadingColumn(frame, hold);
  const values = base.values.slice(),
    validity = base.validity.slice();
  // Synthetic ten-row band, independent of the coastal reference cell.
  for (let r = 180; r < 190; r++)
    for (let c = col - 2; c <= col; c++) {
      values[r * 256 + c] = 100;
      validity[r * 256 + c] = 1;
    }
  return { ...base, values, validity };
}
export function changes(
  previous: Raster | undefined,
  next: Raster,
  scenario: string,
): Change[] {
  if (!previous) return [];
  const result: Change[] = [];
  for (let i = 0; i < 65536; i++) {
    const before = previous.validity[i] ? previous.values[i] : null;
    const after = next.validity[i] ? next.values[i] : null;
    if (before !== after)
      result.push({
        scenario,
        member: scenario === "A" ? "a" : "b",
        c: i % 256,
        r: Math.floor(i / 256),
        before,
        after,
      });
  }
  return result;
}
