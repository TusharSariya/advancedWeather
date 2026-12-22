import type { Extension } from "../api";
import {
  providerClock,
  subscribeProvider,
  local,
  type ProviderState,
} from "../m3-clock/model";
import { textElement as el } from "../kit/primitives";
import evidence from "./evidence.json";
import "./style.css";
const messages: Record<string, string> = {
  STALE: "Stale evidence. Check the retained package date.",
  DIGEST_MISMATCH: "Checksum changed. Restore the verified local package.",
  REVISION_CONFLICT:
    "Competing revisions. Resolve the local revision selection.",
  DUPLICATE_MEMBER: "Duplicate member. Repair the local member records.",
  RIGHTS_DENIED: "Rights denied. Review permission before reuse.",
  TRANSFER_DENIED:
    "Transfer budget exhausted. Review the local transfer allowance.",
  PENDING: "Read pending. Re-read local evidence when ready.",
  UNAVAILABLE: "Frame unavailable. Restore the retained package.",
};
export default {
  id: "m3-options",
  version: 1,
  activate() {
    const mount = (event: Event) => {
      const request = (event as CustomEvent).detail as {
        host: HTMLElement;
        dispose?: () => void;
      };
      if (request.dispose) return;
      const root = el("details", "");
      root.className = "m3-options";
      root.append(el("summary", "Compare trip options"));
      const intro = el(
        "p",
        "Illustrative travel plan · Dec 22, 2026. Common window 19:00–01:00 NST (22:30Z–04:30Z). Forecast evidence remains frozen at its original receipt.",
      );
      const label = el("label", "Additional wait beyond the base 15 minutes "),
        delay = document.createElement("select");
      delay.setAttribute("aria-label", "Additional wait");
      [0, 60].forEach((n) => delay.add(new Option(`${n} minutes`, String(n))));
      label.append(delay);
      const retry = el("button", "Re-read local trip evidence"),
        status = el("p", ""),
        cards = el("div", "");
      status.setAttribute("aria-live", "polite");
      root.append(intro, label, retry, status, cards);
      request.host.append(root);
      let serial = 0,
        disposed = false,
        state: ProviderState | null = null;
      async function read() {
        const s = state,
          token = ++serial;
        cards.replaceChildren();
        if (!root.open) return;
        if (!s || s.loading || s.error) {
          status.textContent =
            "Trip evidence unavailable or pending. Return to Forecast and retry the selected frame.";
          return;
        }
        status.textContent = "Reading local trip evidence…";
        try {
          if (s.packageId !== evidence.packageId) throw Error("UNAVAILABLE");
          const frames = await Promise.all(
            Object.keys(evidence.frames).map(async (validUtc) => {
              const q = new URLSearchParams({
                run: s.run,
                validUtc,
                cutoffUtc: s.cutoffUtc,
                generation: String(s.generation),
                west: "-54.5",
                east: "-52",
                south: "46.5",
                north: "48.5",
              });
              const r = await fetch(
                `/api/extensions/v1/m3_packages/${s.packageId}/area?${q}`,
              );
              const a = await r.json();
              if (a.error)
                throw Error(
                  Object.hasOwn(messages, a.error.code)
                    ? a.error.code
                    : "UNAVAILABLE",
                );
              if (!r.ok) throw Error("UNAVAILABLE");
              const p = a.provenance,
                m = providerClock.packages.find(
                  (p) => p.provenance.packageId === s.packageId,
                )?.provenance;
              if (
                !p ||
                !m ||
                a.generation !== s.generation ||
                p.validUtc !== validUtc ||
                p.cutoffUtc !== s.cutoffUtc
              )
                throw Error("STALE");
              if (p.revision !== m.revision) throw Error("REVISION_CONFLICT");
              if (
                p.originalSha256 !==
                evidence.frames[validUtc as keyof typeof evidence.frames]
              )
                throw Error("DIGEST_MISMATCH");
              for (const k of ["member", "grid", "field", "level"])
                if (p[k] !== (m as any)[k]) throw Error("STALE");
              for (const k of [
                "packageId",
                "source",
                "run",
                "fullReceiptUtc",
                "synthetic",
                "units",
              ] as const)
                if (p[k] !== m[k]) throw Error("STALE");
              if (
                !Array.isArray(a.cells) ||
                new Set(a.cells.map((c: any) => c.index)).size !==
                  a.cells.length
              )
                throw Error("UNAVAILABLE");
              for (const [site, index] of [
                ["stjohns", 2552475],
                ["whitbourne", 2494042],
              ] as const) {
                if (a.sites?.[site] !== index) throw Error("UNAVAILABLE");
                const c = a.cells.find((c: any) => c.index === index);
                if (
                  !c ||
                  !(
                    c.value === null ||
                    (Number.isFinite(c.value) && c.value >= 0 && c.value <= 100)
                  )
                )
                  throw Error("UNAVAILABLE");
              }
              return { validUtc, a };
            }),
          );
          if (disposed || token !== serial) return;
          status.textContent =
            "No supported recommendation: access, local obstructions and return forecast support are unknown. Hourly points cannot prove continuous clear minutes.";
          const setup = 15,
            drive = 75,
            packing = 10,
            windowMinutes = 360,
            baseWait = 15;
          for (const [name, site, departure, start, end] of [
            ["Stay home", "stjohns", 0, setup, windowMinutes - packing],
            [
              "Leave now",
              "whitbourne",
              0,
              drive + setup,
              windowMinutes - packing - drive,
            ],
            [
              "Wait then leave",
              "whitbourne",
              baseWait + Number(delay.value),
              baseWait + Number(delay.value) + drive + setup,
              windowMinutes - packing - drive,
            ],
          ] as const) {
            const card = el("section", "");
            card.dataset.tripOption = name;
            card.append(el("h3", name));
            const at = (n: number) =>
              new Date(
                Date.parse("2026-12-22T22:30:00Z") + n * 60000,
              ).toISOString();
            card.append(
              el(
                "p",
                `${site === "stjohns" ? "St. John’s" : "Whitbourne"} · Depart ${local(at(departure))}; ready ${local(at(start))}; stop observing ${local(at(end))}. ${site === "stjohns" ? "15 min setup; 10 min packing." : "75 min outbound + 15 min setup; 10 min packing + 75 min return."} Return deadline ${local("2026-12-23T04:30:00Z")}.`,
              ),
            );
            card.append(
              el(
                "p",
                "Dec 22 · eligible (NST): " +
                  frames
                    .filter((f) => {
                      const n =
                        (Date.parse(f.validUtc) - Date.parse(at(0))) / 60000;
                      return n >= start && n <= end;
                    })
                    .map((f) =>
                      new Intl.DateTimeFormat("en-CA", {
                        timeZone: "America/St_Johns",
                        hour: "2-digit",
                        minute: "2-digit",
                        hourCycle: "h23",
                      }).format(new Date(f.validUtc)),
                    )
                    .join("; "),
              ),
            );
            const details = el("details", "");
            details.append(el("summary", "Native instants & evidence trace"));
            for (const { validUtc, a } of frames) {
              const offset =
                (Date.parse(validUtc) - Date.parse("2026-12-22T22:30:00Z")) /
                60000;
              const cell = a.cells.find((c: any) => c.index === a.sites[site]);
              const eligible = offset >= start && offset <= end;
              details.append(
                el(
                  "p",
                  `${local(validUtc)} · ${eligible ? "Schedule eligible" : "Excluded: " + (offset < start ? "before setup" : "packing / return")} · cell ${a.sites[site] ?? "unknown"} · ${cell?.value == null ? "cloud unknown" : Number(cell.value.toFixed(3)) + "% total cloud"} · Jupiter altitude ${evidence.geometry[site][validUtc as keyof typeof evidence.geometry.stjohns]?.altitude_deg.toFixed(1) ?? "unknown"}°, azimuth ${evidence.geometry[site][validUtc as keyof typeof evidence.geometry.stjohns]?.azimuth_deg.toFixed(1) ?? "unknown"}° (approximate, unverified precision); access unverified (#382); local clearance unknown (#381).`,
                ),
              );
            }
            details.append(
              el(
                "p",
                "Dated evidence: #381 horizon/result.json, #382 permission/synthetic.json (synthetic permission cannot authorize these anchors). Exact December geometry derived with #387. Return deadline lies beyond the last retained forecast; trajectory precision, access and clearance remain unverified.",
              ),
            );
            card.append(details);
            cards.append(card);
          }
          cards.append(
            el(
              "p",
              `Evidence cutoff ${s.cutoffUtc}; complete receipt ${s.receipt}; run ${s.run}. No success odds. Camera, visual and telescope outcomes unverified.`,
            ),
          );
        } catch (e) {
          if (!disposed && token === serial) {
            cards.replaceChildren();
            status.textContent =
              (messages[(e as Error).message] ?? messages.UNAVAILABLE) +
              " Re-read local trip evidence after repair, or return to Forecast.";
          }
        }
      }
      root.ontoggle = () => {
        if (root.open) {
          root
            .querySelector("summary")
            ?.scrollIntoView({ block: "start", behavior: "instant" });
          void read();
        } else {
          serial++;
          cards.replaceChildren();
        }
      };
      const off = subscribeProvider((s) => {
        state = s;
        void read();
      });
      retry.onclick = () => void read();
      delay.onchange = () => void read();
      request.dispose = () => {
        disposed = true;
        serial++;
        off();
        root.remove();
      };
    };
    window.addEventListener("m3:mount-trip-controls", mount);
    window.dispatchEvent(new Event("m3:trip-controls-ready"));
    return () => window.removeEventListener("m3:mount-trip-controls", mount);
  },
} satisfies Extension;
