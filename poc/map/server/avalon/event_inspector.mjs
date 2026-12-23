const local = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/St_Johns', year: 'numeric', month: 'short', day: 'numeric',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
});

const examples = {
  jupiter: ['2027-01-10T02:30', '2026-12-23T01:00'],
  'solar-eclipse': ['2026-12-24T18:02', '2026-12-23T01:00'],
  'lunar-eclipse': ['2026-12-24T18:02', '2026-12-23T01:00'],
  aurora: ['2027-01-10T22:00', '2027-01-10T21:00'],
  field: ['2027-01-11T00:00', '2027-01-09T21:00'],
  radiant: ['2027-01-11T00:00', '2027-01-09T21:00'],
  comet: ['2027-01-11T00:00', '2027-01-09T21:00'],
  occultation: ['2027-01-10T01:21', '2027-01-10T00:30'],
  'illuminated-pass': ['2027-01-10T01:21', '2027-01-10T00:30'],
};
const retainedAurora = ['2026-12-22T16:25', '2026-12-22T15:10'];

function time(utc) {
  if (!utc) return 'Unavailable';
  const fraction = utc.match(/\.\d+(?=Z$)/)?.[0] ?? '';
  return `${utc} · ${local.format(new Date(utc))}${fraction} (America/St_Johns)`;
}

function angle(value, precision = 2) {
  return value == null ? 'Unknown' : `${value.toFixed(precision)}°`;
}

function azimuth(value, precision = 2) {
  const roundingThreshold = 360 - 0.5 * 10 ** -precision;
  return angle(value >= roundingThreshold ? 0 : value, precision);
}

function interval(row) {
  return row ? `${time(row.start_utc)} to ${time(row.end_utc)} · ${row.duration_seconds} s` : 'Unavailable';
}

function intervals(rows, empty = 'No supported interval') {
  return rows == null ? 'Unavailable' : rows.map(interval).join(' / ') || empty;
}

function words(value) {
  return value?.replaceAll('-', ' ') ?? 'Unavailable';
}

function qualifiedDirections(geometry, add, selected, precision = 2) {
  const point = geometry.points.find(row => row.valid_utc === selected);
  if (point) {
    add('True azimuth', azimuth(point.azimuth_deg, precision));
    add('Airless altitude', angle(point.altitude_deg, precision));
  }
  if (geometry.identity) add('Target identity', `${geometry.identity.name} · ${geometry.identity.id}`);
  if (geometry.epoch_utc) add('Coordinate or orbit epoch', time(geometry.epoch_utc));
  if (geometry.model) add('Direction model', geometry.model);
}

const renderers = {
  jupiter(geometry, add, record) {
    qualifiedDirections(geometry, add, record.selected_utc, 1);
    add('Replay coverage', geometry.replay_gap ?? 'Unavailable');
    for (const [kind, transit] of Object.entries(geometry.transits)) {
      add(`${kind === 'feature' ? 'Feature' : 'Shadow'} transit`,
          transit ? `${transit.feature} · ${time(transit.ingress_utc)} to ${time(transit.egress_utc)}`
            : 'Unavailable. Independent contacts are required.');
    }
  },
  'solar-eclipse'(geometry, add) {
    for (const label of ['C1', 'C2', 'C3', 'C4']) {
      if (geometry.contacts?.[label]) add(label, time(geometry.contacts[label]));
    }
    if (geometry.central_type) add('Central phase type', geometry.central_type);
    if (geometry.support) {
      add('Partial phase intervals', intervals(geometry.support.partial));
      add('Central interval coverage', geometry.support.central
        ? `${interval(geometry.support.central)} · ${geometry.support.full_c2_c3 ? 'full coverage' : 'incomplete coverage'}`
        : 'No central phase in this geometry');
    }
    if (geometry.maximum_obscuration_fraction != null) {
      add('Maximum solar-disc obscuration', `${(geometry.maximum_obscuration_fraction * 100).toFixed(2)}%`);
      add('Maximum obscuration time', time(geometry.maximum_obscuration_utc));
    }
    add('Contact uncertainty', geometry.contact_uncertainty_seconds == null
      ? 'Unknown' : `±${geometry.contact_uncertainty_seconds} s`);
  },
  'lunar-eclipse'(geometry, add) {
    for (const [name, phase] of Object.entries(geometry.phases)) {
      add(`Lunar ${name} phase`, `${interval(phase.phase)} · ${words(phase.mathematical_horizon)}`);
      add(`${name} usable window`, interval(phase.usable_window));
      add(`${name} above-horizon coverage`, phase.reason
        ? words(phase.reason) : intervals(phase.above_horizon_intervals));
    }
    add('Contact uncertainty', geometry.contact_uncertainty_seconds == null
      ? 'Unknown' : `±${geometry.contact_uncertainty_seconds} s`);
    add('Altitude uncertainty', angle(geometry.altitude_uncertainty_deg));
    if (geometry.moon_provenance) add('Altitude track source', geometry.moon_provenance.source);
  },
  aurora(geometry, add) {
    add('Readiness at setup', time(geometry.setup_utc));
    add('Forecast coverage', geometry.forecast_at_setup ? 'Documented at setup' : words(geometry.status));
    add('Local visibility', geometry.local_visibility);
    const forecast = geometry.forecast;
    if (forecast) {
      add('Source', forecast.edition.attribution ?? forecast.edition.source);
      add('Edition', forecast.edition.revision);
      add('Observed', time(forecast.observed_utc));
      add('Issued', time(forecast.edition.release_utc));
      add('Complete receipt', time(forecast.edition.complete_receipt_utc));
      if (forecast.edition.expires_utc) add('Retention expiry', time(forecast.edition.expires_utc));
      add('Forecast target', time(forecast.valid_start_utc));
      if (forecast.valid_end_utc) add('Forecast end (exclusive)', time(forecast.valid_end_utc));
      add('Driver and quality', `${forecast.mode} · ${forecast.quality ?? 'unknown quality'}`);
      if (geometry.sectors.length && forecast.cell?.native_intensity != null) {
        add('Native grid intensity', forecast.cell.native_intensity);
      }
    }
    for (const ray of geometry.sectors) {
      add(ray.label, `${angle(ray.altitude_deg)} altitude · ${azimuth(ray.azimuth_deg)} true azimuth`);
    }
    if (geometry.sectors.length) add('Angular uncertainty', 'Unknown');
  },
  field(geometry, add, record) {
    qualifiedDirections(geometry, add, record.selected_utc);
    const context = geometry.context;
    if (!context) return;
    add('Field dimensions', `${angle(context.major_diameter_deg)} × ${angle(context.minor_diameter_deg)}`);
    add('Position angle east of north', angle(context.position_angle_east_of_north_deg));
  },
  radiant(geometry, add, record) {
    qualifiedDirections(geometry, add, record.selected_utc);
    const context = geometry.context;
    if (!context) return;
    add('Peak uncertainty interval', context.peak_utc_interval.map(time).join(' to '));
    add('Ideal zenithal hourly rate', context.ideal_zenithal_hourly_rate ?? 'Unknown');
  },
  comet(geometry, add, record) {
    qualifiedDirections(geometry, add, record.selected_utc);
    if (geometry.context) add('Absolute magnitude parameter', geometry.context.absolute_magnitude_parameter ?? 'Unknown');
  },
  occultation(geometry, add, record) {
    const site = geometry.sites[record.site];
    if (!site) return;
    add('Shadow realization', geometry.realization.realization_id);
    add('Site coverage', site.reason ? words(site.reason) : words(site.status));
    if (site.contacts) {
      add('Ingress', time(site.contacts.ingress_utc));
      add('Egress', time(site.contacts.egress_utc));
      add('Disappearance duration', `${site.interval.duration_seconds} s`);
      add('Entire interval after setup', site.usable ? 'Yes' : 'No');
      add('Contact uncertainty', `±${geometry.timing_uncertainty_seconds} s`);
    }
  },
  'illuminated-pass'(geometry, add) {
    if (geometry.element_epoch_utc) add('Element epoch', time(geometry.element_epoch_utc));
    if (geometry.stale_data_reasons.length) add('Element coverage', geometry.stale_data_reasons.map(words).join(' / '));
    if (!geometry.rise_utc) return;
    add('Rise', time(geometry.rise_utc));
    add('Culmination', time(geometry.culmination_utc));
    add('Set', time(geometry.set_utc));
    add('Illuminated intervals', intervals(geometry.illuminated_intervals, 'Resolved dark pass'));
    add('Usable illuminated intervals', intervals(geometry.usable_intervals));
    add('Contact uncertainty', `±${geometry.timing_uncertainty_seconds} s`);
  },
};

export async function loadEventRecord({site, event, evidence, selected, cutoff, setup}, signal) {
  const query = new URLSearchParams({site, event, evidence, selected, cutoff});
  if (setup) query.set('setup', setup);
  const response = await fetch('/avalon/events?' + query, {signal});
  if (!response.ok) throw Error('Dated event unavailable');
  return response.json();
}

function utcInput(value) {
  return value ? (value.length === 16 ? value + ':00Z' : value + 'Z') : undefined;
}

export function attachEventInspector(dialog) {
  const panel = dialog.querySelector('#dated-events');
  const form = panel.querySelector('form');
  const status = panel.querySelector('[role=status]');
  const details = panel.querySelector('dl');
  const preset = form.querySelector('[data-event-preset]');
  let request;

  function clear(message = '') {
    request?.abort();
    details.replaceChildren();
    details.hidden = true;
    status.textContent = message;
  }

  function render(record) {
    const label = form.elements.event.selectedOptions[0].textContent;
    const observer = form.elements.site.selectedOptions[0].textContent;
    const evidence = record.evidence === 'simulation' ? 'Simulation' : 'Retained sources';
    const reason = record.reason ? words(record.reason) : words(record.status);
    status.textContent = `${evidence} · ${label} · ${observer} · ${reason}`;

    function add(label, value) {
      const name = document.createElement('dt');
      name.textContent = label;
      const description = document.createElement('dd');
      description.textContent = value;
      details.append(name, description);
    }
    add('Selected instant', time(record.selected_utc));
    add('Decision cutoff', time(record.cutoff_utc));
    if (record.setup_utc) add('Setup complete', time(record.setup_utc));
    const geometry = record.geometry;
    if (geometry) {
      renderers[record.event](geometry, add, record);
      const provenance = geometry.provenance;
      if (provenance) {
        add('Source', `${provenance.source} · ${provenance.revisions.join(' / ')}`);
        add('Validity', `${time(provenance.valid_start_utc)} to ${time(provenance.valid_end_utc)}`);
        add('Support', `${words(provenance.support)}${provenance.cadence_seconds == null ? '' : ` · ${provenance.cadence_seconds} s cadence`}`);
        add('Source release', time(provenance.release_utc));
        add('Complete receipt', time(provenance.complete_receipt_utc));
        add('Uncertainty', provenance.uncertainty ?? 'Unknown');
      }
    }
    details.hidden = false;
  }

  async function show() {
    clear('Reading the local event catalogue…');
    if (!form.reportValidity()) {
      clear('Enter the event time and decision cutoff.');
      return;
    }
    const controller = new AbortController();
    request = controller;
    const {site, event, evidence, selected, cutoff, setup} = form.elements;
    try {
      const record = await loadEventRecord({
        site: site.value, event: event.value, evidence: evidence.value,
        selected: utcInput(selected.value), cutoff: utcInput(cutoff.value), setup: utcInput(setup.value),
      }, controller.signal);
      if (!controller.signal.aborted && dialog.open && panel.open) render(record);
    } catch {
      if (!controller.signal.aborted) clear('Dated event unavailable. Check the event time, decision cutoff and setup.');
    }
  }

  form.addEventListener('input', () => clear('Select Show dated event to apply these settings.'));
  form.addEventListener('submit', event => {
    event.preventDefault();
    show();
  });
  preset.addEventListener('click', () => {
    const {event, evidence, selected, cutoff, setup} = form.elements;
    const retained = evidence.value === 'retained';
    const [exampleTime, exampleCutoff] = retained && event.value === 'aurora'
      ? retainedAurora : examples[event.value];
    selected.value = exampleTime;
    cutoff.value = retained && event.value !== 'aurora' ? examples.jupiter[1] : exampleCutoff;
    setup.value = '';
    show();
  });
  panel.addEventListener('toggle', () => {
    if (!panel.open) clear();
  });
  dialog.addEventListener('close', () => clear());
}
