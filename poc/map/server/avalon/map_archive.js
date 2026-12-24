/* Archive-backed map data: the source catalogue, frames, grids and change checks. */
(() => {
  const POLL_MS = 5000;
  const grids = new Map();
  const frames = new Map();
  let catalogue = {available:false, sources:[]};

  const json = async (path, options) => {
    const response = await fetch(path, options);
    if (!response.ok) throw Error('Archive request failed');
    return response.json();
  };

  async function load() {
    try {
      const next = await json('/avalon/map/catalogue');
      if (!Array.isArray(next?.sources)) throw Error('Invalid catalogue');
      catalogue = next;
      frames.clear();
    } catch {
      // Keep the last catalogue. Without one the page shows only the older captures.
    }
    return catalogue;
  }

  const source = model => catalogue.sources.find(item => item.id === model);

  function grid(version) {
    if (!grids.has(version)) {
      grids.set(version, json('/avalon/map/grid?version=' + encodeURIComponent(version))
        .catch(error => { grids.delete(version); throw error; }));
    }
    return grids.get(version);
  }

  // A frame holds values in grid order. Missing values stay null.
  function frame(model, field, valid) {
    const path = '/avalon/map/frame?' + new URLSearchParams({model, field, valid});
    if (!frames.has(path)) {
      const request = (async () => {
        const data = await json(path);
        if (data.why) return data;
        const {cells} = await grid(data.gridVersion);
        return {...data, cells:cells.map((cell, i) => ({...cell, value:data.values[i]}))};
      })().catch(() => {
        frames.delete(path);
        return {why:'Local archive frame unavailable', store:'archive'};
      });
      frames.set(path, request);
      request.then(data => { if (data.why) frames.delete(path); });
      if (frames.size > 48) frames.delete(frames.keys().next().value);
    }
    return frames.get(path);
  }

  // Calls onChange after the archive's forecast catalogues change.
  function watch(onChange) {
    let timer;
    const check = async () => {
      clearTimeout(timer);
      if (document.visibilityState !== 'visible') return;
      try {
        const {revision} = await json('/avalon/map/revision');
        if (revision !== catalogue.revision) {
          await load();
          onChange();
        }
      } catch { /* The server is away. Keep what is shown and try again. */ }
      timer = setTimeout(check, POLL_MS);
    };
    document.addEventListener('visibilitychange', check);
    timer = setTimeout(check, POLL_MS);
  }

  window.AvalonArchive = Object.freeze({
    load, frame, grid, source, watch,
    current:() => catalogue,
  });
})();
