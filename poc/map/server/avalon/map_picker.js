/* Avalon locations and camera are kept in browser memory. */
(() => {
  const presets = Object.freeze([
    Object.freeze({presetId:'stjohns', label:'St. John’s', coordinates:Object.freeze([-52.71, 47.56])}),
    Object.freeze({presetId:'whitbourne', label:'Whitbourne', coordinates:Object.freeze([-53.55, 47.42])}),
  ]);
  const MAX_LAT = 85.05112878;
  const merc = latitude => {
    const lat = Math.max(-MAX_LAT, Math.min(MAX_LAT, latitude));
    return Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360)) * 180 / Math.PI;
  };
  const latitude = y => Math.atan(Math.sinh(y * Math.PI / 180)) * 180 / Math.PI;
  const valid = coordinates => Array.isArray(coordinates) && coordinates.length === 2
    && coordinates.every(Number.isFinite) && Math.abs(coordinates[0]) <= 180 && Math.abs(coordinates[1]) <= 90;
  const fitPoint = [(presets[0].coordinates[0] + presets[1].coordinates[0]) / 2,
    latitude((merc(presets[0].coordinates[1]) + merc(presets[1].coordinates[1])) / 2)];
  const blockers = 'header, .avalon-more[open] a, .avalon-layers-toggle, .avalon-layers[data-open="true"] #avalon-layers-panel, .avalon-focus-button, .clock, .avalon-timeline-controls, .avalon-timeline-resize, #credit, #legend, .loc, .zoom, #point-tools, #forecast-loading';
  const boxWidth = r => r.right - r.left;
  const boxHeight = r => r.bottom - r.top;

  function openArea(canvas) {
    const viewport = canvas.getBoundingClientRect();
    const full = {left:0, right:viewport.width, top:0, bottom:viewport.height};
    const obstacles = Array.from(document.querySelectorAll(blockers))
      .filter(el => el.checkVisibility({visibilityProperty:true, opacityProperty:true}))
      .map(el => {
        const r = el.getBoundingClientRect();
        return {
          left:Math.max(0, r.left - viewport.left - 5), right:Math.min(full.right, r.right - viewport.left + 5),
          top:Math.max(0, r.top - viewport.top - 5), bottom:Math.min(full.bottom, r.bottom - viewport.top + 5),
        };
      }).filter(r => boxWidth(r) > 0 && boxHeight(r) > 0);
    // A maximal empty rectangle has vertical edges at the canvas or an obstacle.
    const edges = [...new Set([0, full.right, ...obstacles.flatMap(r => [r.left, r.right])])].sort((a,b) => a-b);
    obstacles.sort((a,b) => a.top-b.top);
    let best = full, area = 0;
    for (let i = 0; i < edges.length; i++) {
      for (const right of edges.slice(i+1)) {
        const left = edges[i];
        let top = 0;
        const consider = bottom => {
          const r = {left, right, top, bottom};
          const size = boxWidth(r) * boxHeight(r);
          if (size > area) { best = r; area = size; }
        };
        for (const r of obstacles) {
          if (r.left >= right || r.right <= left) continue;
          consider(r.top);
          top = Math.max(top, r.bottom);
        }
        consider(full.bottom);
      }
    }
    return best;
  }

  window.createAvalonPicker = (canvas, repaint) => {
    const tools = document.querySelector('#point-tools');
    const start = tools.querySelector('#keyboard-point');
    const crosshair = document.querySelector('#point-crosshair');
    const status = document.querySelector('#point-status');
    const place = tools.querySelector('#point-preset');
    let selection = Object.freeze({origin:'preset', ...presets[0], revision:0});
    let center = fitPoint, fitted = true, scale = 1, projection, cursor = null, press = null;
    let area, displayedScale = 1;
    const setPosition = (element, [x,y]) => {
      element.style.left = x + 'px';
      element.style.top = y + 'px';
    };
    function cancel() {
      cursor = null;
      crosshair.hidden = true;
      start.setAttribute('aria-pressed','false');
    }
    function commit(next) {
      cancel();
      press = null;
      selection = Object.freeze({...next, coordinates:Object.freeze([...next.coordinates]), revision:selection.revision + 1});
      place.value = selection.presetId || '';
      status.textContent = selection.label + ' selected';
      center = selection.coordinates;
      if (fitted) scale = displayedScale;
      fitted = false;
      document.dispatchEvent(new CustomEvent('avalon:selectionchange', {detail:selection}));
      return true;
    }
    function selectPreset(id) {
      const preset = presets.find(item => item.presetId === id);
      return preset ? commit({origin:'preset', ...preset}) : false;
    }
    function selectMap(coordinates) {
      return valid(coordinates) && commit({origin:'map', coordinates, label:'Map point'});
    }
    function selectDevice(coordinates, {accuracyM, fixTimeUtc} = {}) {
      if (!valid(coordinates)) return false;
      const fix = {origin:'device', coordinates, label:'Device location'};
      if (Number.isFinite(accuracyM) && accuracyM >= 0) fix.accuracyM = accuracyM;
      if (typeof fixTimeUtc === 'string' && /T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(fixTimeUtc)
        && Number.isFinite(Date.parse(fixTimeUtc))) fix.fixTimeUtc = new Date(fixTimeUtc).toISOString();
      return commit(fix);
    }
    function fit() {
      cancel();
      center = fitPoint;
      fitted = true;
      scale = 1;
      repaint();
    }
    function reset() {
      scale = 1;
      fitted = false;
      return selectPreset(presets[0].presetId);
    }
    function centerSelection() {
      cancel();
      center = selection.coordinates;
      fitted = false;
      repaint();
    }
    function fitBounds(bounds) {
      if (!Array.isArray(bounds) || bounds.length !== 4 || !bounds.every(Number.isFinite)) return false;
      const [west, south, east, north] = bounds;
      if (!(west < east && south < north)) return false;
      cancel();
      const {width: w, height: h} = canvas.getBoundingClientRect();
      const baseScale = Math.min(Math.max(1, w) / 1.66, Math.max(1, h) / .99);
      const box = area || {left: 0, right: Math.max(1, w), top: 0, bottom: Math.max(1, h)};
      const spanX = Math.max(0.05, east - west);
      const spanY = Math.max(0.05, merc(north) - merc(south));
      const usableW = Math.max(40, boxWidth(box) - 48);
      const usableH = Math.max(40, boxHeight(box) - 48);
      const targetZ = Math.min(usableW / spanX, usableH / spanY);
      center = [(west + east) / 2, latitude((merc(south) + merc(north)) / 2)];
      fitted = false;
      scale = Math.min(2.6, Math.max(.05, targetZ / baseScale));
      repaint();
      return true;
    }
    function zoom(delta) {
      cancel();
      const previous = fitted ? displayedScale : scale;
      fitted = false;
      scale = Math.min(2.6, Math.max(.05, previous * 1.2 ** delta));
      repaint();
    }
    function layout(width, height) {
      area = openArea(canvas);
      const x = (area.left + area.right) / 2;
      const pinRoom = Math.min(60, boxHeight(area) / 3);
      const y = (area.top + area.bottom + pinRoom) / 2;
      const baseScale = Math.min(width / 1.66, height / .99);
      const townWidth = Math.abs(presets[0].coordinates[0] - presets[1].coordinates[0]);
      const townHeight = Math.abs(merc(presets[0].coordinates[1]) - merc(presets[1].coordinates[1]));
      const z = fitted ? Math.min(baseScale, Math.max(16,boxWidth(area)-116)/townWidth,
        Math.max(16,boxHeight(area)-pinRoom-16)/townHeight) : baseScale * scale;
      displayedScale = z / baseScale;
      const longitude = center[0], north = merc(center[1]);
      projection = {
        area,
        project: ([lon, lat]) => [x + (lon-longitude)*z, y - (merc(lat)-north)*z],
        unproject: ([px, py]) => [longitude + (px-x)/z, latitude(north-(py-y)/z)],
      };
      if (cursor) placeCursor();
      return projection;
    }
    function bounded([x,y]) {
      const pad = 10;
      const clamp = (value, lo, hi) => hi - lo <= pad*2 ? (hi+lo)/2 : Math.max(lo+pad, Math.min(hi-pad, value));
      return [clamp(x,area.left,area.right), clamp(y,area.top,area.bottom)];
    }
    function placeCursor() {
      const pixel = bounded(projection.project(cursor));
      cursor = projection.unproject(pixel);
      setPosition(crosshair, pixel);
    }
    function startKeyboard() {
      if (cursor) {
        cancel();
        start.focus({preventScroll:true});
        return;
      }
      if (!projection) return;
      cursor = selection.coordinates;
      placeCursor();
      crosshair.hidden = false;
      start.setAttribute('aria-pressed','true');
      canvas.focus({preventScroll:true});
    }
    start.onpointerdown = event => { if (cursor) event.preventDefault(); };
    start.onclick = startKeyboard;
    tools.querySelector('#center-point').onclick = centerSelection;
    tools.querySelector('#reset-point').onclick = reset;
    place.onchange = () => selectPreset(place.value);
    canvas.addEventListener('blur',cancel);
    canvas.addEventListener('keydown', event => {
      if (!cursor) return;
      const directions = {ArrowLeft:[-1,0], ArrowRight:[1,0], ArrowUp:[0,-1], ArrowDown:[0,1]};
      const direction = directions[event.key];
      if (!direction && !['Enter',' ','Escape'].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      if (direction) {
        const step = event.shiftKey ? 1 : 12;
        const pixel = projection.project(cursor).map((p,i) => p + direction[i]*step);
        cursor = projection.unproject(bounded(pixel));
        placeCursor();
        return;
      }
      if (event.key !== 'Escape') selectMap(cursor);
      cancel();
      start.focus({preventScroll:true});
    });

    // Use the transform from pointerdown so a closing overlay cannot move the hit.
    document.addEventListener('pointerdown', event => {
      if (press) press = null;
      if (event.target !== canvas || event.button !== 0 || !event.isPrimary || !projection) return;
      const r = canvas.getBoundingClientRect();
      press = {id:event.pointerId, x:event.clientX, y:event.clientY, left:r.left, top:r.top, unproject:projection.unproject};
    }, true);
    const moved = (event, point) => Math.hypot(event.clientX-point.x, event.clientY-point.y) > 8;
    document.addEventListener('pointermove', event => {
      if (press && event.pointerId === press.id && moved(event,press)) press = null;
    }, true);
    document.addEventListener('pointercancel', () => { press = null; }, true);
    document.addEventListener('pointerup', event => {
      if (!press || press.id !== event.pointerId) return;
      const point = press;
      press = null;
      if (!moved(event,point) && document.elementFromPoint(event.clientX,event.clientY) === canvas)
        selectMap(point.unproject([event.clientX-point.left,event.clientY-point.top]));
    }, true);

    // project() and unproject() exchange WGS84 [longitude, latitude] and canvas-local CSS pixels.
    // Successful selections emit avalon:selectionchange on document after incrementing the revision.
    // Consumers with asynchronous work can compare their captured revision against current().
    // Camera commands and failed validations leave the selection and revision intact.
    window.AvalonSelection = Object.freeze({
      current:() => selection, selectPreset, selectMap, selectDevice, reset, center:centerSelection, fit, fitBounds,
      project:coordinates => projection?.project(coordinates),
      unproject:pixel => projection?.unproject(pixel),
    });
    return {presets, layout, zoom, get scale() { return scale; }, setPosition, cancel};
  };
})();
