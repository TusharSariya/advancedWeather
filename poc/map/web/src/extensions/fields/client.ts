/** Simulated field v2 client. No requests until explicitly called. */
export const specs = {
  cloud_low: ['%',0,100], cloud_middle: ['%',0,100], cloud_high: ['%',0,100], cloud_total: ['%',0,100],
  fog: ['flag',0,1], visibility: ['km',0,50], temperature: ['°C',-40,40], dew_point: ['°C',-50,40],
  relative_humidity: ['%',0,100], precipitation: ['mm/h',0,30], wind_east: ['m/s',-50,50],
  wind_north: ['m/s',-50,50], transparency: ['index',0,1], seeing: ['arcsec',.3,8],
  aerosol_optical_depth: ['1',0,3], smoke: ['flag',0,1],
} as const;
export type Field = keyof typeof specs;
export type Scenario = 'A' | 'B';
export type Level = 0 | 100 | 500 | 1500;
export interface Point {
  version: 2; simulated: true; scenario: Scenario; frame: number; valid_utc: string;
  c: number; r: number; level_m_agl: Level;
  values: Record<Field, number | null>; validity: Record<Field, boolean>;
}
export interface Slice {
  version: 2; simulated: true; scenario: Scenario; frame: number; field: Field;
  valid_utc: string; release_utc: null; actual_availability_utc: null;
  level_m_agl: Level; unit: string; range: number[]; byte_count: number; sha256: string;
  encoding: string; grid: { crs: string; width: number; height: number; bounds: number[]; bounds_crs: string; order: string };
}
export interface Catalogue {
  version: 2; simulated: true; scenarios: Scenario[]; grid: Slice['grid'];
  frames: {index: number; valid_utc: string}[]; levels_m_agl: Level[];
  fields: {id: Field; unit: string; range: number[]}[];
  raster_bytes: number; full_matrix_bytes: number;
}
export function frameForUTC(utc: string): number {
  const frame = (Date.parse(utc)-Date.parse('2027-01-10T00:00:00Z'))/900000;
  if (!Number.isInteger(frame) || frame < 0 || frame > 18) throw Error('Unavailable valid time');
  return frame;
}
export function validatePoint(p: Point): Point {
  if (p.version !== 2 || p.simulated !== true || frameForUTC(p.valid_utc) !== p.frame) throw Error('Invalid point');
  for (const field of Object.keys(specs) as Field[]) {
    const value = p.values[field]; const [,lo,hi] = specs[field];
    if (p.validity[field] !== (value !== null) || (value !== null && (!Number.isFinite(value) || value < lo || value > hi))) throw Error('Invalid point value');
  }
  return p;
}
export async function decodeRaster(meta: Slice, body: ArrayBuffer) {
  const spec = specs[meta.field];
  if (!spec || meta.version !== 2 || !meta.simulated || meta.unit !== spec[0] || meta.range.join() !== spec.slice(1).join() ||
    meta.grid.crs !== 'EPSG:3857' || meta.grid.bounds_crs !== 'EPSG:4326' || meta.grid.width !== 256 || meta.grid.height !== 256 ||
    meta.grid.order !== 'row-major-northwest' || meta.grid.bounds.join() !== '-60.5,46.25,-52,51.85' ||
    meta.encoding !== 'float32-le+uint8-validity' || meta.byte_count !== 327680 || body.byteLength !== 327680) throw Error('Invalid field metadata');
  const digest = await crypto.subtle.digest('SHA-256', body);
  if (Array.from(new Uint8Array(digest), v => v.toString(16).padStart(2,'0')).join('') !== meta.sha256) throw Error('Invalid field hash');
  const values = new Float32Array(65536); const validity = new Uint8Array(body,262144);
  const view = new DataView(body);
  for (let i=0;i<65536;i++) {
    const v = view.getFloat32(i*4,true); values[i] = v;
    if (validity[i] > 1 || !Number.isFinite(v) || (validity[i] && (v < spec[1] || v > spec[2]))) throw Error('Invalid field value');
  }
  return {meta, values, validity};
}
export class FieldsClient {
  readonly base: string;
  constructor(base='/api/extensions/v1/fields') { this.base = base; }
  private async get(path: string, signal?: AbortSignal) {
    const response = await fetch(this.base+path, {signal});
    if (!response.ok) throw Error(`Fields unavailable (${response.status})`);
    return response;
  }
  async catalogue(signal?: AbortSignal): Promise<Catalogue> { return (await this.get('/catalogue',signal)).json(); }
  async raster(scenario: Scenario, frame: number, field: Field, level: Level=0, signal?: AbortSignal) {
    const suffix = `/${scenario}/${frame}/${field}?level=${level}`;
    const meta: Slice = await (await this.get('/slice'+suffix,signal)).json();
    if (meta.scenario !== scenario || meta.frame !== frame || meta.field !== field || meta.level_m_agl !== level || frameForUTC(meta.valid_utc) !== frame) throw Error('Mismatched field selection');
    return decodeRaster(meta, await (await this.get('/raster'+suffix,signal)).arrayBuffer());
  }
  async point(scenario: Scenario, frame: number, c: number, r: number, level: Level=0, signal?: AbortSignal) {
    const p = validatePoint(await (await this.get(`/point/${scenario}/${frame}?${new URLSearchParams({c:String(c),r:String(r),level:String(level)})}`,signal)).json());
    if (p.scenario !== scenario || p.frame !== frame || p.c !== c || p.r !== r || p.level_m_agl !== level) throw Error('Mismatched point');
    return p;
  }
  async series(scenario: Scenario, c: number, r: number, level: Level=0, signal?: AbortSignal): Promise<Point[]> {
    const data: Point[] = await (await this.get(`/series/${scenario}?c=${c}&r=${r}&level=${level}`,signal)).json();
    if (data.length !== 19) throw Error('Incomplete series');
    return data.map((p,i) => { validatePoint(p); if(p.scenario !== scenario || p.frame !== i || p.c !== c || p.r !== r || p.level_m_agl !== level) throw Error('Mismatched series'); return p; });
  }
  async profile(scenario: Scenario, frame: number, c: number, r: number, signal?: AbortSignal): Promise<Point[]> {
    const data: Point[] = await (await this.get(`/profile/${scenario}/${frame}?c=${c}&r=${r}`,signal)).json();
    if(data.length !== 3) throw Error('Incomplete profile');
    return data.map((p,i) => { validatePoint(p); if(p.scenario !== scenario || p.frame !== frame || p.c !== c || p.r !== r || p.level_m_agl !== [100,500,1500][i]) throw Error('Mismatched profile'); return p; });
  }
}
/** Same nearest cell and explicit missing semantics for rendering and inspection. */
export function sampleRaster(raster: Awaited<ReturnType<FieldsClient['raster']>>, c: number, r: number): number | null {
  if (!Number.isInteger(c) || !Number.isInteger(r) || c < 0 || c > 255 || r < 0 || r > 255) return null;
  const i = r*256+c;
  return raster.validity[i] ? raster.values[i] : null;
}
export function cellForCoordinate(lon: number, lat: number): [number,number] | null {
  if (!(lon >= -60.5 && lon < -52 && lat > 46.25 && lat <= 51.85)) return null;
  const merc = (v: number) => Math.log(Math.tan(Math.PI/4+v*Math.PI/360));
  return [Math.floor((lon+60.5)/8.5*256),Math.floor((merc(51.85)-merc(lat))/(merc(51.85)-merc(46.25))*256)];
}
