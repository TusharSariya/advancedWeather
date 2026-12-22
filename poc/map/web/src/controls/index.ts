import { FrameController, validateManifest, type State } from "../frames";
import contract from "../frames/contract.json";
import { WeatherRenderer, sample, type Plane } from "../weather";
import { createBasemap, sites } from "../map";

export function formatTime(index: number) {
  return (
    new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/St_Johns",
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(new Date(contract.frames[index].valid_utc)) + " NST"
  );
}
/** Public integration surface; subscriptions include requested and committed frame state. */
export function mountControls(
  app: HTMLElement,
  map: ReturnType<typeof createBasemap>,
) {
  const query = <T extends HTMLElement>(selector: string) =>
    app.querySelector<T>(selector)!;
  const clock = new FrameController(contract);
  let manifestReady = false;
  let manifestError = false;
  let manifestLoading = false;
  let renderer: WeatherRenderer | undefined;
  let detachMap = () => {};
  let selected: [number, number] | undefined;
  const settings = {
    cloud: { visible: true, opacity: 0.7 },
    fog: { visible: false, opacity: 0.5 },
  };
  query(".intro").innerHTML =
    '<p class="eyebrow">NORTH ATLANTIC / FIELD ATLAS</p><h1>Newfoundland</h1><p>Explore the evening scene</p>';
  query(".prototype").textContent = "FIELD ATLAS";
  query("#layer-controls").innerHTML =
    '<button id="open-layers">Layers & opacity</button><dialog aria-labelledby="layer-heading"><h1 id="layer-heading">Weather layers</h1><div id="settings"></div><form method="dialog"><button autofocus>Done</button></form></dialog>';
  const dialog = query<HTMLDialogElement>("dialog");
  query("#open-layers").onclick = () => dialog.showModal();
  query("#settings").innerHTML = (["cloud", "fog"] as Plane[])
    .map(
      (p) =>
        `<section><label class="toggle"><input type="checkbox" id="${p}" ${settings[p].visible ? "checked" : ""}> ${p === "cloud" ? "Cloud fraction" : "Fog flag"}</label><label for="${p}-opacity">${p === "cloud" ? "Cloud" : "Fog"} opacity <output id="${p}-value">${settings[p].opacity * 100}%</output></label><input id="${p}-opacity" type="range" min="0" max="100" value="${settings[p].opacity * 100}"></section>`,
    )
    .join("");
  query("#timeline").innerHTML =
    '<div class="time-heading"><span class="eyebrow">SIMULATED WEATHER · 15 MIN STEPS</span><strong id="valid-time"></strong></div><div id="weather-status" role="status"></div><div class="transport"><button id="previous" aria-label="Previous frame">←</button><button id="play">Play</button><button id="next" aria-label="Next frame">→</button><label class="scrubber">Scene time<input id="seek" type="range" min="0" max="18" step="1" value="6"></label></div><div class="time-labels"><span>Jan 9 · 20:30</span><span>Jan 10 · 01:00 NST</span></div><button id="retry-weather" hidden>Retry weather</button>';
  query("#readout").innerHTML =
    '<div id="coordinates">Illustrative town points</div><div id="readings"></div><div id="point-reading"></div><div id="legend"></div>';
  const legend = () => {
    query("#legend").innerHTML =
      `${settings.cloud.visible ? "<span>Cloud fraction · 0% ░▒▓ 100%</span>" : ""}${settings.fog.visible ? "<span>Fog flag · amber /// = present</span>" : ""}<span>Unknown · grey crosshatch ×</span>`;
    for (const p of ["cloud", "fog"] as Plane[])
      renderer?.setLayer(p, settings[p].visible, settings[p].opacity);
  };
  for (const p of ["cloud", "fog"] as Plane[]) {
    query<HTMLInputElement>(`#${p}`).onchange = (e) => {
      settings[p].visible = (e.target as HTMLInputElement).checked;
      legend();
    };
    query<HTMLInputElement>(`#${p}-opacity`).oninput = (e) => {
      const value = +(e.target as HTMLInputElement).value;
      settings[p].opacity = value / 100;
      query(`#${p}-value`).textContent = `${value}%`;
      legend();
    };
  }
  function reading(state: Readonly<State>, coordinates: [number, number]) {
    if (!state.displayed || state.status === "data-error")
      return "Weather unavailable · retry weather";
    const value = sample(state.displayed, ...coordinates);
    if (value.state === "outside-coverage")
      return "Outside scene coverage · select a town";
    return `Cloud ${value.cloud === null ? "unknown" : value.cloud + "%"} · Fog ${value.fog === null ? "unknown" : value.fog ? "present" : "absent"}`;
  }
  function render(state: Readonly<State>) {
    const failed = state.status.endsWith("error");
    query("#valid-time").textContent =
      state.displayed && state.status !== "data-error"
        ? formatTime(state.displayed.index)
        : "No displayed frame";
    query("#weather-status").textContent = manifestError
      ? "Scene unavailable. Retry weather to load the manifest."
      : failed
        ? state.status === "render-error"
          ? "Weather overlay unavailable. Text readings remain available. Retry weather."
          : "Weather unavailable. Retry weather to recover."
        : state.status === "ready"
          ? "Simulated scene ready"
          : `Loading requested ${formatTime(state.requestedIndex)}; weather overlay hidden.`;
    query<HTMLButtonElement>("#retry-weather").hidden =
      !failed && !manifestError;
    query<HTMLInputElement>("#seek").value = String(state.requestedIndex);
    query("#seek").setAttribute(
      "aria-valuetext",
      formatTime(state.requestedIndex),
    );
    query("#play").textContent = state.playing ? "Pause" : "Play";
    query<HTMLButtonElement>("#previous").disabled = state.requestedIndex === 0;
    query<HTMLButtonElement>("#next").disabled = state.requestedIndex === 18;
    query("#readings").innerHTML = sites
      .map(
        (site) =>
          `<div><strong>${site.name}</strong><span>${reading(state, site.coordinates)}</span></div>`,
      )
      .join("");
    query("#point-reading").textContent = selected
      ? `Inspected point · ${reading(state, selected)}`
      : "";
    app.dispatchEvent(new CustomEvent("framechange", { detail: state }));
  }
  query("#previous").onclick = () => manifestReady && clock.step(-1);
  query("#next").onclick = () => manifestReady && clock.step(1);
  query("#play").onclick = () =>
    manifestReady && (clock.state.playing ? clock.pause() : clock.play());
  query<HTMLInputElement>("#seek").oninput = (e) =>
    manifestReady && clock.seek(+(e.target as HTMLInputElement).value);
  query("#retry-weather").onclick = () =>
    manifestReady ? clock.retry() : void loadManifest();
  // The shell owns selection and coordinates; restore composed readings after its callback.
  app.addEventListener("siteselect", (event) => {
    const site = (event as CustomEvent).detail;
    query("#readout").innerHTML =
      `<div id="coordinates">${site.name} · ${site.coordinates[1]}° N, ${Math.abs(site.coordinates[0])}° W · Illustrative town point</div><div id="readings"></div><div id="point-reading"></div><div id="legend"></div>`;
    selected = undefined;
    render(clock.state);
    legend();
  });
  const bindMap = () => {
    detachMap();
    renderer?.dispose();
    renderer = undefined;
    const instance = map.getMap();
    if (instance) {
      renderer = new WeatherRenderer(instance, map.labelLayer());
      legend();
      const reload = () => {
        if (manifestReady) clock.setRenderer(renderer ?? null);
      };
      instance.on("style.load", reload);
      detachMap = () => {
        instance.off("style.load", reload);
      };
      instance.on("click", (event) => {
        selected = [event.lngLat.lng, event.lngLat.lat];
        render(clock.state);
      });
    }
    if (manifestReady) clock.setRenderer(renderer ?? null);
  };
  app.addEventListener("mapstate", bindMap);
  const breakpoint = matchMedia("(max-width:700px)");
  breakpoint.addEventListener("change", () =>
    requestAnimationFrame(() => map.fit()),
  );
  clock.subscribe(render);
  legend();
  bindMap();
  async function loadManifest() {
    if (manifestLoading) return;
    manifestLoading = true;
    query("#weather-status").textContent = "Loading scene manifest…";
    try {
      const response = await fetch("/api/v1/scenes/newfoundland-evening", {
        signal: AbortSignal.timeout(10000),
        redirect: "error",
      });
      if (!response.ok) throw Error("Scene unavailable");
      validateManifest(await response.json());
      manifestReady = true;
      manifestError = false;
      clock.setRenderer(renderer ?? null);
    } catch {
      manifestError = true;
      query("#weather-status").textContent =
        "Scene unavailable. Retry weather to load the manifest.";
      query<HTMLButtonElement>("#retry-weather").hidden = false;
    } finally {
      manifestLoading = false;
    }
  }
  void loadManifest();
  return {
    clock,
    subscribe: clock.subscribe.bind(clock),
    getMap: map.getMap,
    getValidFrame: () => clock.state.displayed,
    events: app,
  };
}
