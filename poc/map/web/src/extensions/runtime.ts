import type { Extension, ExtensionContext, Cleanup, Selection } from "./api";
import contract from "../frames/contract.json";
export async function mountExtensions(
  app: HTMLElement,
  basemap: ExtensionContext["basemap"],
  controls: ExtensionContext["controls"],
  modules = import.meta.glob("./*/index.ts"),
) {
  const cleanups: Cleanup[] = [];
  const listeners = new Set<(s: Readonly<Selection>) => void>();
  let selection: Selection = {
    scene: contract.scene_id,
    scenario: contract.scenario_id,
    source: "v1",
    site: null,
    target: null,
    cutoff: contract.decision_utc,
    validUTC: null,
    frameStatus: "loading",
    generation: 0,
  };
  const shell = document.createElement("section");
  shell.hidden = true;
  shell.id = "extension-shell";
  shell.setAttribute("aria-label", "Explorer features");
  Object.assign(shell.style, {
    position: "absolute",
    top: "185px",
    right: "12px",
    maxWidth: "calc(100vw - 24px)",
    width: "340px",
    maxHeight: "65vh",
    overflow: "auto",
    zIndex: "5",
    background: "#10252b",
    color: "#fff",
  });
  const nav = document.createElement("select");
  nav.setAttribute("aria-label", "Explorer panel");
  nav.add(new Option("Choose a feature", ""));
  const host = document.createElement("div");
  shell.append(nav, host);
  app.append(shell);
  const panels = new Map<
    string,
    {
      panel: Parameters<ExtensionContext["panel"]>[0];
      option: HTMLOptionElement;
    }
  >();
  let active = "";
  let unmount: Cleanup | void;
  let parked: { host: HTMLElement; cleanup: Cleanup | void } | undefined;
  const forecastHost = document.createElement("div");
  forecastHost.className = "retained-forecast";
  shell.insertBefore(forecastHost, host);
  const forecastStyle = document.createElement("style");
  forecastStyle.textContent = ".retained-forecast:empty{display:none}.retained-forecast .m3-cloud> :not([data-persistent-clock]){display:none!important}.retained-forecast{border-bottom:1px solid #7895a2;margin-bottom:12px;padding-bottom:8px}.retained-forecast [data-persistent-clock] details{display:none}.retained-forecast [data-persistent-clock] section{font-size:12px}";
  shell.append(forecastStyle);
  const report = (error: unknown) => {
    console.warn("Optional extension unavailable", error);
  };
  const safely = (fn: Cleanup) => {
    try {
      fn();
    } catch (e) {
      report(e);
    }
  };
  function openPanel(id: string) {
    if (id === active) return;
    const preserve = id.startsWith("m4-");
    if (preserve && !parked && active !== "m3-cloud" && panels.has("m3-cloud")) {
      openPanel("m3-cloud");
    }
    if (active === "m3-cloud" && preserve) {
      while (host.firstChild) forecastHost.append(host.firstChild);
      forecastHost.querySelectorAll<HTMLElement>("[data-persistent-clock]").forEach(n => n.hidden = false);
      parked = { host: forecastHost, cleanup: unmount };
      unmount = undefined;
    } else if (unmount) safely(unmount);
    unmount = undefined;
    if (parked && id === "m3-cloud") {
      host.replaceChildren(...Array.from(forecastHost.childNodes));
      unmount = parked.cleanup;
      parked = undefined;
      active = id;
      nav.value = id;
      return;
    }
    if (parked && !preserve) {
      if (parked.cleanup) safely(parked.cleanup);
      parked = undefined;
      forecastHost.replaceChildren();
    }
    host.replaceChildren();
    active = id;
    nav.value = id;
    const item = panels.get(id);
    if (item)
      try {
        unmount = item.panel.mount(host);
      } catch (e) {
        report(e);
        host.textContent = "Feature unavailable";
      }
  }
  nav.onchange = () => openPanel(nav.value);
  const base = {
    app,
    basemap,
    controls,
    getSelection: () => Object.freeze({ ...selection }),
    select(patch: Partial<Omit<Selection, "generation">>) {
      if (
        Object.entries(patch).every(
          ([key, value]) => selection[key as keyof Selection] === value,
        )
      )
        return;
      selection = {
        ...selection,
        ...patch,
        generation: selection.generation + 1,
      };
      for (const listener of listeners)
        safely(() => listener(Object.freeze({ ...selection })));
      app.dispatchEvent(
        new CustomEvent("selectionchange", { detail: { ...selection } }),
      );
    },
    openPanel,
    report,
  };
  const site = (event: Event) =>
    base.select({ site: (event as CustomEvent).detail.id });
  app.addEventListener("siteselect", site);
  cleanups.push(() => app.removeEventListener("siteselect", site));
  cleanups.push(
    controls.subscribe((state) =>
      base.select({
        validUTC:
          state.status === "ready"
            ? (state.displayed?.validTime ?? null)
            : null,
        frameStatus: state.status,
      }),
    ),
  );
  for (const [path, load] of Object.entries(modules).sort()) {
    const owned: Cleanup[] = [];
    const track = (cleanup: Cleanup) => {
      owned.push(cleanup);
      return cleanup;
    };
    const context: ExtensionContext = {
      ...base,
      onCleanup: track,
      subscribe(listener) {
        listeners.add(listener);
        const dispose = track(() => listeners.delete(listener));
        listener(base.getSelection());
        return dispose;
      },
      panel(panel) {
        if (panels.has(panel.id)) throw Error("Duplicate panel");
        const option = new Option(
          `${panel.group ? panel.group + " · " : ""}${panel.title}`,
          panel.id,
        );
        // Detailed source views stay reachable through the searchable catalogue.
        if (panel.id.startsWith("m4-source-")) option.hidden = true;
        nav.add(option);
        shell.hidden = false;
        panels.set(panel.id, { panel, option });
        return track(() => {
          if (active === panel.id) openPanel("");
          panels.delete(panel.id);
          shell.hidden = panels.size === 0;
          option.remove();
        });
      },
      layer(layer) {
        const cleanup = layer.mount(context);
        return track(cleanup || (() => {}));
      },
    };
    try {
      const module = (await load()) as { default?: Extension };
      const extension = module.default;
      if (!extension || extension.version !== 1 || !extension.id)
        throw Error(`Invalid extension: ${path}`);
      const cleanup = extension.activate(context);
      if (cleanup) track(cleanup);
      cleanups.push(() => owned.reverse().forEach(safely));
    } catch (error) {
      owned.reverse().forEach(safely);
      report(error);
    }
  }
  return {
    ...base,
    dispose() {
      openPanel("");
      cleanups.reverse().forEach(safely);
      listeners.clear();
      shell.remove();
    },
  };
}
