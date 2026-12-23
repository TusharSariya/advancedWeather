const dialog = document.querySelector('#sky-view');
const form = dialog.querySelector('#sky-controls');
const opener = dialog.querySelector('#direction-open');
const panel = dialog.querySelector('#direction-panel');
const status = panel.querySelector('#direction-status');
const overhead = panel.querySelector('#direction-overhead');
const strip = panel.querySelector('#direction-cells');
const source = panel.querySelector('#direction-source');
const local = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/St_Johns', dateStyle: 'medium', timeStyle: 'short', hourCycle: 'h23',
});
const percent = new Intl.NumberFormat('en-CA', {maximumFractionDigits: 6});
const gapLabels = {
  masked_cell: 'Masked native cell',
  cell_boundary: 'Ambiguous cell boundary',
  outside_grid: 'Outside the retained grid',
  missing_frame: 'No exact retained forecast',
  expired_or_missing_frame: 'Retained forecast missing or expired',
  expired: 'Retained forecast expired',
  after_cutoff: 'Forecast arrived after the cutoff',
  missing_footprint: 'Native footprint unavailable',
  invalid_footprint: 'Native footprint failed validation',
  unqualified_source: 'Forecast source failed qualification',
  missing_direction: 'No matching target direction',
  time_mismatch: 'Forecast valid time mismatch',
};
let pending;

function clear() {
  pending?.abort();
  panel.hidden = true;
  strip.replaceChildren();
  strip.hidden = overhead.hidden = source.hidden = true;
  source.open = false;
  source.querySelector('p').textContent = '';
}

function cloudValue(sample) {
  return sample.gap ? gapLabels[sample.gap] : percent.format(sample.cloud_percent) + '%';
}

function render({horizon, position_gap, cloud, effective_weather_cutoff_utc: cutoff}) {
  const time = local.format(new Date(horizon.valid_utc)) + ' (America/St_Johns)';
  const point = horizon.position;
  const bounds = horizon.bounds_deg?.map(angle => angle.toFixed(3) + '°').join(' to ');
  const terrain = `Terrain ${horizon.status}.` +
    (bounds ? ` Horizon bounds ${bounds}.` : '') +
    (horizon.gaps.length ? ' Terrain coverage or compatible height bounds are incomplete.' : '');
  const comparison = `${cloud.model} total cloud cover is context. Cloud interception is unknown.`;
  status.textContent = point
    ? `${time}. True bearing ${point.azimuth_deg.toFixed(2)}°. Airless altitude ${point.altitude_deg.toFixed(3)}°. ${point.source}. ${terrain} ${comparison}`
    : `${time}. ${position_gap ?? 'Target direction unavailable.'} ${comparison}`;
  if (cloud.status !== 'available') {
    overhead.hidden = false;
    overhead.textContent = gapLabels[cloud.status];
    return;
  }
  overhead.textContent = `Overhead · ${cloudValue(cloud.overhead)}` +
    (cloud.overhead.cell_id === null ? '' : ` · native cell ${cloud.overhead.cell_id}`);
  for (const row of cloud.cells) {
    const cell = document.createElement('li');
    const label = row.cell_id === null ? 'Coverage gap' : `Native cell ${row.cell_id}`;
    cell.textContent = `${(row.start_m / 1000).toFixed(2)} to ${(row.end_m / 1000).toFixed(2)} km · ${label} · ${cloudValue(row)}`;
    strip.append(cell);
  }
  const evidence = cloud.evidence;
  source.querySelector('p').textContent = [
    'Environment and Climate Change Canada · HRDPS · deterministic total cloud cover',
    cloud.grid_version, `Valid ${horizon.valid_utc}`, `Run ${evidence.initialization}`,
    `Release ${evidence.release ?? 'unknown'}`, `Source receipt ${evidence.receipt}`,
    `Projection receipt ${evidence.recordReceipt ?? 'unknown'}`, `Effective cutoff ${cutoff}`,
    `Expires ${new Date(evidence.expires * 1000).toISOString()}`,
  ].join(' · ');
  overhead.hidden = strip.hidden = source.hidden = false;
}

opener.addEventListener('click', async () => {
  clear();
  if (!form.reportValidity()) return;
  panel.hidden = false;
  status.textContent = 'Reading local horizon and cloud context…';
  const query = new URLSearchParams(new FormData(form));
  for (const key of ['selected', 'cutoff', 'setup']) {
    if (query.get(key)) query.set(key, query.get(key) + ':00Z');
    else query.delete(key);
  }
  const controller = new AbortController();
  pending = controller;
  try {
    const response = await fetch('/avalon/direction?' + query, {signal: controller.signal});
    if (!response.ok) throw Error('Direction comparison unavailable');
    const data = await response.json();
    if (!controller.signal.aborted && dialog.open) render(data);
  } catch {
    if (!controller.signal.aborted) status.textContent = 'Direction comparison unavailable.';
  }
});
form.addEventListener('input', clear);
form.addEventListener('submit', clear);
dialog.querySelectorAll('[data-sky-time]').forEach(button => button.addEventListener('click', clear));
dialog.addEventListener('close', clear);
