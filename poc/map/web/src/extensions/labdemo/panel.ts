import type { ExtensionContext } from "../api";
import { Replay, FIELDS, CUTOFF, type Field } from "../presets/replay";
import { preset } from "../presets/fixtures";
import { replayMode } from "../replay/mode";
import { loadReplay } from "../replay/trace";
import { compare } from "../disrupt/model";
import { decision, FaultSession } from "../faults/transport";
import { FieldsClient, frameForUTC, sampleRaster } from "../fields/client";
import { mountRaster, type Raster } from "../cloud/raster";
import { fieldStyle } from "../cloud/model";
import { overlay, leadingColumn } from "../front/model";

export function register(context: ExtensionContext) {
  return context.panel({
    id: "labdemo",
    title: "Combined simulation walkthrough",
    group: "Lab",
    mount(host) {
      const saved = { ...context.getSelection() };
      const frame = context.controls.clock.state.requestedIndex;
      const playing = context.controls.clock.state.playing;
      context.controls.clock.pause();
      host.innerHTML = `<div data-labdemo><p>Simulated local inputs. Computed evidence only; no field observations or forecast accuracy claims.</p><label>Mode <select data-lab-mode><option value="weather">Exploratory grid</option><option value="trip">M1 trip</option></select></label><label>Preset <select data-lab-preset></select></label><button data-lab-step>Step</button><button data-lab-pause>Pause</button><button data-lab-reset>Reset</button><p role="status" data-lab-status>Ready</p><pre data-lab-trace></pre><style>[data-labdemo]{overflow-wrap:anywhere}[data-labdemo] label{display:block;margin:12px 0}[data-labdemo] button,[data-labdemo] select{min-height:44px;max-width:100%}[data-labdemo] pre{white-space:pre-wrap;overflow-wrap:anywhere}</style></div>`;
      const get = <T extends HTMLElement>(s: string) =>
        host.querySelector<T>(s)!;
      const mode = get<HTMLSelectElement>("[data-lab-mode]");
      const chooser = get<HTMLSelectElement>("[data-lab-preset]");
      FIELDS.forEach((value) => chooser.add(new Option(value, value)));
      const trace = get<HTMLElement>("[data-lab-trace]");
      const status = get<HTMLElement>("[data-lab-status]");
      const stepButton = get<HTMLButtonElement>("[data-lab-step]");
      const raster = mountRaster(context, "labdemo-overlay");
      const hidden = new Map<
        string,
        import("maplibre-gl").VisibilitySpecification | undefined
      >();
      const map = context.basemap.getMap();
      function suppress() {
        for (const id of ["weather-cloud", "weather-fog"]) {
          if (!map?.getLayer(id)) continue;
          if (!hidden.has(id))
            hidden.set(id, map.getLayoutProperty(id, "visibility"));
          if (map.getLayoutProperty(id, "visibility") !== "none")
            map.setLayoutProperty(id, "visibility", "none");
        }
      }
      map?.on("styledata", suppress);
      suppress();
      const client = new FieldsClient();
      let epoch = 0,
        closed = false,
        index = 0;
      let abort = new AbortController();
      let rows: unknown[] = [];
      const makeReplay = () => {
        const p = preset(chooser.value as Field);
        if (p.name === "blocked")
          p.events.forEach((e) => (e.site = "whitbourne"));
        return new Replay(p, { mode: "development", enabled: true });
      };
      let replay = makeReplay();
      const session = new FaultSession<Raster>(
        {
          id: "labdemo-local",
          async load(s, signal) {
            if (
              !s.validUTC ||
              ![
                "A",
                "B",
                "coastal",
                "inland",
                "coastal-fog",
                "coastal-band-01",
              ].includes(s.scenario)
            )
              throw Error("Unsupported selection");
            const data = await client.raster(
              ["B", "inland"].includes(s.scenario) ? "B" : "A",
              frameForUTC(s.validUTC),
              "cloud_total",
              0,
              signal,
            );
            return { version: 1, selection: { ...s }, data };
          },
        },
        () => raster.clear(),
        (data) => raster.show(data, fieldStyle("cloud_total")),
      );
      async function ready() {
        if (context.getSelection().frameStatus === "ready") return;
        if (
          !["loading", "rendering"].includes(context.getSelection().frameStatus)
        )
          throw Error("Frame unavailable");
        const signal = abort.signal;
        await new Promise<void>((resolve, reject) => {
          const stop = context.subscribe((s) => {
            if (!["loading", "rendering", "ready"].includes(s.frameStatus)) {
              stop();
              signal.removeEventListener("abort", cancel);
              reject(Error("Frame unavailable"));
            }
            if (s.frameStatus === "ready") {
              stop();
              signal.removeEventListener("abort", cancel);
              resolve();
            }
          });
          function cancel() {
            stop();
            reject(Error("Cancelled"));
          }
          signal.addEventListener("abort", cancel, { once: true });
        });
      }
      function reset() {
        epoch++;
        abort.abort();
        abort = new AbortController();
        session.reset();
        raster.clear();
        index = 0;
        rows = [];
        replay = makeReplay();
        trace.textContent = "";
        status.textContent = "Reset: no pending simulation";
        stepButton.disabled = false;
        context.controls.clock.pause();
        if (mode.value === "weather") context.controls.clock.seek(frame);
      }
      function switchMode() {
        reset();
        if (mode.value === "trip") replayMode(context).enter();
        else {
          replayMode(context).exit();
          context.controls.clock.seek(frame);
        }
      }
      chooser.onchange = () => {
        mode.value = ["delay", "blocked"].includes(chooser.value)
          ? "trip"
          : "weather";
        switchMode();
      };
      mode.onchange = () => {
        chooser.value = mode.value === "trip" ? "delay" : "fog";
        switchMode();
      };
      get<HTMLButtonElement>("[data-lab-reset]").onclick = reset;
      get<HTMLButtonElement>("[data-lab-pause]").onclick = () => {
        context.controls.clock.pause();
        status.textContent = "Paused: manual stepping only";
      };
      stepButton.onclick = async () => {
        const token = epoch;
        stepButton.disabled = true;
        const before = replay.snapshot();
        const after = replay.step();
        const name = chooser.value as Field;
        let result: unknown = null;
        let failed = false;
        try {
          if (mode.value === "trip") {
            const retained = await loadReplay(abort.signal);
            const trip = compare(retained, {
              delay: name === "delay" && index > 0,
              obstacle: name === "blocked" && index === 0 ? "blocked" : "clear",
            });
            result = trip.after.map((row) => ({
              option: row.id,
              minutes: row.usableMinutes,
              success: row.success,
            }));
          } else if (name === "receipt") {
            result = {
              original: decision(CUTOFF),
              later: decision("2027-01-10T00:15:00Z"),
            };
          } else if (name === "outage") {
            if (index > 0)
              context.controls.clock.seek(
                Math.min(18, context.controls.clock.state.requestedIndex + 1),
              );
            await ready();
            session.transport.preset = index === 0 ? "timeout" : "recovery";
            await session.request({ ...context.getSelection() });
            result = {
              requestedFrame: context.controls.clock.state.requestedIndex,
              displayed: session.displayed !== null,
              unavailable: session.displayed === null,
            };
          } else {
            context.controls.clock.seek(Math.min(18, frame + index));
            await ready();
            const s = context.getSelection();
            const f = frameForUTC(s.validUTC ?? "");
            const base = await client.raster(
              "A",
              f,
              "cloud_total",
              0,
              abort.signal,
            );
            if (token !== epoch || closed) return;
            const b =
              name === "conflict"
                ? await client.raster("B", f, "cloud_total", 0, abort.signal)
                : undefined;
            if (
              token !== epoch ||
              closed ||
              context.getSelection().generation !== s.generation
            )
              return;
            const next = overlay(base, f);
            raster.show(next, {
              ...fieldStyle("cloud_total"),
              color(v, c, r) {
                return name === "fog" && index === 0 && c === 234 && r === 198
                  ? [255, 100, 180, 255]
                  : fieldStyle("cloud_total").color(v, c, r);
              },
            });
            result = {
              frame: f,
              leading: leadingColumn(f),
              fog: name === "fog" && index === 0,
              conflict: name === "conflict",
              a: sampleRaster(base, 234, 198),
              b: b ? sampleRaster(b, 234, 198) : null,
            };
          }
          if (token !== epoch || closed) return;
          rows.push({
            simulated: true,
            mode: mode.value === "trip" ? "trip" : "weather",
            preset: name,
            seed: after.seed,
            now: after.now,
            cutoff: CUTOFF,
            before: before.state,
            after: after.state,
            rejected: name === "receipt" && index > 0 ? ["replacement"] : [],
            result,
          });
          trace.textContent = JSON.stringify(rows, null, 2);
          index++;
          status.textContent = "Step complete";
        } catch {
          if (token === epoch && !closed) {
            failed = true;
            status.textContent =
              "Local input unavailable; Reset required before retry";
          }
        } finally {
          if (token === epoch && !closed) {
            stepButton.disabled = failed || index >= 2;
            if (failed || index >= 2)
              get<HTMLButtonElement>("[data-lab-reset]").focus();
          }
        }
      };
      const unsubscribe = context.subscribe(() => {
        raster.clear();
        session.reset();
      });
      const modeUnsubscribe = replayMode(context).subscribe(() => {
        if (mode.value === "trip" && !replayMode(context).active) {
          mode.value = "weather";
          chooser.value = "fog";
          reset();
        }
      });
      return () => {
        unsubscribe();
        modeUnsubscribe();
        closed = true;
        reset();
        replayMode(context).exit();
        raster.dispose();
        map?.off("styledata", suppress);
        hidden.forEach((value, id) => {
          if (map?.getLayer(id))
            map.setLayoutProperty(id, "visibility", value ?? "visible");
        });
        context.select(saved);
        context.controls.clock.seek(frame);
        if (playing) context.controls.clock.play();
        host.replaceChildren();
      };
    },
  });
}
