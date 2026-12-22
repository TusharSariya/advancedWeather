export function vector(east: number | null, north: number | null) {
  if (east === null || north === null || !Number.isFinite(east) || !Number.isFinite(north)) return null;
  const speed = Math.hypot(east, north);
  const bearing = (Math.atan2(east, north) * 180 / Math.PI + 360) % 360;
  return { east, north, speed, bearing, movement: speed === 0 ? 'Calm' : `Moving ${['north','northeast','east','southeast','south','southwest','west','northwest'][Math.round(bearing / 45) % 8]} (${bearing.toFixed(0)}° toward)` };
}
/** Geographic displacement; animation compresses 600 physical seconds into one second. */
export function advance(lon: number, lat: number, east: number, north: number, seconds: number) {
  return [lon + east * seconds * 600 / (111320 * Math.cos(lat * Math.PI / 180)), lat + north * seconds * 600 / 111320] as [number, number];
}
