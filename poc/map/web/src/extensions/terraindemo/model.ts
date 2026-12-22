import { getProfile, getComparison, samplePair } from "../horizon/model";
import { defaultRay, solveSection } from "../section/model";
import { reliefGrid } from "../relief/model";
import { evaluateSectors } from "../obstacles/model";
export function terrainEvidence(
  site: string | null,
  utc: string | null,
  height = 1,
  gap = false,
  enabled = ["building", "vegetation", "light"],
  target: string | null = "jupiter",
) {
  const profile = getProfile(site),
    track = getComparison(site, utc, target);
  const bearing = track ? Number(track.azimuth_deg) : null;
  const altitude = track ? Number(track.elevation_deg) : null;
  const masked =
    profile && gap
      ? {
          ...profile,
          samples: profile.samples.map((s) =>
            s.bearing === 90 ? { ...s, altitude: null } : s,
          ),
        }
      : profile;
  const pair = masked && bearing !== null ? samplePair(masked, bearing) : null;
  const terrain = pair
    ? pair.left.altitude! +
      pair.fraction * (pair.right.altitude! - pair.left.altitude!)
    : null;
  const ray = {
    ...defaultRay,
    instrumentHeightM: height,
    bearingDeg: bearing ?? NaN,
  };
  const grid = reliefGrid(gap),
    section = solveSection(grid, ray);
  return {
    site,
    utc,
    bearing,
    altitude,
    profile: masked,
    pair,
    terrain,
    margin: terrain !== null && altitude !== null ? altitude - terrain : null,
    ray,
    grid,
    section,
    syntheticMargin:
      section.status === "computed" && altitude !== null
        ? altitude - section.highest.angleDeg
        : null,
    layers: evaluateSectors(bearing, altitude, enabled),
    actualClearance: "unknown" as const,
    heightCompatibility: "unverified" as const,
    releaseUTC: null,
    availabilityUTC: null,
  };
}
