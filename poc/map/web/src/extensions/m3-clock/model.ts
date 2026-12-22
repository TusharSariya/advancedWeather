export interface Provenance {
  units: string;
  packageId: string;
  run: string;
  source: string;
  synthetic: boolean;
  issueUtc: string | null;
  releaseUtc: string | null;
  fullReceiptUtc: string;
  revision: string;
  validUtc?: string;
  cutoffUtc?: string;
}
export interface Area {
  generation: number;
  provenance: Provenance;
  cells: {
    index: number;
    lat: number;
    lon: number;
    corners: number[][];
    value: number | null;
  }[];
  sites: Record<string, number>;
  coverage: { status: string };
}
export interface ProviderState {
  packageId: string;
  generation: number;
  run: string;
  validUtc: string;
  cutoffUtc: string;
  receipt: string;
  issueUtc: string | null;
  releaseUtc: string | null;
  loading: boolean;
  error: string | null;
  area: Area | null;
}
interface Package {
  provenance: Provenance;
  coverage: { nativeTimes: string[] };
}
const base = "/api/extensions/v1/m3_packages";
export function local(utc: string) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZoneName: "short",
  }).format(new Date(utc));
}
export function createClock(fetcher: typeof fetch = fetch) {
  let packages: Package[] = [],
    times: string[] = [],
    state: ProviderState | null = null,
    unavailable: ProviderState | null = null,
    timer: ReturnType<typeof setInterval> | undefined,
    initializing: Promise<void> | undefined;
  const listeners = new Set<(s: ProviderState) => void>();
  const emit = () => {
    if (state) listeners.forEach((fn) => fn({ ...state! }));
  };
  async function select(index: number) {
    if (!state || !times[index]) return;
    const generation = state.generation + 1;
    state = {
      ...state,
      generation,
      validUtc: times[index],
      loading: true,
      error: null,
      area: null,
    };
    emit();
    const expected = { ...state };
    const metadata = packages.find(
      (p) => p.provenance.packageId === expected.packageId,
    )!.provenance;
    try {
      const q = new URLSearchParams({
        run: expected.run,
        validUtc: expected.validUtc,
        cutoffUtc: expected.cutoffUtc,
        generation: String(generation),
        west: "-54.5",
        east: "-52",
        south: "46.5",
        north: "48.5",
      });
      const response = await fetcher(
        `${base}/${encodeURIComponent(expected.packageId)}/area?${q}`,
      );
      if (!response.ok) throw Error("Frame unavailable");
      const area: Area = await response.json();
      if (state.generation !== generation) return;
      if (
        area.generation !== generation ||
        area.provenance.packageId !== expected.packageId ||
        area.provenance.run !== expected.run ||
        area.provenance.validUtc !== expected.validUtc ||
        area.provenance.cutoffUtc !== expected.cutoffUtc
      )
        throw Error("Response identity mismatch");
      for (const key of [
        "source",
        "synthetic",
        "revision",
        "fullReceiptUtc",
        "units",
        "issueUtc",
        "releaseUtc",
      ] as const)
        if (area.provenance[key] !== metadata[key])
          throw Error("Response provenance mismatch");
      if (
        area.provenance.units !== "%" ||
        !Array.isArray(area.cells) ||
        !area.sites ||
        !area.coverage ||
        !["available", "outside"].includes(area.coverage.status) ||
        area.cells.some(
          (c) =>
            !Number.isInteger(c.index) ||
            !Number.isFinite(c.lat) ||
            !Number.isFinite(c.lon) ||
            !(
              c.value === null ||
              (Number.isFinite(c.value) && c.value >= 0 && c.value <= 100)
            ) ||
            !Array.isArray(c.corners) ||
            c.corners.length !== 4 ||
            c.corners.some(
              (v) =>
                !Array.isArray(v) ||
                v.length !== 2 ||
                !v.every(Number.isFinite),
            ),
        )
      )
        throw Error("Malformed area response");
      state = { ...state, loading: false, area };
      emit();
    } catch (e) {
      if (state.generation === generation) {
        state = { ...state, loading: false, error: String(e), area: null };
        emit();
      }
    }
  }
  function pause() {
    clearInterval(timer);
    timer = undefined;
  }
  function choose(id: string) {
    pause();
    const p = packages.find((p) => p.provenance.packageId === id);
    if (!p) return;
    const m = p.provenance;
    times = [...new Set(p.coverage.nativeTimes)].sort();
    state = {
      packageId: id,
      generation: (state?.generation ?? 0) + 1,
      run: m.run,
      validUtc: times[0] ?? "",
      cutoffUtc: m.fullReceiptUtc,
      receipt: m.fullReceiptUtc,
      issueUtc: m.issueUtc,
      releaseUtc: m.releaseUtc,
      loading: false,
      error: times.length ? null : "No native times",
      area: null,
    };
    emit();
    void select(0);
  }
  return {
    get unavailable() {
      return unavailable;
    },
    get state() {
      return state;
    },
    get times() {
      return times;
    },
    get packages() {
      return packages;
    },
    select,
    choose,
    pause,
    subscribe(fn: (s: ProviderState) => void) {
      listeners.add(fn);
      if (state) fn({ ...state });
      return () => {
        listeners.delete(fn);
      };
    },
    init() {
      if (initializing) return initializing;
      initializing = (async () => {
        try {
          const r = await fetcher(`${base}/catalogue`);
          if (!r.ok) throw Error("Catalogue unavailable");
          packages = (await r.json()).packages;
          packages.sort(
            (a, b) =>
              Number(
                b.provenance.source === "HRDPS" && !b.provenance.synthetic,
              ) -
                Number(
                  a.provenance.source === "HRDPS" && !a.provenance.synthetic,
                ) ||
              Date.parse(b.provenance.run) - Date.parse(a.provenance.run),
          );
          if (!packages.length) throw Error("No retained packages");
          choose(packages[0].provenance.packageId);
        } catch {
          pause();
          packages = [];
          times = [];
          unavailable = {
            packageId: "",
            generation: (state?.generation ?? 0) + 1,
            run: "",
            validUtc: "",
            cutoffUtc: "",
            receipt: "",
            issueUtc: null,
            releaseUtc: null,
            loading: false,
            area: null,
            error:
              "No local forecast is available. Configure M3_STORE with a retained package, then reload to try again.",
          };
        }
      })();
      return initializing;
    },
    play() {
      pause();
      if (!times.length) return;
      timer = setInterval(() => {
        const i = times.indexOf(state?.validUtc ?? "");
        if (i >= times.length - 1) {
          pause();
          return;
        }
        void select(i + 1);
        if (i + 1 === times.length - 1) pause();
      }, 1000);
    },
  };
}
export const providerClock = createClock();
export const subscribeProvider = providerClock.subscribe;
export function mountClock(
  host: HTMLElement,
  onFrame: (state: ProviderState) => void,
): () => void {
  const view = document.createElement("section");
  view.setAttribute("aria-label", "Provider time");
  view.style.cssText = "max-width:100%;overflow-wrap:anywhere";
  const packageSelect = document.createElement("select");
  packageSelect.setAttribute("aria-label", "Forecast package");
  packageSelect.style.maxWidth = "100%";
  const slider = document.createElement("input");
  slider.type = "range";
  slider.min = "0";
  slider.step = "1";
  slider.setAttribute("aria-label", "Provider valid time");
  slider.style.width = "100%";
  const ticks = document.createElement("div"),
    status = document.createElement("p"),
    heading = document.createElement("strong");
  status.setAttribute("role", "status");
  ticks.style.cssText =
    "display:flex;justify-content:space-between;font-size:12px;gap:4px;flex-wrap:wrap";
  const details = document.createElement("details"),
    summary = document.createElement("summary"),
    provenance = document.createElement("p");
  summary.textContent = "Source & UTC details";
  details.append(summary, provenance);
  const actions = document.createElement("div");
  actions.style.cssText = "display:flex;gap:8px;margin:10px 0";
  const play = document.createElement("button");
  play.textContent = "▶ Play";
  play.onclick = () => providerClock.play();
  const pause = document.createElement("button");
  pause.textContent = "Ⅱ Pause";
  pause.onclick = () => providerClock.pause();
  for (const button of [play, pause])
    button.style.cssText =
      "background:#183a46;color:#edf6f6;border:1px solid #6d959f;border-radius:8px;min-height:40px;padding:8px 16px;cursor:pointer";
  actions.append(play, pause);
  packageSelect.disabled =
    slider.disabled =
    play.disabled =
    pause.disabled =
      true;
  slider.hidden = actions.hidden = true;
  actions.style.display = "none";
  packageSelect.onchange = () => providerClock.choose(packageSelect.value);
  slider.oninput = () => {
    providerClock.pause();
    void providerClock.select(Number(slider.value));
  };
  view.append(packageSelect, heading, slider, ticks, actions, status, details);
  heading.style.cssText = "display:block;margin:12px 0";
  host.append(view);
  let disposed = false,
    packageKey = "",
    timesKey = "";
  const render = (s: ProviderState) => {
    const key = providerClock.packages
      .map((p) => p.provenance.packageId)
      .join("|");
    if (key !== packageKey) {
      packageKey = key;
      packageSelect.replaceChildren(
        ...providerClock.packages.map((p) => {
          const o = document.createElement("option");
          o.value = p.provenance.packageId;
          o.textContent = `${p.provenance.synthetic ? "Synthetic" : "Retained"} ${p.provenance.source} ${p.provenance.run}`;
          return o;
        }),
      );
    }
    packageSelect.value = s.packageId;
    slider.max = String(Math.max(0, providerClock.times.length - 1));
    slider.value = String(providerClock.times.indexOf(s.validUtc));
    slider.disabled = !s.validUtc;
    slider.hidden = actions.hidden = ticks.hidden = !s.validUtc;
    actions.style.display = s.validUtc ? "flex" : "none";
    ticks.style.display = s.validUtc ? "flex" : "none";
    play.disabled = pause.disabled = !s.validUtc;
    packageSelect.disabled = !providerClock.packages.length;
    packageSelect.hidden = !providerClock.packages.length;
    details.hidden = !s.packageId;
    slider.setAttribute(
      "aria-valuetext",
      s.validUtc ? `${local(s.validUtc)} (${s.validUtc})` : "Unavailable",
    );
    heading.textContent = s.validUtc
      ? local(s.validUtc)
      : "No valid times available";
    const nextTimes = providerClock.times.join("|");
    if (timesKey !== nextTimes) {
      timesKey = nextTimes;
      ticks.replaceChildren(
        ...providerClock.times.map((t, i) => {
          const tick = document.createElement("span");
          tick.textContent = new Intl.DateTimeFormat("en-CA", {
            timeZone: "America/St_Johns",
            hour: "2-digit",
            minute: "2-digit",
            hourCycle: "h23",
          }).format(new Date(t));
          tick.title = local(t) + " (" + t + ")";
          if (
            i &&
            Date.parse(t) - Date.parse(providerClock.times[i - 1]) > 3600000
          )
            tick.prepend("Gap · ");
          return tick;
        }),
      );
    }
    status.textContent = s.loading
      ? "Loading frame; previous pixels cleared."
      : s.error
        ? `Unavailable: ${s.error}`
        : s.area?.coverage.status === "outside"
          ? "No cells in this area."
          : "Native hourly frames · missing values remain masked.";
    provenance.textContent = `Valid UTC ${s.validUtc || "unavailable"}. Run ${s.run}; issue ${s.issueUtc ?? "unknown"}; release ${s.releaseUtc ?? "unknown"}; complete receipt ${s.receipt}; cutoff ${s.cutoffUtc}; age since run ${(Math.max(0, Date.now() - Date.parse(s.run)) / 3600000).toFixed(1)} hours. Package ${s.packageId}.`;
    if (!s.packageId) provenance.textContent = "No retained package selected.";
    onFrame(s);
  };
  const off = providerClock.subscribe(render);
  void providerClock.init().then(() => {
    if (!disposed && providerClock.unavailable)
      render(providerClock.unavailable);
  });
  return () => {
    disposed = true;
    providerClock.pause();
    off();
    view.remove();
  };
}
