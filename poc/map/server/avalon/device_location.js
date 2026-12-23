/* One explicit location fix. Coordinates stay in the existing selection state. */
(() => {
  const selection = window.AvalonSelection;
  const toggle = document.querySelector('#device-location-toggle');
  const panel = document.querySelector('#device-location');
  const action = document.querySelector('#device-location-action');
  const status = document.querySelector('#device-location-status');
  const accuracyOverlay = document.querySelector('#device-location-accuracy');
  const circle = accuracyOverlay.querySelector('circle');
  const maxAgeMs = 30_000;
  const timeoutMs = 12_000;
  const uncertainAccuracyM = 1_000;
  const earthRadiusM = 6_371_008.8;
  const maxMapLatitude = 85.05112878;
  // Outer WeatherNext 3 Avalon crop, including the half-cell margins.
  // This only drives a regional warning. Each layer has its own coverage.
  const extent = {west: -54.55, south: 46.45, east: -51.95, north: 48.55};
  const timeFormat = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/St_Johns', month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
    timeZoneName: 'shortOffset',
  });
  const fallback = 'Pick a point on the map or choose a town.';
  let pending = null;
  let appliedRevision;

  function setPanel(open) {
    panel.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    toggle.textContent = open ? 'Close location' : 'Use my location';
  }

  function emitStatus(state, reason, extra = {}) {
    document.dispatchEvent(new CustomEvent('avalon:locationstatus', {
      detail: {state, reason, timestampUtc: new Date().toISOString(), ...extra},
    }));
  }

  function finish(message, nextAction) {
    clearTimeout(pending?.timer);
    pending = null;
    panel.classList.toggle('location-result', Boolean(message));
    status.textContent = message;
    action.textContent = nextAction;
  }

  function fail(message, state = 'unavailable') {
    finish(message + ' ' + fallback, 'Retry');
    emitStatus(state, message);
  }

  function accept({coords, timestamp}) {
    const age = Date.now() - timestamp;
    if (!Number.isFinite(timestamp) || age > maxAgeMs || age < 0) {
      fail('The location fix was stale or had an invalid timestamp.', 'stale');
      return;
    }
    const {longitude, latitude, accuracy} = coords;
    if (![longitude, latitude, accuracy].every(Number.isFinite) || accuracy < 0 ||
        Math.abs(latitude) > 90 || Math.abs(longitude) > 180) {
      fail('The device returned an invalid location.', 'invalid');
      return;
    }
    if (Math.abs(latitude) > maxMapLatitude) {
      fail('This latitude is beyond the map projection.', 'invalid');
      return;
    }
    const outsideAvalon = longitude < extent.west || longitude > extent.east ||
      latitude < extent.south || latitude > extent.north;
    const time = new Date(timestamp);
    const meters = accuracy < 1 ? 'under 1' : Math.round(accuracy).toLocaleString('en-CA');
    const message = 'Fix at ' + timeFormat.format(time) + ' · Accuracy radius ' + meters + ' m.';
    const outside = outsideAvalon ? ' Outside the retained Avalon area. Use Fit to see both towns.' : '';
    const warning = accuracy > uncertainAccuracyM ? ' Low accuracy. Refine on the map.' : '';
    appliedRevision = selection.current().revision + 1;
    finish(message + outside + warning, 'Locate again');
    emitStatus('ready', message, {accuracyM: accuracy, fixTimeUtc: time.toISOString()});
    selection.selectDevice([longitude, latitude], {accuracyM: accuracy, fixTimeUtc: time.toISOString()});
  }

  function locate() {
    // Secure Contexts includes potentially trustworthy loopback origins.
    if (!window.isSecureContext) {
      fail('Location needs HTTPS or a trusted local address.', 'insecure');
      return;
    }
    if (!navigator.geolocation?.getCurrentPosition) {
      fail('Location is unavailable in this browser.', 'unavailable');
      return;
    }
    const ticket = {revision: selection.current().revision};
    const active = () => pending === ticket && selection.current().revision === ticket.revision;
    const timeout = () => {
      if (active()) fail('Location request timed out.', 'timeout');
    };
    ticket.timer = setTimeout(timeout, timeoutMs);
    pending = ticket;
    panel.classList.add('location-result');
    status.textContent = 'Locating…';
    action.textContent = 'Cancel location';
    emitStatus('locating', 'Requesting device location.');
    try {
      navigator.geolocation.getCurrentPosition(
        position => { if (active()) accept(position); },
        error => {
          if (!active()) return;
          if (error.code === 1) fail('Location permission was denied.', 'denied');
          else if (error.code === 3) timeout();
          else fail('Location is unavailable.', 'unavailable');
        },
        {enableHighAccuracy: false, maximumAge: 0, timeout: timeoutMs},
      );
    } catch {
      if (active()) fail('Location is unavailable.', 'unavailable');
    }
  }

  toggle.addEventListener('click', () => {
    if (pending) {
      finish('Location request canceled.', 'Retry');
      emitStatus('canceled', 'Location request canceled.');
    }
    setPanel(panel.hidden);
  });
  action.addEventListener('click', () => {
    if (pending) {
      finish('Location request canceled.', 'Retry');
      emitStatus('canceled', 'Location request canceled.');
    } else locate();
  });
  document.addEventListener('avalon:selectionchange', ({detail}) => {
    if (detail.revision === appliedRevision) return;
    appliedRevision = undefined;
    if (panel.contains(document.activeElement)) toggle.focus({preventScroll:true});
    finish('', 'Locate once');
    setPanel(false);
  });

  window.drawDeviceAccuracy = project => {
    const {origin, coordinates, accuracyM} = selection.current();
    if (origin !== 'device' || !Number.isFinite(accuracyM)) {
      accuracyOverlay.setAttribute('hidden', '');
      circle.removeAttribute('cx');
      circle.removeAttribute('cy');
      circle.removeAttribute('r');
      return;
    }
    const [lon, lat] = coordinates;
    const [x, y] = project(coordinates);
    // Local Web Mercator scale corrected for latitude. Accuracy is a radius.
    const metersPerDegree = earthRadiusM * Math.PI / 180 * Math.cos(lat * Math.PI / 180);
    const [degreeX] = project([lon + 1, lat]);
    circle.setAttribute('cx', x);
    circle.setAttribute('cy', y);
    circle.setAttribute('r', accuracyM * Math.abs(degreeX - x) / metersPerDegree);
    accuracyOverlay.removeAttribute('hidden');
  };
})();
