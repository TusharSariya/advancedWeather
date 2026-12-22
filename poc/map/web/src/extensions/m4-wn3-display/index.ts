import { Marker } from "maplibre-gl";
import type { Extension } from "../api";
import { providerClock, local } from "../m3-clock/model";
const labels = [
  "Total cloud",
  "Low cloud",
  "Middle cloud",
  "High cloud",
  "Air temperature at 2 m",
  "Dew point at 2 m",
  "Eastward wind at 10 m",
  "Northward wind at 10 m",
];
const fields = [
  "total_cloud_cover",
  "low_cloud_cover",
  "medium_cloud_cover",
  "high_cloud_cover",
  "temperature_2m",
  "dewpoint_temperature_2m",
  "u_component_of_wind_10m",
  "v_component_of_wind_10m",
];
type Data = {
  status: string;
  source: string;
  field: string;
  statistic: string;
  units: string;
  valid: string;
  receipt: string;
  initialization: string;
  digest: string;
  expires: number;
  cells: { index: number; lat: number; lon: number; value: number | null; u?: number | null; v?: number | null }[];
  sites: Record<string, number>;
};
let selectedField=fields[0], selectedStatistic="member-0";
export default {
  id: "m4-wn3-display",
  version: 1,
  activate(context) {
    const panel: Parameters<typeof context.panel>[0] = {
      id: "m4-wn3-display",
      title: "WeatherNext 3 · members",
      group: "Weather",
      mount(host) {
        host.classList.add("m4-wn3-display");
        host.innerHTML =
          '<h2>WeatherNext 3 · members</h2><p>Google experimental native ensemble. The selected member retains its identity across sites and hours. Mean, percentiles and p90–p10 spread are calculated locally from all 64 members. Cloud percentages describe cloud cover.</p><label>WeatherNext field<select data-field></select></label><label>WeatherNext member or statistic<select data-stat></select></label><p><strong>Active map layer · WeatherNext 3</strong>. The shared clock selects the hour. Its HRDPS package label identifies the clock reference only.</p><button data-fit>Fit WeatherNext region</button><label>Layer opacity<input data-opacity type="range" min="0.15" max="1" step="0.05" value="0.8"></label><p data-status role="status"></p><p data-legend></p><div data-ramp aria-hidden="true" style="height:14px;border-radius:4px;background:linear-gradient(to right,#163963,#f5d77b);display:none"></div><label>Inspect WeatherNext native cell<select data-cell></select></label><p data-point></p><div data-sites></div><details><summary>WeatherNext source details</summary><p data-source></p></details>';
        const node = (s: string) => host.querySelector<HTMLElement>(s)!;
        const field = host.querySelector<HTMLSelectElement>("[data-field]")!,
          stat = host.querySelector<HTMLSelectElement>("[data-stat]")!,
          cell = host.querySelector<HTMLSelectElement>("[data-cell]")!;
        fields.forEach((f, i) => field.add(new Option(labels[i], f)));
        [...Array.from({length:64},(_,i)=>"member-"+i),"mean", "p10", "p50", "p90", "spread"].forEach((s) =>
          stat.add(new Option(s, s)),
        );
        field.value=selectedField;stat.value=selectedStatistic;
        for (const e of [field, stat, cell])
          e.style.cssText =
            "display:block;width:100%;min-height:44px;margin:8px 0";
        host.style.overflowWrap = "anywhere";
        const cover = document.createElement("style");
        cover.textContent =
          `canvas[data-provider-cloud]{visibility:hidden!important}[data-persistent-clock]::before{content:"Shared forecast time · active layer WeatherNext 3";display:block;font-weight:bold;color:#edcf83;padding:8px 0}`;
        document.head.append(cover);
        let disposed=false, awaitingIdle=false;
        let data: Data | null = null,
          gen = 0,
          abort: AbortController | undefined;
        const id = "m4-wn3-display-summary";
        let markers: Marker[] = [];
        const opacity=host.querySelector<HTMLInputElement>("[data-opacity]")!;
        const hidden = new Map<string, string>();
        let map = context.basemap.getMap();
        const clear = () => {
          markers.forEach(marker=>marker.remove());markers=[];
          if (map?.getLayer(id+"-wind")) map.removeLayer(id+"-wind");
          if (map?.getSource(id+"-wind")) map.removeSource(id+"-wind");
          if (map?.getLayer(id)) map.removeLayer(id);
          if (map?.getSource(id)) map.removeSource(id);
          for (const [key, value] of hidden) {
            if (map?.getLayer(key))
              map.setLayoutProperty(
                key,
                "visibility",
                value === "none" ? "none" : "visible",
              );
          }
          hidden.clear();
        };
        const point = () => {
          const c = data?.cells.find((c) => String(c.index) === cell.value);
          node("[data-point]").textContent = c
            ? "Native " +
              c.lat.toFixed(2) +
              ", " +
              c.lon.toFixed(2) +
              " · " +
              (c.value === null
                ? "masked"
                : c.value.toFixed(3) + " " + data!.units)
            : "";
        };
        const retryDraw=()=>{if(awaitingIdle&&!disposed){awaitingIdle=false;draw();}};
        function draw() {
          if(disposed)return;
          clear();
          node("[data-ramp]").style.display = "none";
          if (!data || data.status !== "available") return;
          if (!map?.isStyleLoaded()){awaitingIdle=true;return;}
          awaitingIdle=false;
          for (const l of map.getStyle().layers ?? []) {
            if (/m3.*cloud|provider.*cloud/i.test(l.id)) {
              hidden.set(
                l.id,
                String(map.getLayoutProperty(l.id, "visibility") ?? "visible"),
              );
              map.setLayoutProperty(l.id, "visibility", "none");
            }
          }
          const values = data.cells.flatMap((c) =>
            c.value === null ? [] : [c.value],
          );
          if (!values.length) return;
          const lo = Math.min(...values),
            hi = Math.max(...values),
            span = Math.max(hi - lo, 0.001);
          map.addSource(id, {
            type: "geojson",
            data: {
              type: "FeatureCollection",
              features: data.cells
                .filter((c) => c.value !== null)
                .map((c) => ({
                  type: "Feature",
                  properties: { value: c.value, index: c.index },
                  geometry: {
                    type: "Polygon",
                    coordinates: [
                      [
                        [c.lon - 0.05, c.lat - 0.05],
                        [c.lon + 0.05, c.lat - 0.05],
                        [c.lon + 0.05, c.lat + 0.05],
                        [c.lon - 0.05, c.lat + 0.05],
                        [c.lon - 0.05, c.lat - 0.05],
                      ],
                    ],
                  },
                })),
            },
          });
          map.addLayer({
            id,
            type: "fill",
            source: id,
            paint: {
              "fill-color": [
                "interpolate",
                ["linear"],
                ["get", "value"],
                lo,
                "#163963",
                lo + span,
                "#f5d77b",
              ],
              "fill-opacity": Number(opacity.value),
            },
          });
          const vectors=data.cells.filter(c=>c.index%4===0&&c.u!=null&&c.v!=null).map(c=>{
            const u=c.u!,v=c.v!,speed=Math.hypot(u,v),scale=.035/Math.max(speed,1);
            const dx=u*scale/Math.cos(c.lat*Math.PI/180),dy=v*scale;
            const x=c.lon+dx,y=c.lat+dy;
            return {type:'Feature' as const,properties:{},geometry:{type:'MultiLineString' as const,coordinates:[[[c.lon,c.lat],[x,y]],[[x-dx*.3-dy*.2,y-dy*.3+dx*.2],[x,y],[x-dx*.3+dy*.2,y-dy*.3-dx*.2]]]}};
          });
          if(vectors.length){map.addSource(id+'-wind',{type:'geojson',data:{type:'FeatureCollection',features:vectors}});map.addLayer({id:id+'-wind',type:'line',source:id+'-wind',paint:{'line-color':'#fff','line-width':2}});}
          for(const [site,index] of Object.entries(data.sites)){
            const c=data.cells[index],button=document.createElement('button');
            const name=site==='st-johns'?'St. John’s':'Whitbourne';
            button.textContent=name+' · '+(c.value===null?'masked':c.value.toFixed(2)+' '+data.units);
            button.setAttribute('aria-label',name+' WeatherNext native cell');
            button.style.cssText='max-width:150px;white-space:normal;min-height:44px;border:2px solid #f5d77b;border-radius:8px;background:#10252b;color:white;padding:6px;font-size:12px';
            button.onclick=e=>{e.stopPropagation();cell.value=String(index);point();cell.focus();};
            markers.push(new Marker({element:button,anchor:site==='st-johns'?'left':'right'}).setLngLat([c.lon,c.lat]).addTo(map));
          }
          node("[data-ramp]").style.display = "block";
          node("[data-legend]").textContent =
            "WeatherNext " +
            labels[fields.indexOf(field.value)] +
            " · " +
            stat.value +
            " · blue " +
            lo.toFixed(2) +
            " to yellow " +
            hi.toFixed(2) +
            " " +
            data.units +
            ". Masked cells transparent. Shared forecast time applies to this WeatherNext layer.";
        }
        async function read() {
          const n = ++gen;
          abort?.abort();
          abort = new AbortController();
          data = null;
          clear();
          cell.replaceChildren();
          node("[data-sites]").replaceChildren();
          node("[data-point]").textContent = "";
          node("[data-legend]").textContent = "";
          node("[data-ramp]").style.display = "none";
          node("[data-source]").textContent = "";
          const s = providerClock.state;
          if (!s || s.loading || s.error) {
            node("[data-status]").textContent =
              "Select a retained forecast hour. WeatherNext unavailable.";
            return;
          }
          node("[data-status]").textContent = "Loading WeatherNext members…";
          try {
            const r = await fetch(
              "/api/extensions/v1/m4_wn3-display/members?" +
                new URLSearchParams({
                  valid: s.validUtc,
                  field: field.value,
                  statistic: stat.value,
                }),
              { signal: abort.signal },
            );
            const d: Data = await r.json();
            if (n !== gen) return;
            if (
              !r.ok ||
              d.status !== "available" ||
              Date.parse(d.valid) !== Date.parse(s.validUtc) ||
              d.field !== field.value ||
              d.statistic !== stat.value ||
              d.cells.length !== 546 ||
              d.cells.some(
                (c) =>
                  !Number.isFinite(c.lat) ||
                  !Number.isFinite(c.lon) ||
                  (c.value !== null && !Number.isFinite(c.value)),
              )
            )
              throw Error();
            data = d;
            node("[data-status]").textContent =
              d.source + " · " + local(d.valid);
            for (const c of d.cells)
              cell.add(
                new Option(
                  c.lat.toFixed(2) + ", " + c.lon.toFixed(2),
                  String(c.index),
                ),
              );
            cell.value = String(
              d.sites[context.getSelection().site ?? "st-johns"] ??
                d.sites["st-johns"],
            );
            for (const [site, index] of Object.entries(d.sites)) {
              const c = d.cells[index],
                p = document.createElement("p");
              p.textContent =
                (site === "st-johns" ? "St. John’s" : "Whitbourne") +
                " · " +
                (c.value === null
                  ? "masked"
                  : c.value.toFixed(3) + " " + d.units);
              node("[data-sites]").append(p);
            }
            node("[data-source]").textContent =
              "Google WeatherNext 3 native retained ensemble · initialization " +
              d.initialization +
              " · valid " +
              d.valid +
              " · receipt " +
              d.receipt +
              " · release unknown · digest " +
              d.digest +
              " · local valid " +
              local(d.valid) +
              " · receipt age " +
              Math.max(
                0,
                (Date.now() - Date.parse(d.receipt)) / 3600000,
              ).toFixed(1) +
              " hours · expires " +
              local(new Date(d.expires * 1000).toISOString()) +
              " · local noncommercial study.";
            draw();
            point();
          } catch {
            if (n === gen) {
              node("[data-status]").textContent =
                "WeatherNext unavailable. Required member data missing.";
              data = null;
              clear();
            }
          }
        }
        const clicked = (e: any) => {
          if (!map?.getLayer(id)) return;
          const f = map.queryRenderedFeatures(e.point, { layers: [id] })[0];
          if (f) {
            cell.value = String(f.properties?.index);
            point();
            cell.focus();
          }
        };
        map?.on("click", clicked);
        map?.on("style.load", draw);
        map?.on("idle",retryDraw);
        node('[data-fit]').onclick=()=>map?.fitBounds([[-54.55,46.45],[-51.95,48.55]],{padding:35,duration:0});
        opacity.oninput=()=>{if(map?.getLayer(id))map.setPaintProperty(id,'fill-opacity',Number(opacity.value));};
        field.onchange = ()=>{selectedField=field.value;void read();};
        stat.onchange = ()=>{selectedStatistic=stat.value;void read();};
        cell.onchange = point;
        const off = providerClock.subscribe(() => void read());
        void read();
        return () => {
          disposed=true;awaitingIdle=false;
          map?.off("idle",retryDraw);
          cover.remove();
          gen++;
          abort?.abort();
          off();
          clear();
          map?.off("click", clicked);
          map?.off("style.load", draw);
          host.classList.remove("m4-wn3-display");
        };
      },
    };
    const main=context.panel(panel);
    const catalogue=context.panel({...panel,id:'m4-source-01',title:'WeatherNext 3 · native source'});
    return ()=>{main();catalogue();};
  },
} satisfies Extension;
