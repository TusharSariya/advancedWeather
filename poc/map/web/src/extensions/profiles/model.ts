import type { Selection } from "../api";
import {
  FieldsClient,
  frameForUTC,
  type Point,
  type Level,
  type Scenario,
} from "../fields/client";
export const sites = {
  "st-johns": [234, 198],
  whitbourne: [209, 204],
} as const;
export const utcForFrame = (frame: number) =>
  new Date(Date.parse("2027-01-10T00:00:00Z") + frame * 900000).toISOString();
export const localTime = (utc: string) =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(utc));
export interface ProfileEvidence {
  cell: readonly [number, number];
  scenario: Scenario;
  frame: number;
  series: (Point | null)[];
  levels: { height: Level; point: Point | null }[];
  evidence: "simulated";
  releaseUTC: null;
  actualAvailabilityUTC: null;
}
/** Individual requests preserve partial evidence when a frame or altitude is unavailable. */
export async function loadProfile(
  selection: Readonly<Selection>,
  signal: AbortSignal,
  client = new FieldsClient(),
): Promise<ProfileEvidence | null> {
  if (
    selection.source === "retained-m1" ||
    selection.scene !== "newfoundland-evening-v1" ||
    !selection.validUTC ||
    !(selection.site && selection.site in sites)
  )
    return null;
  const scenario =
    selection.scenario === "coastal-band-01" || selection.scenario === "A"
      ? "A"
      : selection.scenario === "B"
        ? "B"
        : null;
  if (!scenario) return null;
  const frame = frameForUTC(selection.validUTC);
  const cell = sites[selection.site as keyof typeof sites];
  async function sample(f: number, level: Level) {
    try {
      return await client.point(scenario!, f, cell[0], cell[1], level, signal);
    } catch (error) {
      if (signal.aborted) throw error;
      return null;
    }
  }
  const series: (Point | null)[] = [];
  for (let f = 0; f < 19; f++) series.push(await sample(f, 0));
  const levels: ProfileEvidence["levels"] = [];
  for (const height of [100, 500, 1500] as Level[])
    levels.push({ height, point: await sample(frame, height) });
  return {
    cell,
    scenario,
    frame,
    series,
    levels,
    evidence: "simulated",
    releaseUTC: null,
    actualAvailabilityUTC: null,
  };
}
/** SVG path with a new move after every unknown sample, never bridging gaps. */
export function linePath(
  values: (number | null)[],
  x: (i: number) => number,
  y: (v: number, i: number) => number,
) {
  let connected = false;
  return values
    .map((v, i) => {
      if (v === null) {
        connected = false;
        return "";
      }
      const command = connected ? "L" : "M";
      connected = true;
      return `${command}${x(i)},${y(v, i)}`;
    })
    .join(" ");
}
