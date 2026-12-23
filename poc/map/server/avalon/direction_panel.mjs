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

const methodReasons = {
  opaque_cloud_path: 'Opaque cloud bank on the sightline',
  criteria_met: 'Visual contrast meets the declared threshold',
  missing_exposure_coverage: 'Uninterrupted exposure coverage is missing',
  blur_unknown: 'Qualified seeing is missing',
  cloud_transmission_unknown: 'Cloud transmission is unresolved',
  retained_directional_inputs_unavailable: 'Qualified directional inputs are missing',
};
const methodNames = {visual: 'Visual', camera: 'Camera', telescope: 'Telescope'};

function appendText(parent, tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}

function renderMethodRows(results, trace) {
  for (const row of trace.rows) {
    const time = local.format(new Date(row.valid_utc));
    const point = row.horizon.position;
    const heading = point
      ? `${time} · ${point.altitude_deg.toFixed(1)}° altitude · ${point.azimuth_deg.toFixed(1)}° true bearing`
      : time;
    appendText(results, 'h3', heading);
    const list = appendText(results, 'ul', '');
    for (const method of row.methods) {
      const contrast = method.checks.find(check => check.criterion === 'contrast' && check.bounds);
      const measured = contrast ? ` · contrast ${percent.format(contrast.bounds.lower)}` : '';
      appendText(list, 'li', `${methodNames[method.method]} · ${method.status} · ${methodReasons[method.limiting_reason]}${measured}`);
    }
    const weather = row.weather;
    if (row.path) {
      const transmission = path => path.transmission === null
        ? `unknown (bounds ${path.transmission_bounds.map(x => percent.format(x)).join(' to ')})`
        : percent.format(path.transmission);
      appendText(results, 'p', `Terrain ${row.horizon.status} · Overhead transmission ${transmission(row.zenith)} · Target path transmission ${transmission(row.path)}`);
      const path = appendText(results, 'details', '');
      appendText(path, 'summary', 'Cell path and optical depth');
      const cells = appendText(path, 'ol', '');
      for (const {segment, known_optical_depth} of row.path.support) {
        const gap = gapLabels[segment.grid_gap] ?? segment.grid_gap;
        const support = gap ?? (segment.cloud_layers.join(', ') || 'clear');
        appendText(cells, 'li', `${segment.cell_id ?? 'Coverage gap'} · ${percent.format(segment.entry_m)} to ${percent.format(segment.exit_m)} slant m · ${support} · known optical depth ${percent.format(known_optical_depth)}`);
      }
      appendText(path, 'p', row.loss_accounting);
    } else {
      const cloud = row.cloud_context;
      appendText(results, 'p', cloud.status === 'available'
        ? `${cloud.model} overhead total cloud ${cloudValue(cloud.overhead)} · native cell ${cloud.overhead.cell_id ?? 'unavailable'} · ${cloud.cells.length} bearing intervals. Terrain and target transmission unknown.`
        : `Retained HRDPS cloud context · ${gapLabels[cloud.status]}`);
      if (cloud.status === 'available') {
        const context = appendText(results, 'details', '');
        appendText(context, 'summary', 'HRDPS cells along bearing');
        const cells = appendText(context, 'ol', '');
        for (const cell of cloud.cells) {
          const label = cell.cell_id === null ? 'Coverage gap' : `Native cell ${cell.cell_id}`;
          appendText(cells, 'li', `${label} · ${percent.format(cell.start_m)} to ${percent.format(cell.end_m)} surface m · ${cloudValue(cell)}`);
        }
      }
      appendText(results, 'p', 'Missing evidence includes a qualified replay position, terrain, cloud heights, extinction, background, camera continuity and seeing.');
    }
    const timing = appendText(results, 'details', '');
    appendText(timing, 'summary', 'Source and UTC timing');
    appendText(timing, 'p', [
      weather.model, weather.eligibility === 'available' ? 'Source qualified at cutoff'
        : gapLabels[weather.eligibility],
      `Valid ${row.valid_utc}`, `Release ${weather.release_utc ?? 'unknown'}`,
      `Receipt ${weather.receipt_utc ?? 'unknown'}`, `Complete receipt ${weather.complete_receipt_utc ?? 'unknown'}`,
      `Effective cutoff ${weather.effective_cutoff_utc}`, `Position ${point?.source ?? 'unknown'}`,
      `Snapshot ${trace.snapshot}`, trace.version,
    ].join(' · '));
  }
}

function methodReplay(surface, isEligible, ineligibleMessage) {
  const section = document.querySelector('#method-replay-template').content.firstElementChild.cloneNode(true);
  const title = section.querySelector('h2');
  title.id = `direction-${surface}-title`;
  section.setAttribute('aria-labelledby', title.id);
  const scenario = section.querySelector('[data-scenario]');
  scenario.id = `direction-${surface}-scenario`;
  const run = section.querySelector('[data-run]');
  run.id = `direction-${surface}-run`;
  const message = section.querySelector('[role="status"]');
  const results = section.querySelector('[data-results]');
  let request;

  function reset() {
    request?.abort();
    results.replaceChildren();
    message.textContent = isEligible() ? '' : ineligibleMessage;
  }
  scenario.addEventListener('change', reset);
  run.addEventListener('click', async () => {
    reset();
    if (!isEligible()) return;
    const controller = new AbortController();
    request = controller;
    message.textContent = 'Reading local directional replay…';
    try {
      const response = await fetch('/avalon/directional-replay?' + new URLSearchParams({
        scenario: scenario.value,
      }), {signal: controller.signal});
      if (!response.ok) throw Error('Replay unavailable');
      const trace = await response.json();
      if (controller.signal.aborted || !section.isConnected) return;
      renderMethodRows(results, trace);
      message.textContent = trace.evidence_kind === 'simulation'
        ? 'Simulated outcomes · America/St_Johns' : 'Retained weather context · America/St_Johns';
    } catch {
      if (!controller.signal.aborted) {
        results.replaceChildren();
        message.textContent = 'Directional replay unavailable.';
      }
    }
  });
  document.addEventListener('avalon:directioninvalidate', reset);
  document.addEventListener('avalon:selectionchange', reset);
  reset();
  return {section, reset};
}

const skyReplay = methodReplay('sky',
  () => form.elements.site.value === 'whitbourne' && form.elements.target.value === 'jupiter',
  'Choose Whitbourne and Jupiter to run this replay.');
document.querySelector('#direction-sky-slot').append(skyReplay.section);
form.addEventListener('input', skyReplay.reset);
form.addEventListener('submit', skyReplay.reset);
dialog.querySelectorAll('[data-sky-time]').forEach(button => button.addEventListener('click', skyReplay.reset));
dialog.addEventListener('close', skyReplay.reset);

const tripReplay = methodReplay('trip', () => {
  const trip = window.AvalonTrip?.current();
  return (trip?.destinationId ?? window.AvalonSelection?.current().presetId) === 'whitbourne';
}, 'Choose Whitbourne as the Trip destination to run this replay.');

function placeTripReplay() {
  const slot = document.querySelector('#direction-trip-slot');
  if (slot) slot.append(tripReplay.section);
  else tripReplay.reset();
}
document.addEventListener('avalon:articlechange', placeTripReplay);
placeTripReplay();
