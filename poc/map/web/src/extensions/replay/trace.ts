export const REPLAY_SCENE = "jupiter-trip-m1";
export interface ReplayOption {
  option: string; site: string; usable_minutes: number | null;
  success: boolean | null; reason: string; ready: string;
  departure: string; latest_end: string; usable_intervals: string[][];
}
export interface Replay {
  version: 1; scene: string; target: string;
  site_aliases: Record<string, string>;
  success_rule: { continuous_minutes: number };
  assumptions: Record<string, number | string>;
  provenance: string;
  retained: { ensemble_sha256: string; trace: {
    synthetic: boolean; timezone: string; decision_utc: string;
    forecast_selection: { selected: string }; conditions: string;
    options: ReplayOption[]; cases: Record<string, ReplayOption>;
    [key: string]: unknown;
  } };
}
export function validateReplay(value: Replay): Replay {
  if (value?.version !== 1 || value.scene !== REPLAY_SCENE ||
      value.retained?.trace?.options?.length !== 3 || !value.retained.trace.synthetic)
    throw Error("Unsupported version, mixed scene or absent retained trace");
  return deepFreeze(value);
}
function deepFreeze<T>(value: T): T {
  if (value && typeof value === "object") {
    Object.values(value).forEach(deepFreeze);
    Object.freeze(value);
  }
  return value;
}
export async function loadReplay(signal?: AbortSignal): Promise<Replay> {
  const response = await fetch(`/api/extensions/v1/replay?scene=${REPLAY_SCENE}&version=1`, { signal });
  if (!response.ok) throw Error("Retained replay unavailable");
  return validateReplay(await response.json());
}
