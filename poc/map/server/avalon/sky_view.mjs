import {attachEventInspector} from '/event_inspector.mjs';

const dialog = document.querySelector('#sky-view');
const opener = document.querySelector('#sky-open');
const form = dialog.querySelector('#sky-controls');
const status = dialog.querySelector('#sky-result');
const table = dialog.querySelector('#sky-track');
const rows = table.tBodies[0];
const details = dialog.querySelector('#sky-provenance');
const source = details.querySelector('#sky-source');
const local = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/St_Johns', year: 'numeric', month: 'short', day: 'numeric',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

let request;
function clear(message) {
  request?.abort();
  status.textContent = message;
  table.hidden = true;
  rows.replaceChildren();
  details.hidden = true;
  source.textContent = '';
}

function render(data) {
  const p = data.provenance;
  if (p) {
    details.hidden = false;
    source.textContent = [
      p.source + ' · ' + p.revisions.join(' / '), p.native_time_scale, p.frame,
      `${data.spec.site.height_m} m assumed ${data.spec.site.height_datum} height`,
      `Earth orientation: ${p.earth_orientation ?? 'unverified'}`,
      `Exact samples every ${p.cadence_seconds / 60} minutes from ${p.valid_start_utc} to ${p.valid_end_utc}`,
      `Source release: ${p.release_utc ?? 'unknown'}`,
      `Source receipt: ${data.source_receipt_utc ?? 'unknown'}`,
      `Complete receipt: ${p.complete_receipt_utc ?? 'unverified'}`,
      `Retention expiry: ${p.expires_utc ?? 'no recorded expiry'}`,
      `Uncertainty: ${p.uncertainty ?? 'unquantified'}`,
      'Phases and horizon masks unavailable',
      data.replay_gap ?? 'Complete receipt qualifies by the selected cutoff.',
    ].join(' · ');
  }
  const time = `${local.format(new Date(data.selected_utc))} (America/St_Johns)`;
  const selected = data.points.find(point => point.valid_utc === data.selected_utc);
  if (!selected) {
    status.textContent = `${time}. ${data.reason ?? 'Position unavailable.'}`;
    return;
  }
  const format = angle => angle.toFixed(1) + '°';
  const azimuth = point => format(point.azimuth_deg >= 359.95 ? 0 : point.azimuth_deg);
  const target = form.elements.target.selectedOptions[0].textContent;
  const site = form.elements.site.selectedOptions[0].textContent;
  const mode = data.mode === 'reference' ? 'Reference inspection' : 'Eligible replay';
  status.textContent = `${mode} · ${site} · ${target} · ${time}. True azimuth ${azimuth(selected)} clockwise from north. Airless altitude ${format(selected.altitude_deg)}.`;
  for (const point of data.points) {
    const row = rows.insertRow();
    if (point === selected) row.setAttribute('aria-current', 'time');
    for (const value of [point.valid_utc.slice(11, 16), azimuth(point), format(point.altitude_deg)]) {
      const cell = row.insertCell();
      cell.textContent = value;
      if (point === selected) cell.classList.add('sel');
    }
  }
  table.hidden = false;
}

async function show() {
  clear('Reading local sky positions…');
  if (!form.reportValidity()) {
    status.textContent = 'Enter a sky date and time and a decision cutoff.';
    return;
  }
  const controller = new AbortController();
  request = controller;
  const query = new URLSearchParams(new FormData(form));
  for (const key of ['selected', 'cutoff', 'setup']) {
    if (query.get(key)) query.set(key, query.get(key) + ':00Z');
    else query.delete(key);
  }
  const day = query.get('selected').slice(0, 10);
  query.set('start', day + 'T00:00:00Z');
  query.set('end', day + 'T23:59:59Z');
  try {
    const response = await fetch('/avalon/sky?' + query, {signal: controller.signal});
    if (!response.ok) throw Error('Sky positions unavailable');
    const data = await response.json();
    if (!controller.signal.aborted && dialog.open) render(data);
  } catch {
    if (!controller.signal.aborted) clear('Sky positions unavailable. Check the date, cutoff and setup time.');
  }
}

opener.addEventListener('click', event => {
  event.preventDefault();
  const menu = opener.closest('details');
  if (menu) menu.open = false;
  dialog.showModal();
  show();
});
dialog.addEventListener('close', () => {
  request?.abort();
  (opener.closest('details')?.querySelector('summary') ?? opener).focus();
});
form.addEventListener('input', () => clear('Select Show sky positions to apply these settings.'));
form.addEventListener('change', event => {
  if (event.target.matches('select')) show();
});
form.addEventListener('submit', event => {
  event.preventDefault();
  show();
});
dialog.querySelectorAll('[data-sky-time]').forEach(button => button.addEventListener('click', () => {
  form.elements.selected.value = button.dataset.skyTime;
  show();
}));

if (dialog.querySelector('#dated-events')) attachEventInspector(dialog);
