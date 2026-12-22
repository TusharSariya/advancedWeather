import type { Extension } from "../api";
import { providerClock, subscribeProvider, local } from "../m3-clock/model";
import { textElement as el } from "../kit/primitives";
import "./style.css";

/** Optional downstream view; its disposer runs before leaving comparison. */
export interface CompareMount {
  host: HTMLElement;
  dispose?: () => void;
}
export default {
  id: "m3-selection",
  version: 1,
  activate(context) {
    let cleanup: (() => void) | undefined;
    let current: HTMLElement | null = null;
    let deepLink = new URLSearchParams(location.search).get("forecast") === "1";
    function attach(root: HTMLElement) {
      const button = el("button", "Compare sites");
      button.dataset.compareSites = "";
      root.querySelector("h2")?.after(button);
      const notice = el(
        "p",
        new URLSearchParams(location.search).get("offline") === "1"
          ? "Offline · background tiles disabled"
          : "",
      );
      notice.className = "m3-selection-note";
      button.after(notice);
      let close: (() => void) | undefined;
      button.onclick = () => {
        if (close) return;
        providerClock.pause();
        const hidden = new Map<HTMLElement, boolean | "until-found">();
        Array.from(root.children).forEach((node) => {
          if (
            node instanceof HTMLElement &&
            node.tagName !== "STYLE" &&
            !(
              node.getAttribute("role") === "status" &&
              node ===
                Array.from(
                  root.querySelectorAll(':scope > p[role="status"]'),
                ).at(-1)
            )
          ) {
            hidden.set(node, node.hidden);
            node.hidden = true;
          }
        });
        const view = el("section", "");
        view.className = "m3-selection";
        view.setAttribute("aria-label", "Site comparison");
        const back = el("button", "← Back to Forecast");
        const title = el("h2", "Compare sites");
        const status = el(
          "p",
          "No retained forecast selected. Return to Forecast to check local package availability.",
        );
        status.setAttribute("role", "status");
        const cards = el("div", "");
        cards.className = "m3-selection-cards";
        const provenance = el("details", "");
        provenance.append(el("summary", "Selection & UTC details"));
        const identity = el("p", "");
        provenance.append(identity);
        const retry = el("button", "Retry selected local frame");
        retry.onclick = () =>
          void providerClock.select(
            providerClock.times.indexOf(providerClock.state?.validUtc ?? ""),
          );
        const slot = el("div", "");
        slot.dataset.m3TripControls = "";
        view.append(
          back,
          title,
          status,
          slot,
          cards,
          retry,
          provenance,
          el(
            "p",
            "Native total cloud only. Missing values remain unknown. Hourly samples do not establish continuous clear minutes or observing success.",
          ),
        );
        retry.hidden = true;
        root.append(view);
        const off = subscribeProvider((s) => {
          cards.replaceChildren();
          retry.hidden = !s.error;
          status.textContent = s.loading
            ? "Loading selected forecast; previous readings cleared."
            : s.error
              ? "Forecast unavailable. Retry the local frame or return to Forecast and choose a retained package."
              : `${s.area?.provenance.synthetic ? "Synthetic fixture" : "Historical " + (s.area?.provenance.source ?? "forecast")} · ${s.validUtc ? local(s.validUtc) : "No valid time"} · America/St_Johns`;
          identity.textContent = `Run ${s.run}. Issue ${s.issueUtc ?? "unknown"}. Complete receipt ${s.receipt}. Cutoff ${s.cutoffUtc}. Valid UTC ${s.validUtc}. Generation ${s.generation}. Package ${s.packageId}.`;
          if (s.loading || s.error || !s.area) return;
          for (const [key, label] of [
            ["stjohns", "St. John’s"],
            ["whitbourne", "Whitbourne"],
          ]) {
            const cell = s.area.cells.find(
              (c) => c.index === s.area!.sites[key],
            );
            const card = el("article", "");
            card.append(
              el("h3", label),
              el(
                "strong",
                !cell
                  ? "Outside retained crop"
                  : cell.value === null
                    ? "Missing / masked"
                    : `${Number(cell.value.toFixed(3))}% total cloud`,
              ),
              el(
                "p",
                cell
                  ? `Native cell ${cell.index} · ${cell.lat.toFixed(3)}, ${cell.lon.toFixed(3)}`
                  : "No matching native cell. Return to Forecast to select another package.",
              ),
            );
            cards.append(card);
          }
        });
        const request: CompareMount = { host: slot };
        const connect = () => {
          if (!request.dispose)
            window.dispatchEvent(
              new CustomEvent("m3:mount-trip-controls", { detail: request }),
            );
        };
        window.addEventListener("m3:trip-controls-ready", connect);
        connect();
        close = () => {
          window.removeEventListener("m3:trip-controls-ready", connect);
          request.dispose?.();
          off();
          view.remove();
          hidden.forEach((value, node) => (node.hidden = value));
          close = undefined;
        };
        back.onclick = () => {
          close?.();
          button.focus();
        };
        back.focus();
      };
      return () => {
        close?.();
        button.remove();
        notice.remove();
      };
    }
    function scan() {
      const root = context.app.querySelector<HTMLElement>(".m3-cloud");
      if (root !== current) {
        cleanup?.();
        current = root;
        cleanup = root ? attach(root) : undefined;
      }
      if (deepLink && context.app.querySelector('option[value="m3-cloud"]')) {
        deepLink = false;
        context.openPanel("m3-cloud");
      }
    }
    const observer = new MutationObserver(scan);
    observer.observe(context.app, { childList: true, subtree: true });
    scan();
    return () => {
      observer.disconnect();
      cleanup?.();
    };
  },
} satisfies Extension;
