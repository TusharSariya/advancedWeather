const town = {stjohns: 'St. John’s', whitbourne: 'Whitbourne'};
const percent = value => Number.isFinite(value)
  ? new Intl.NumberFormat('en-CA', {style: 'percent', maximumFractionDigits: 3}).format(value)
  : 'Unavailable';
const localTime = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/St_Johns', dateStyle: 'medium', timeStyle: 'short', hourCycle: 'h23',
});
const gaps = {
  incompatible_interval: 'Different native time bounds',
  missing_step: 'Missing pinned forecast hour',
  missing_sample: 'Missing native sample',
  masked_cell: 'Masked native cell',
  missing_footprint: 'Outside the retained grid',
  identity_mismatch: 'Grid identity mismatch',
  no_eligible_run: 'No eligible local run',
  incompatible_field: 'Incompatible native field',
};
const local = valid => localTime.format(new Date(valid));
const maskText = sample => [gaps[sample.status] ?? sample.status, sample.mask,
  sample.nativeInterval?.join(' to ')].filter(Boolean).join(' · ');
const cloudText = (sample, units) => sample.status === 'value'
  ? (units === '%' ? percent(sample.nativeValue / 100) : percent(sample.value))
  : maskText(sample);

function add(parent, tag, text) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  parent.append(el);
  return el;
}

function details(parent, label) {
  const el = add(parent, 'details');
  add(el, 'summary', label);
  return el;
}

function entry(list, label, text) {
  add(list, 'dt', label);
  add(list, 'dd', text);
}

function massText(mass) {
  return `Clear ${percent(mass.pass)} · Above threshold ${percent(mass.fail)} · Missing weight ${percent(mass.unknown)}`;
}

function originalText(source, point, index, label) {
  if (source.status !== 'pinned') return `${label} · ${gaps[source.status]}`;
  const slot = source.series.find(series => series.point === point).slots[index];
  if (slot.status !== 'present') return `${label} · ${maskText(slot)}`;
  const samples = Object.values(slot.tracks);
  const known = samples.filter(sample => sample.status === 'value');
  if (source.statistic !== 'member') {
    const statistic = source.statistic === 'deterministic' ? 'deterministic' : 'ensemble mean';
    return `${label} ${statistic} · ${cloudText(samples[0], source.nativeField.units)} total cloud`;
  }
  const mean = known.length === samples.length
    ? `ensemble mean ${percent(known.reduce((sum, sample) => sum + sample.value, 0) / known.length)}`
    : 'ensemble mean unavailable with missing members';
  return `${label} · ${mean} · ${known.length} of ${samples.length} members available`;
}

function disagreement(result, point, index) {
  const both = Object.values(result.sources).map(source => source.comparison?.[point].slots[index].mass);
  if (both.some(mass => !mass || mass.unknown > 0)) return 'Model disagreement unavailable on shared complete support.';
  const difference = Math.abs(both[0].pass - both[1].pass);
  return `Clear-weight difference between models · ${percent(difference).replace('%', '')} percentage points`;
}

function sourceDetails(root, source, data) {
  if (source.status !== 'pinned') return;
  const {run, nativeField: field} = source;
  const panel = details(root, `${data.modelLabels[source.source]} source and native grid`);
  const list = add(panel, 'dl');
  entry(list, 'Provider and model', `${data.assumptions[source.source].provider} · ${run.model}`);
  entry(list, 'Run / revision', `${run.initialization} · ${run.revision}`);
  entry(list, 'Provider release (UTC)', run.published ?? 'Unknown');
  entry(list, 'Cache receipt / complete receipt (UTC)', `${run.receipt} / ${run.completeReceipt}`);
  entry(list, 'Expiry (UTC)', run.expires);
  entry(list, 'Native field', `Total cloud · ${field.units === '1' ? 'fraction (shown as percent)' : '%'} · ${field.cadenceSeconds / 60} min · ${field.timeSupport}`);
  for (const {point, position} of source.series) {
    const description = position.status === 'located'
      ? `${position.gridVersion} · cell ${position.cellId} · centre ${position.center.join(', ')} (lon, lat)`
      : gaps[position.status];
    entry(list, town[point], description);
  }
  const records = add(details(panel, 'Verified cache record receipts (UTC)'), 'ul');
  for (const record of run.parents) add(records, 'li', `${record.receipt} · ${record.id}`);
}

function pathDetails(root, paths, manifest) {
  if (!paths.length) return;
  const panel = details(root, 'Inspect fixed scenario paths');
  const label = add(panel, 'label', 'Scenario path');
  const select = add(label, 'select');
  for (const [i, path] of paths.entries()) {
    const {model, trackId} = path.identity;
    add(select, 'option', `${model} · ${trackId} · weight ${percent(path.weight)}`).value = String(i);
  }
  const list = add(panel, 'dl');
  const render = () => {
    list.replaceChildren();
    const path = paths[Number(select.value)];
    entry(list, 'Scenario ID', path.scenarioId);
    for (const point of manifest.points) {
      const {outcome, samples} = path.points[point];
      entry(list, `${town[point]} · whole-window outcome`, outcome);
      for (const sample of samples) {
        entry(list, local(sample.valid), cloudText(sample, path.records[0].nativeField.units));
      }
    }
  };
  select.addEventListener('change', render);
  render();
}

function render(root, data) {
  const {manifest, calculation, sourceReasons, modelLabels} = data;
  add(root, 'p', `Decision cutoff ${local(manifest.cutoff)} · ${manifest.cutoff} UTC`);
  const replayCount = calculation.paths.length;
  const modelCount = Object.values(calculation.sources).filter(source => source.comparison).length;
  add(root, 'p', `App calculation · clear at or below ${percent(calculation.clearAtOrBelow)} total cloud. The whole window clears only if every hour clears.`);
  add(root, 'p', replayCount
    ? `${replayCount} paths across ${modelCount} models · equal shares for represented forecast families, then equal shares within each model. Missing samples keep their assigned weight. These are scenario weights for cloud cover.`
    : 'App calculation withheld. No member comparison is possible with the eligible inputs.');
  if (modelCount === 1) add(root, 'p', 'Single-model fallback · only one source supplied eligible paths.');
  for (const [source, reason] of Object.entries(sourceReasons)) add(root, 'p', `${modelLabels[source]} · ${reason}`);
  for (const point of manifest.points) {
    add(root, 'h3', town[point]);
    const combined = calculation.mixture.comparison?.[point];
    if (combined) add(root, 'p', `Whole-window cloud weights · ${massText(combined.wholeWindow)}`);
    manifest.window.forEach((step, index) => {
      const hour = add(root, 'div');
      hour.className = 'scenario-hour';
      add(hour, 'h4', local(step.valid));
      add(hour, 'small', step.valid);
      for (const source of manifest.sources) {
        add(hour, 'p', originalText(source, point, index, modelLabels[source.source]));
      }
      if (combined) {
        add(hour, 'p', `App · ${massText(combined.slots[index].mass)}`);
        add(hour, 'p', disagreement(calculation, point, index));
      }
    });
  }
  for (const source of manifest.sources) sourceDetails(root, source, data);
  pathDetails(root, calculation.paths, manifest);
  if (data.case === 'retained') {
    const coverage = details(root, 'Earlier HRDPS #462 window and time gaps');
    add(coverage, 'p', 'The #462 total-cloud crop covers December 23 00:00–02:00 UTC. Its original raw cloud records were unavailable in the retained audit.');
    const gaps = add(coverage, 'ul');
    add(gaps, 'li', '00:00 UTC · #462 crop only. No WeatherNext 3 member hour.');
    add(gaps, 'li', '01:00 and 02:00 UTC · shared by #462 crop and WeatherNext 3 members.');
    add(gaps, 'li', '03:00 UTC · WeatherNext 3 and B04. Outside the #462 window.');
  }
}

const dialog = document.querySelector('#weather-scenarios');
const form = dialog.querySelector('#weather-scenario-controls');
const status = dialog.querySelector('#weather-scenario-status');
const results = dialog.querySelector('#weather-scenario-results');
let request, expiryTimer;

function clear() {
  request?.abort();
  window.clearTimeout(expiryTimer);
  results.replaceChildren();
  status.textContent = '';
}

document.addEventListener('click', event => {
  if (event.target.closest('#weather-scenario-open')) dialog.showModal();
});
dialog.addEventListener('close', () => {
  clear();
  document.querySelector('#weather-scenario-open')?.focus();
});
form.addEventListener('change', clear);
form.addEventListener('submit', async event => {
  event.preventDefault();
  clear();
  const started = new AbortController();
  request = started;
  status.textContent = 'Reading the local replay…';
  try {
    const selected = new FormData(form).get('case');
    const response = await fetch('/avalon/weather-scenarios?' + new URLSearchParams({case: selected}), {signal: started.signal});
    if (!response.ok) throw Error('Replay unavailable');
    const data = await response.json();
    if (started.signal.aborted || !dialog.open) return;
    if (data.version !== 'avalon-weather-scenarios/v1' || data.case !== selected) throw Error('Invalid replay');
    if (selected === 'retained') {
      const expiry = Math.min(...data.manifest.sources.filter(source => source.run)
        .map(source => Date.parse(source.run.expires)));
      if (expiry <= Date.now()) throw Error('Expired replay');
      if (Number.isFinite(expiry)) {
        expiryTimer = window.setTimeout(() => {
          clear();
          status.textContent = 'Retained forecast expired. Run the replay again to check local availability.';
        }, Math.min(expiry - Date.now(), 2 ** 31 - 1));
      }
    }
    render(results, data);
    status.textContent = data.case === 'retained'
      ? 'Retained forecast replay · Newfoundland local time'
      : 'Simulated forecast replay · Newfoundland local time';
  } catch {
    if (started.signal.aborted) return;
    clear();
    status.textContent = 'Cloud replay unavailable. Check the local records and try again.';
  }
});
