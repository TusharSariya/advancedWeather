import "maplibre-gl/dist/maplibre-gl.css";
import "./style.css";
import "./controls/style.css";
import { mountControls } from "./controls";
import { createBasemap, sites } from "./map";
const app = document.querySelector<HTMLElement>("#app")!;
app.innerHTML = `<div id="map" role="region" aria-label="Newfoundland interactive map"></div>
<header><a href="/avalon">Forecast map</a><a href="/walkthrough">Jupiter example</a><div class="brand"><span class="brand-icon">✳</span><span>ADVANCED WEATHER<small>FIELD ATLAS / NEWFOUNDLAND</small></span></div><span class="prototype">MAP EXPLORER · POC</span></header>
<section class="intro"><p class="eyebrow">47°–52° N / NORTH ATLANTIC</p><h1>Newfoundland</h1><p>Observing geography · illustrative town points</p></section>
<aside id="layer-controls"></aside><nav class="map-tools" aria-label="Map"><button id="fit">Fit island</button><button id="plus" aria-label="Zoom in">+</button><button id="minus" aria-label="Zoom out">−</button></nav>
<section class="sites" aria-label="Illustrative towns"><span class="eyebrow">ILLUSTRATIVE TOWNS</span><div>${sites.map((s, i) => `<button data-site="${s.id}" aria-pressed="false"><span class="number">0${i + 1}</span>${s.name}<span class="arrow">↗</span></button>`).join("")}</div></section>
<section id="readout" aria-live="polite">Select a town to explore. These points are illustrative.</section>
<section id="timeline" aria-label="Timeline"><span class="eyebrow">OBSERVING WINDOW</span><span>Weather timeline will appear here</span></section>
<div class="map-status"><span id="map-state" role="status"></span><button id="retry" hidden>Retry map</button></div>
<footer><span>Display geography only · Map host receives viewport requests.</span><span><a href="https://openfreemap.org">OpenFreeMap</a> · <a href="https://openmaptiles.org">© OpenMapTiles</a> · <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a></span></footer>`;
const params = new URLSearchParams(location.search);
export const basemap = createBasemap(document.querySelector("#map")!, {
  style: params.has("offline") ? "/test-style.json" : undefined,
  fail: params.get("fail") ?? undefined,
  onState(state) {
    app.dataset.mapState = state;
    document.querySelector("#map-state")!.textContent =
      state === "unavailable"
        ? "Map unavailable. Local readouts remain available. Retry to reconnect."
        : state === "ready"
          ? "Map ready"
          : "Loading geography…";
    (document.querySelector("#retry") as HTMLButtonElement).hidden =
      state !== "unavailable";
    app.dispatchEvent(new CustomEvent("mapstate", { detail: state }));
  },
  onSelect(site) {
    document.querySelector("#readout")!.textContent =
      `${site.name} · ${site.coordinates[1]}° N, ${Math.abs(site.coordinates[0])}° W · Illustrative town point`;
    document
      .querySelectorAll<HTMLButtonElement>("[data-site]")
      .forEach((b) =>
        b.setAttribute("aria-pressed", String(b.dataset.site === site.id)),
      );
    app.dispatchEvent(new CustomEvent("siteselect", { detail: site }));
  },
});
document.querySelector("#fit")!.addEventListener("click", basemap.fit);
document.querySelector("#retry")!.addEventListener("click", basemap.retry);
document
  .querySelector("#plus")!
  .addEventListener("click", () => basemap.zoom(1));
document
  .querySelector("#minus")!
  .addEventListener("click", () => basemap.zoom(-1));
document
  .querySelectorAll<HTMLButtonElement>("[data-site]")
  .forEach((b) => (b.onclick = () => basemap.select(b.dataset.site!)));
// A development-only hook allows offline integration tests without coupling production UI.
if (import.meta.env.DEV) Object.assign(window, { basemap });

export const controls = mountControls(app, basemap);
if (import.meta.env.DEV) Object.assign(window, { controls });

import { mountExtensions } from "./extensions/runtime";
export const extensions = mountExtensions(app, basemap, controls);
if (import.meta.hot)
  import.meta.hot.dispose(() => {
    void extensions.then((runtime) => runtime.dispose());
  });
