import type { Selection } from '../api';
export const localTime = (utc: string) => new Date(utc).toLocaleString('en-CA', { timeZone: 'America/St_Johns', hour12: false });
export const coverage = ['2027-01-10T00:00:00Z', '2027-01-10T04:30:00Z'] as const;
export const suppliedEvents = [
  { name: 'Rise', utc: '2027-01-10T00:30:00Z' },
  { name: 'Meridian transit', utc: '2027-01-10T02:30:00Z' },
  { name: 'Set', utc: '2027-01-10T04:00:00Z' },
];
export function eventState(utc: string | null) {
  if (!utc || !Number.isFinite(Date.parse(utc))) return 'Unavailable';
  return Date.parse(utc) < Date.parse(coverage[0]) || Date.parse(utc) > Date.parse(coverage[1]) ? 'Outside window' : 'Supplied simulated event';
}
/** Stable handoff to site comparison. No new time, probability, or observation claim. */
export function skySelection(selection: Readonly<Selection>) {
  return { site: selection.site, target: selection.target ?? 'jupiter', validUTC: selection.validUTC,
    cutoffUTC: selection.cutoff, releaseUTC: null, availableUTC: null };
}
export function illustrativeWindow(missingBracket = false) {
  return missingBracket ? 'Unavailable: missing crossing bracket; no continuous visibility claim.' :
    'Simulated above-20° interval: 2027-01-09 21:30 to 2027-01-10 00:00 America/St_Johns. Supplied illustrative boundaries, not derived from the computed Jupiter track; no uncertainty model supplied.';
}
