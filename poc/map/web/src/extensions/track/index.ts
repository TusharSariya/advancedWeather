import type { Adapter, Selection } from "../api";

export interface TargetRecord {
  site: "st-johns" | "whitbourne";
  target: "jupiter";
  validUTC: string;
  azimuthDeg: number;
  altitudeDeg: number;
  convention: "true-north-clockwise;topocentric;AIRLESS";
  evidence: "computed";
  cadenceSeconds: 1800;
  assumedElevationM: 50;
  attribution: "NASA/JPL Horizons";
  sourceVersion: string;
  model: string;
  releaseUTC: null;
  availableUTC: null;
  receivedUTC: string;
}
export type TrackResult =
  | { status: "ready"; reason: null; record: TargetRecord }
  | { status: "unavailable"; reason: string; record: null };

export function validateTrack(data: TrackResult, selection: Readonly<Selection>): TrackResult {
  if (data.status === "unavailable" && data.record === null && typeof data.reason === "string") return data;
  const r = data.record;
  if (data.status !== "ready" || !r || r.site !== selection.site ||
      r.target !== (selection.target ?? "jupiter") ||
      Date.parse(r.validUTC) !== Date.parse(selection.validUTC ?? "") ||
      !Number.isFinite(r.azimuthDeg) || r.azimuthDeg < 0 || r.azimuthDeg >= 360 ||
      !Number.isFinite(r.altitudeDeg) || Math.abs(r.altitudeDeg) > 90 ||
      r.evidence !== "computed" || r.convention !== "true-north-clockwise;topocentric;AIRLESS" ||
      r.cadenceSeconds !== 1800 || r.assumedElevationM !== 50 ||
      r.attribution !== "NASA/JPL Horizons" || typeof r.sourceVersion !== "string" ||
      typeof r.model !== "string" || !Number.isFinite(Date.parse(r.receivedUTC)) ||
      r.releaseUTC !== null || r.availableUTC !== null) throw Error("Invalid computed track response");
  return data;
}

export function createTrackAdapter(fetcher: typeof fetch = fetch): Adapter<TrackResult> {
  return {
    id: "track",
    async load(selection, signal) {
      if (!selection.site || !selection.validUTC) return {
        version: 1, selection: { ...selection },
        data: { status: "unavailable", reason: "select a site and valid time", record: null },
      };
      const query = new URLSearchParams({ site: selection.site, validUTC: selection.validUTC, target: selection.target ?? "jupiter" });
      const response = await fetcher(`/api/extensions/v1/track/sample?${query}`, { signal });
      if (!response.ok) throw Error(`Computed track unavailable: HTTP ${response.status}`);
      return { version: 1, selection: { ...selection }, data: validateTrack(await response.json(), selection) };
    },
  };
}

// Library-only registration: consumers own rendering and request lifetime.
export default { id: "track", version: 1 as const, activate() {} };
