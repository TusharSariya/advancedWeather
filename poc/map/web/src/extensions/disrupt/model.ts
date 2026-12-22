import { computeTrip } from "../tripdemo/model";
import { BASELINE } from "../timeline/model";
import { preset } from "../presets/fixtures";
import { Replay as Clock } from "../presets/replay";
import { validateReplay, type Replay } from "../replay/trace";
export interface Overrides {
  delay: boolean;
  obstacle: "clear" | "blocked" | "unknown";
}
export const initial = (): Overrides => ({ delay: false, obstacle: "clear" });
export function compare(replay: Replay, overrides: Overrides) {
  validateReplay(replay);
  const before = computeTrip(BASELINE);
  const trace = replay.retained.trace;
  if (
    replay.target !== "jupiter" ||
    replay.success_rule.continuous_minutes !== 10 ||
    replay.site_aliases["st-johns"] !== "stjohns" ||
    replay.site_aliases.whitbourne !== "whitbourne" ||
    Date.parse(trace.decision_utc) !== Date.parse("2027-01-10T00:00:00Z") ||
    trace.forecast_selection.selected !== "A"
  )
    throw Error("Incompatible retained replay");
  for (const [i, id] of ["home", "now", "later"].entries()) {
    const row = trace.options.find((o) => o.option === id);
    if (
      !row ||
      row.usable_minutes !== before[i].usableMinutes ||
      row.success !== before[i].success
    )
      throw Error("Retained baseline mismatch");
  }
  if (
    typeof overrides.delay !== "boolean" ||
    !["clear", "blocked", "unknown"].includes(overrides.obstacle)
  )
    throw Error("Unsupported override");
  const delayClock = new Clock(preset("delay"), {
    mode: "development",
    enabled: true,
  });
  const obstaclePreset = preset("blocked");
  obstaclePreset.events.forEach((event) => {
    event.site = "whitbourne";
  });
  const blockedClock = new Clock(obstaclePreset, {
    mode: "development",
    enabled: true,
  });
  const delaySnapshot = delayClock.advanceTo("2027-01-10T01:00:00.000Z");
  const blockedSnapshot = blockedClock.advanceTo("2027-01-10T00:00:00.000Z");
  const delay = overrides.delay
    ? Number(Object.values(delaySnapshot.state)[0])
    : 0;
  const blocked =
    overrides.obstacle === "blocked" &&
    Object.values(blockedSnapshot.state)[0] === true;
  const after = computeTrip({ ...BASELINE, delay }).map((row) => {
    if (row.id === "home") return { ...row, clearance: "clear" };
    const clearance = overrides.obstacle;
    const usableMinutes =
      clearance === "unknown" ? null : blocked ? 0 : row.usableMinutes;
    return {
      ...row,
      clearance,
      usableMinutes,
      extraMinutes: usableMinutes === null ? null : usableMinutes - 20,
      success: usableMinutes === null ? null : usableMinutes >= 10,
      binding:
        clearance === "unknown"
          ? "Local clearance unknown; outcome unknown."
          : blocked
            ? "Synthetic obstacle blocks the full target window."
            : row.binding,
    };
  });
  return {
    identity: {
      scenario: "coastal",
      member: "a",
      target: "jupiter",
      home: "st-johns",
      away: "whitbourne",
    },
    before,
    after,
    delaySnapshot,
    blockedSnapshot,
  };
}
