import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {mkdtempSync, rmSync} from "node:fs";
import {createServer} from "node:net";
import {tmpdir} from "node:os";
import {join, resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";
import {setTimeout as delay} from "node:timers/promises";

import {formatStJohnsDate} from "./nl_sync_island.mjs";

const PLAYWRIGHT_MODULE = process.env.PLAYWRIGHT_MODULE ??
    "/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/web/node_modules/playwright/index.mjs";
const UNCAL_PROB_RE = /\b\d{1,3}(?:\.\d+)?%\s*(?:chance|probability|likelihood|odds|success)\b/i;
const VIEWPORTS = [
    {width: 320, height: 680, name: "phone-320"},
    {width: 1366, height: 826, name: "desktop-1366"},
];

async function freePort() {
    const listener = createServer().listen(0, "127.0.0.1");
    await once(listener, "listening");
    const {port} = listener.address();
    await new Promise((accept, reject) => listener.close(err => err ? reject(err) : accept()));
    return port;
}

async function startConfiguredServer({archiveDir, mode}) {
    const port = await freePort();
    const origin = `http://127.0.0.1:${port}`;
    const pyScript = `
import os, sys, json, socket
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import uvicorn
_connect = socket.socket.connect
def _loopback_only(sock, address):
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError("network blocked in this test")
    return _connect(sock, address)
socket.socket.connect = _loopback_only

from poc.map.server.app import create_app
from poc.map.server.avalon.nl_archive import NLArchive, NL_ISLAND_BBOX
from poc.map.server.avalon.nl_context_ingest import HORIZONS_SOURCE, REQUIRED_VERTICAL_DATUM, ingest_mrdem_tile
from poc.map.server.avalon.nl_gefs_ingest import GEFS_SOURCE_ID
from poc.map.server.avalon.nl_hrdps_ingest import HRDPS_SOURCE_ID
from poc.map.server.avalon.nl_truth_ingest import ECCC_SOURCE_ID, GOES19_SOURCE_ID, STATION_RECORD_TYPE
from poc.map.server.avalon.nl_wn3_ingest import SOURCE_ID as WN3_SOURCE_ID
from poc.map.server.avalon.source_registry import DEFAULT_REGISTRY, SourceRegistry, ensemble_source
from poc.map.server.avalon.sync_manager import SyncManager

archive_dir = Path(os.environ["NL_TEST_ARCHIVE_DIR"])
mode = os.environ["NL_TEST_MODE"]
now_dt = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
now_s = now_dt.isoformat().replace("+00:00", "Z")

from datetime import timedelta
hist_dt = (now_dt - timedelta(days=2)).replace(hour=0)
hist_s = hist_dt.isoformat().replace("+00:00", "Z")
live_dt = (now_dt + timedelta(days=2)).replace(hour=0)
live_s = live_dt.isoformat().replace("+00:00", "Z")

if mode in ("populated", "autosync"):
    lat_axis = np.linspace(47.2, 51.6, 12)
    lon_axis = np.linspace(-58.2, -52.5, 12)
    gmeta = {"crs": "EPSG:4326", "bbox": dict(NL_ISLAND_BBOX), "lat_axis": lat_axis.tolist(), "lon_axis": lon_axis.tolist()}
    with NLArchive(archive_dir, now_fn=lambda: now_s) as arc:
        arc.put_grid_slice(
            source=HRDPS_SOURCE_ID, field="total_cloud_cover",
            array=np.full((12, 12), 0.28, dtype=np.float32),
            run_utc=(now_dt - timedelta(hours=6)).isoformat().replace("+00:00", "Z"),
            release_utc=(now_dt - timedelta(hours=5)).isoformat().replace("+00:00", "Z"),
            received_utc=(now_dt - timedelta(hours=4)).isoformat().replace("+00:00", "Z"),
            valid_utc=live_s, expires_utc=(now_dt + timedelta(days=5)).isoformat().replace("+00:00", "Z"),
            revision="r001", grid_meta=gmeta, tier="live", units="1",
            provider_attribution="ECCC HRDPS", licence="Open Government Licence - Canada",
        )
        arc.put_grid_slice(
            source=HRDPS_SOURCE_ID, field="total_cloud_cover",
            array=np.full((12, 12), 0.65, dtype=np.float32),
            run_utc=(hist_dt - timedelta(hours=6)).isoformat().replace("+00:00", "Z"),
            release_utc=(hist_dt - timedelta(hours=5)).isoformat().replace("+00:00", "Z"),
            received_utc=(hist_dt - timedelta(hours=4)).isoformat().replace("+00:00", "Z"),
            valid_utc=hist_s, expires_utc=None,
            revision="r001", grid_meta=gmeta, tier="historical_archive", units="1",
            provider_attribution="ECCC HRDPS", licence="Open Government Licence - Canada",
        )
        gefs_arr = np.linspace(0.10, 0.55, 31, dtype=np.float32)[:, None, None] * np.ones((1, 12, 12), dtype=np.float32)
        arc.put_grid_slice(
            source=GEFS_SOURCE_ID, field="total_cloud_cover", array=gefs_arr,
            run_utc=(now_dt - timedelta(hours=6)).isoformat().replace("+00:00", "Z"),
            release_utc=(now_dt - timedelta(hours=4)).isoformat().replace("+00:00", "Z"),
            received_utc=(now_dt - timedelta(hours=3)).isoformat().replace("+00:00", "Z"),
            valid_utc=live_s, expires_utc=(now_dt + timedelta(days=5)).isoformat().replace("+00:00", "Z"),
            revision="r001", grid_meta=gmeta, tier="live", units="1",
            provider_attribution="NOAA GEFS v12", licence="U.S. Gov public domain",
        )
        wn3_arr = np.linspace(0.15, 0.72, 64, dtype=np.float32)[:, None, None] * np.ones((1, 12, 12), dtype=np.float32)
        arc.put_grid_slice(
            source=WN3_SOURCE_ID, field="total_cloud_cover", array=wn3_arr,
            run_utc=(now_dt - timedelta(hours=12)).isoformat().replace("+00:00", "Z"),
            release_utc=(now_dt - timedelta(hours=8)).isoformat().replace("+00:00", "Z"),
            received_utc=(now_dt - timedelta(hours=7)).isoformat().replace("+00:00", "Z"),
            valid_utc=live_s, expires_utc=(now_dt + timedelta(days=7)).isoformat().replace("+00:00", "Z"),
            revision="r001", grid_meta=gmeta, tier="live", units="1",
            provider_attribution="Google WeatherNext 3", licence="GDM Experimental Terms",
        )
        arc.put_grid_slice(
            source=GOES19_SOURCE_ID, field="acm",
            array=np.full((12, 12), 1, dtype=np.uint8),
            run_utc=hist_s, release_utc=hist_s, received_utc=hist_s,
            valid_utc=hist_s, expires_utc=None,
            revision="r001", grid_meta=gmeta, tier="historical_archive", units="category_code",
            provider_attribution="NOAA GOES-19 ABI", licence="U.S. Gov public domain",
        )
        arc.put_json_record(
            source=ECCC_SOURCE_ID, record_type=STATION_RECORD_TYPE, entity_id="CYYT",
            payload={
                "station_id": "CYYT", "valid_utc": hist_s, "temperature_c": -2.0, "dew_point_c": -3.5,
                "relative_humidity_pct": 89.0, "wind_speed_kmh": 15.0, "wind_direction_deg": 280.0,
                "visibility_km": 24.0, "ceiling_m": None, "cloud_category": "mainly_clear",
                "cloud_oktas": None, "weather_text": "Mainly Clear",
            },
            run_utc=hist_s, release_utc=hist_s, received_utc=hist_s, valid_utc=hist_s,
            expires_utc=None, revision="r001", tier="historical_archive",
            provider_attribution="ECCC MSC GeoMet", licence="Open Government Licence - Canada",
        )
        arc.put_json_record(
            source=HORIZONS_SOURCE, record_type="ephemeris_hourly", entity_id="st-johns:jupiter",
            payload={
                "anchor_id": "st-johns", "target_id": "jupiter", "model": "DE440", "cadence_seconds": 3600,
                "rows": [{"valid_utc": live_s, "azimuth_deg": 180.2, "altitude_deg": 49.5}],
                "missing_rows": [],
            },
            run_utc=now_s, release_utc=now_s, received_utc=now_s, valid_utc=live_s,
            expires_utc=(now_dt + timedelta(days=30)).isoformat().replace("+00:00", "Z"),
            revision="r001", tier="live", provider_attribution="NASA/JPL Horizons", licence="U.S. Gov public domain",
        )
        dem_lats = np.linspace(47.50, 47.62, 25)
        dem_lons = np.linspace(-52.80, -52.62, 25)
        yy, xx = np.meshgrid(dem_lats, dem_lons, indexing="ij")
        dem_elev = (40.0 + 25.0 * np.exp(-((yy - 47.56) ** 2 + (xx + 52.71) ** 2) / 0.0005)).astype(np.float32)
        ingest_mrdem_tile(
            arc, tile_id="mrdem_stj", dtm_array=dem_elev,
            grid_meta={"crs": "EPSG:4326", "lat_axis": dem_lats.tolist(), "lon_axis": dem_lons.tolist()},
            received_utc=now_s, vertical_datum=REQUIRED_VERTICAL_DATUM, resolution_m=30.0,
            revision="r001", expires_utc=(now_dt + timedelta(days=365)).isoformat().replace("+00:00", "Z"),
        )

# (id suffix, label, members, missing members or None for no archived data)
SYNTHETIC = (
    ("ifs", "Synthetic IFS ensemble", 51, 0),
    ("aifs", "Synthetic AIFS ensemble", 51, 2),
    ("gap", "Synthetic ensemble with no data", 51, None),
    ("html", "<img src=x onerror=alert(1)>", 20, 0),
    ("long", "SyntheticEnsembleWithAVeryLongUnbrokenNameThatMustWrapOnAPhone", 20, 0),
    ("e6", "Synthetic ensemble six", 20, 0),
    ("e7", "Synthetic ensemble seven", 20, 0),
)
registry = DEFAULT_REGISTRY
if mode == "populated":
    registry = SourceRegistry((*DEFAULT_REGISTRY, *(
        ensemble_source(
            id=f"syn-{key}", backfill_id=f"syn{key}", module="not_a_module", source_id=f"synthetic-{key}",
            label=label, description="synthetic", member_count=members,
            attribution=f"Synthetic attribution {key}", licence="Synthetic licence",
            cadence_seconds=21600, cadence_label="6 h",
        ) for key, label, members, _ in SYNTHETIC
    )))
    with NLArchive(archive_dir, now_fn=lambda: now_s) as arc:
        for key, label, members, missing in SYNTHETIC:
            if missing is None:
                continue
            values = np.linspace(0.10, 0.90, members, dtype=np.float32)[:, None, None] * np.ones((1, 12, 12), dtype=np.float32)
            values[:missing] = np.nan
            arc.put_grid_slice(
                source=f"synthetic-{key}", field="total_cloud_cover", array=values,
                run_utc=(now_dt - timedelta(hours=6)).isoformat().replace("+00:00", "Z"),
                release_utc=(now_dt - timedelta(hours=5)).isoformat().replace("+00:00", "Z"),
                received_utc=(now_dt - timedelta(hours=4)).isoformat().replace("+00:00", "Z"),
                valid_utc=live_s, expires_utc=(now_dt + timedelta(days=5)).isoformat().replace("+00:00", "Z"),
                revision="r001", grid_meta=gmeta, tier="live", units="1",
                provider_attribution=f"Synthetic attribution {key}", licence="Synthetic licence",
            )

stub_ok = lambda a, n, b, r: {"status": "ok", "records_added": 1, "bytes_used": 64}
adapters = {d.id: stub_ok for d in registry if not d.billable}
if mode == "empty":
    mgr = SyncManager(archive_dir, auto_sync=False, offline_mode=True)
elif mode == "autosync":
    mgr = SyncManager(archive_dir, auto_sync=True, offline_mode=False, adapters=adapters)
else:
    mgr = SyncManager(archive_dir, auto_sync=False, offline_mode=False, adapters=adapters, registry=registry)

uvicorn.run(create_app(sync_manager=mgr), host="127.0.0.1", port=${port}, log_level="error")
`;

    const child = spawn(
        "uv",
        [
            "run", "--offline",
            "--with", "fastapi", "--with", "httpx", "--with", "numpy", "--with", "uvicorn",
            "--with", "numcodecs", "--with", "blosc2", "--with", "eccodes", "--with", "google-crc32c",
            "python", "-B", "-c", pyScript,
        ],
        {
            env: {
                ...process.env,
                PYTHONPATH: "poc/map/server:.",
                NL_TEST_ARCHIVE_DIR: archiveDir,
                NL_TEST_MODE: mode,
            },
            stdio: "pipe",
        },
    );
    let stderrBuf = "";
    child.stderr.on("data", d => { stderrBuf += d.toString(); });

    for (let i = 0; i < 200 && child.exitCode === null; i++) {
        try {
            const r = await fetch(`${origin}/avalon/sync/status`);
            if (r.ok) return {origin, child, archiveDir};
        } catch {
            // wait
        }
        await delay(100);
    }
    child.kill("SIGTERM");
    throw new Error(`Server (${mode}) failed to start: ${stderrBuf}`);
}

async function stopServer(child) {
    if (!child || child.exitCode !== null || child.signalCode !== null) return;
    child.kill("SIGTERM");
    const exited = await Promise.race([
        once(child, "exit").then(() => true).catch(() => true),
        delay(2000).then(() => false),
    ]);
    if (!exited && child.exitCode === null) {
        child.kill("SIGKILL");
        await Promise.race([once(child, "exit").catch(() => {}), delay(1000)]);
    }
}

async function auditChrome(page, label) {
    return page.evaluate(stateName => {
        const vw = document.documentElement.clientWidth;
        const docSw = document.documentElement.scrollWidth;
        const clipped = [];
        for (const el of document.querySelectorAll("button, a, select, input, summary")) {
            const st = getComputedStyle(el);
            if (st.display === "none" || st.visibility === "hidden" || st.opacity === "0") continue;
            if (el.closest("details:not([open])") && el.tagName !== "SUMMARY") continue;
            if (el.closest("#avalon-layers-panel") && !el.closest(".avalon-layers[data-open='true']")) continue;
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) continue;
            if (r.left < -1 || r.right > vw + 1) {
                clipped.push({id: el.id, tag: el.tagName, left: Math.round(r.left), right: Math.round(r.right), vw});
            }
        }
        const overlaps = [];
        if (document.body.dataset.avalonView === "map") {
            const pill = document.querySelector("#nl-sync-pill");
            if (pill) {
                const pr = pill.getBoundingClientRect();
                for (const sel of ["header", ".avalon-focus-button", ".avalon-layers", ".zoom", ".plan-entry-bar", "#point-tools", ".event-overlay-controls", ".alt-dock", "#legend", ".clock", ".pin:not([hidden])"]) {
                    for (const other of document.querySelectorAll(sel)) {
                        const st = getComputedStyle(other);
                        if (st.display === "none" || st.visibility === "hidden") continue;
                        const or = other.getBoundingClientRect();
                        if (or.width <= 0 || or.height <= 0) continue;
                        const hit = !(pr.right <= or.left + 1 || pr.left >= or.right - 1 || pr.bottom <= or.top + 1 || pr.top >= or.bottom - 1);
                        if (hit) overlaps.push({sel, id: other.id || other.dataset?.town || ""});
                    }
                }
            }
        }
        return {
            stateName,
            overflow: docSw > vw,
            docSw,
            vw,
            clipped,
            overlaps,
            clockCount: document.querySelectorAll(".clock").length,
            clockRanges: document.querySelectorAll(".clock input[type='range']").length,
        };
    }, label);
}

test("M7.5.2 NL archive, sync pill and date scrubber browser suite (320px & 1366px)", async t => {
    const tmpRoot = mkdtempSync(join(tmpdir(), "aw-nl-ui-"));
    const popDir = join(tmpRoot, "pop-archive");
    const emptyDir = join(tmpRoot, "empty-archive");
    const autoDir = join(tmpRoot, "auto-archive");

    let browser;
    try {
        const {chromium} = await import(pathToFileURL(resolve(PLAYWRIGHT_MODULE)));
        browser = await chromium.launch({
            ...(process.env.CHROMIUM_EXECUTABLE
                ? {executablePath: process.env.CHROMIUM_EXECUTABLE}
                : {channel: "chrome"}),
            headless: true,
            args: ["--disable-background-networking"],
        });

        // 1. Populated synthetic archive at both 320x680 & 1366x826
        const popServer = await startConfiguredServer({archiveDir: popDir, mode: "populated"});
        try {
            for (const vp of VIEWPORTS) {
                await t.test(`populated archive @ ${vp.name}`, async () => {
                    const ctx = await browser.newContext({viewport: {width: vp.width, height: vp.height}, serviceWorkers: "block"});
                    const external = [];
                    const pageErrors = [];
                    const consoleErrors = [];
                    const inspectedBodies = [];
                    let refreshCalls = 0;

                    try {
                        await ctx.route("**/*", route => {
                            const req = route.request();
                            const url = new URL(req.url());
                            if (url.origin !== popServer.origin) {
                                external.push(url.href);
                                return route.abort();
                            }
                            if (url.pathname === "/avalon/sync/refresh") refreshCalls += 1;
                            if (url.pathname === "/avalon/nl/inspect") inspectedBodies.push(req.postData() || "");
                            return route.continue();
                        });

                        const page = await ctx.newPage();
                        page.setDefaultTimeout(12_000);
                        page.on("pageerror", err => pageErrors.push(err.message));
                        page.on("console", msg => {
                            if (msg.type() === "error") consoleErrors.push(msg.text());
                        });

                        await page.goto(`${popServer.origin}/avalon`, {waitUntil: "domcontentloaded"});
                        await page.locator("#nl-sync-pill").waitFor({state: "visible"});
                        await page.waitForTimeout(250);

                        // Map chrome audit
                        const mapAudit = await auditChrome(page, "map");
                        assert.equal(mapAudit.overflow, false, `Map overflow at ${vp.name}: ${mapAudit.docSw}>${mapAudit.vw}`);
                        assert.deepEqual(mapAudit.clipped, [], `Clipped controls at ${vp.name}: ${JSON.stringify(mapAudit.clipped)}`);
                        assert.deepEqual(mapAudit.overlaps, [], `Sync pill overlaps at ${vp.name}: ${JSON.stringify(mapAudit.overlaps)}`);
                        assert.equal(mapAudit.clockCount, 1);
                        assert.ok(mapAudit.clockRanges <= 1);

                        // Zero storage writes
                        const storage = await page.evaluate(async () => ({
                            localKeys: Object.keys(localStorage),
                            sessionLen: sessionStorage.length,
                            cookies: document.cookie,
                            dbs: (await indexedDB.databases()).length,
                            caches: (await caches.keys()).length,
                        }));
                        assert.deepEqual(storage.localKeys, []);
                        assert.equal(storage.sessionLen, 0);
                        assert.equal(storage.cookies, "");
                        assert.equal(storage.dbs, 0);
                        assert.equal(storage.caches, 0);

                        // Open Archive & Sync dialog from the keyboard
                        await page.locator("#nl-sync-pill").focus();
                        await page.keyboard.press("Enter");
                        const dlg = page.locator("#nl-archive-dialog");
                        await dlg.waitFor({state: "visible"});
                        await page.waitForFunction(() => document.querySelectorAll("#nl-sync-sources .nl-source-card").length === 15);
                        const status = await (await fetch(`${popServer.origin}/avalon/sync/status`)).json();
                        assert.deepEqual(
                            await page.locator("#nl-sync-sources .nl-source-card strong").allTextContents(),
                            status.sources.map(s => s.label),
                        );
                        // The source list starts closed on phones and opens from the keyboard.
                        const phone = vp.width <= 700;
                        const details = page.locator("#nl-sync-sources-details");
                        assert.equal(await details.evaluate(el => el.open), !phone);
                        await page.locator("#nl-sync-sources-summary").focus();
                        await page.keyboard.press("Enter");
                        assert.equal(await details.evaluate(el => el.open), phone);
                        await page.keyboard.press("Enter");
                        assert.equal(await details.evaluate(el => el.open), !phone);
                        const budgetText = await page.locator("#nl-wn3-budget-note").textContent();
                        assert.match(budgetText, /ADR 0003/);
                        assert.match(budgetText, /\$10\.00/);

                        // Manual Refresh Free triggers POST /avalon/sync/refresh
                        await page.locator("#nl-sync-refresh-free").click();
                        await page.waitForFunction(() =>
                            document.querySelector("#nl-sync-pill")?.getAttribute("data-state") === "up_to_date",
                        );
                        assert.ok(refreshCalls >= 1);

                        // Scrub to past date (-2d @ 20:00 NST = approx 00:00Z) -> Historical Archive Replay badge
                        await page.locator('#nl-archive-dialog button[data-offset="-7"]').click();
                        await page.waitForFunction(() =>
                            document.querySelector("#nl-tier-badge")?.textContent === "Historical Archive Replay",
                        );
                        assert.equal(await page.locator("#nl-tier-badge").getAttribute("data-tier"), "historical_archive");
                        assert.match(await page.locator("#nl-horizon-box").textContent(), /mrdem-30m/i);
                        assert.match(await page.locator("#nl-horizon-box").textContent(), /access_status="unknown"/);
                        assert.equal((await page.locator("#nl-horizon-box").textContent()).includes("verified_open"), false);

                        // Scrub to future date (+7d) -> Live Forecast badge
                        await page.locator('#nl-archive-dialog button[data-offset="7"]').click();
                        await page.waitForFunction(() =>
                            document.querySelector("#nl-tier-badge")?.textContent === "Live Forecast",
                        );
                        assert.equal(await page.locator("#nl-tier-badge").getAttribute("data-tier"), "live");

                        // Twelve forecast sources, at the valid time holding the synthetic slices.
                        const liveUtc = new Date();
                        liveUtc.setUTCDate(liveUtc.getUTCDate() + 2);
                        liveUtc.setUTCHours(0, 0, 0, 0);
                        await page.locator("#nl-date-input").fill(formatStJohnsDate(liveUtc));
                        await page.locator("#nl-date-input").dispatchEvent("change");
                        await page.waitForFunction(() =>
                            document.querySelector('[data-provider="syn-ifs"]')?.getAttribute("data-available") === "true",
                        );
                        const forecastCards = page.locator(
                            '#nl-inspect-cards .nl-provider-card:not([data-provider="goes19_truth"]):not([data-provider="station_obs"]):not([data-provider="horizons"])',
                        );
                        assert.equal(await forecastCards.count(), 12);
                        const cardText = id => page.locator(`[data-provider="${id}"]`).innerText();
                        assert.match(await cardText("syn-ifs"), /51\/51 members/);
                        assert.match(await cardText("syn-ifs"), /Member agreement/);
                        assert.match(await cardText("syn-ifs"), /Attribution: Synthetic attribution ifs/);
                        assert.match(await cardText("syn-ifs"), /Licence: Synthetic licence/);
                        assert.match(await cardText("syn-aifs"), /Incomplete ensemble: 2 of 51 expected members missing/);
                        assert.match(await cardText("syn-gap"), /No archived slice/);
                        assert.equal((await cardText("syn-gap")).includes("0%"), false);
                        assert.match(await cardText("syn-html"), /<img src=x onerror=alert\(1\)>/);
                        assert.match(await cardText("nl-wn3"), /ADR 0003/);
                        assert.equal(await page.locator("#nl-archive-dialog img").count(), 0);
                        assert.equal((await dlg.innerText()).includes("[object Object]"), false);
                        assert.equal(await dlg.evaluate(el => el.scrollWidth > el.clientWidth + 1), false, `Twelve-source overflow at ${vp.name}`);
                        const escaped = await dlg.evaluate(el => [...el.querySelectorAll(".nl-provider-card, .nl-source-card, button, summary, select, input")]
                            .map(node => [node, node.getBoundingClientRect()])
                            .filter(([, r]) => r.width > 0 && (r.left < el.getBoundingClientRect().left - 1 || r.right > el.getBoundingClientRect().right + 1))
                            .map(([node]) => node.id || node.textContent.slice(0, 40)));
                        assert.deepEqual(escaped, [], `Clipped in dialog at ${vp.name}`);
                        if (process.env.NL_SCREENSHOT_DIR) {
                            const shot = name => page.screenshot({path: join(process.env.NL_SCREENSHOT_DIR, `${name}-${vp.name}.png`)});
                            await dlg.evaluate(el => { el.scrollTop = 0; });
                            await shot("top");
                            for (const id of ["syn-ifs", "syn-gap", "nl-wn3"]) {
                                await page.locator(`[data-provider="${id}"]`).evaluate(el => el.scrollIntoView({block: "start"}));
                                await shot(id);
                            }
                            await dlg.evaluate(el => { el.scrollTop = 0; });
                        }

                        // The date scrubber moves with the arrow keys.
                        const before = await page.locator("#nl-date-input").inputValue();
                        await page.locator("#nl-date-scrubber").focus();
                        await page.keyboard.press("ArrowLeft");
                        assert.notEqual(await page.locator("#nl-date-input").inputValue(), before);

                        // Anchor picker selects northern NL anchor (St. Anthony) and verifies zero raw coords echoed in dialog
                        await page.locator("#nl-anchor-select").selectOption("st-anthony");
                        await page.waitForTimeout(250);
                        const dlgText = await dlg.innerText();
                        assert.equal(UNCAL_PROB_RE.test(dlgText), false);
                        assert.equal(dlgText.includes("51.37"), false);
                        assert.equal(dlgText.includes("-55.59"), false);
                        assert.equal(dlgText.includes(popDir), false);
                        assert.equal(dlgText.includes("catalog.sqlite"), false);

                        // Ensure public anchor requests never leak raw lat/lon coordinates
                        for (const rawBody of inspectedBodies) {
                            assert.equal(rawBody.includes("51.37"), false);
                            assert.equal(rawBody.includes("-55.59"), false);
                        }

                        // Dialog overflow check
                        const dlgOverflow = await dlg.evaluate(el => el.scrollWidth > el.clientWidth + 1);
                        assert.equal(dlgOverflow, false, `Dialog horizontal overflow at ${vp.name}`);

                        // Escape closes dialog and restores focus to pill
                        await page.keyboard.press("Escape");
                        await dlg.waitFor({state: "hidden"});
                        const focusRestored = await page.evaluate(() => document.activeElement?.id === "nl-sync-pill");
                        assert.equal(focusRestored, true, "Escape must restore focus to #nl-sync-pill");

                        // Fit Island expands viewport cleanly across full Island of Newfoundland
                        const fitOk = await page.evaluate(() => window.AvalonSelection.fitBounds([-59.5, 46.5, -52.5, 51.7]));
                        assert.equal(fitOk, true);

                        // Verify Compare & Trip views have zero overflow/clipped controls
                        await page.getByRole("button", {name: "Compare", exact: true}).click();
                        await page.waitForFunction(() => document.body.dataset.avalonView === "other");
                        await page.waitForTimeout(150);
                        const cmpAudit = await auditChrome(page, "compare");
                        assert.equal(cmpAudit.overflow, false, `Compare overflow at ${vp.name}`);
                        assert.deepEqual(cmpAudit.clipped, [], `Compare clipped at ${vp.name}: ${JSON.stringify(cmpAudit.clipped)}`);

                        await page.getByRole("button", {name: "Trip", exact: true}).click();
                        await page.waitForTimeout(150);
                        assert.equal(await page.evaluate(() => document.querySelector("article")?.firstElementChild?.id), "trip-v4-slot");
                        const tripAudit = await auditChrome(page, "trip");
                        assert.equal(tripAudit.overflow, false, `Trip overflow at ${vp.name}`);
                        assert.deepEqual(tripAudit.clipped, [], `Trip clipped at ${vp.name}: ${JSON.stringify(tripAudit.clipped)}`);

                        assert.deepEqual(external, [], `Unexpected external requests: ${JSON.stringify(external)}`);
                        assert.deepEqual(pageErrors, [], `Page errors: ${JSON.stringify(pageErrors)}`);
                        assert.deepEqual(consoleErrors, [], `Console errors: ${JSON.stringify(consoleErrors)}`);
                    } finally {
                        await ctx.close();
                    }
                });
            }
        } finally {
            await stopServer(popServer.child);
        }

        // 2. Empty/offline archive degrades gracefully with explicit gap banner
        const emptyServer = await startConfiguredServer({archiveDir: emptyDir, mode: "empty"});
        try {
            await t.test("empty offline archive shows explicit coverage gap and disables refresh", async () => {
                const ctx = await browser.newContext({viewport: {width: 320, height: 680}, serviceWorkers: "block"});
                try {
                    await ctx.route("**/*", r => new URL(r.request().url()).origin === emptyServer.origin ? r.continue() : r.abort());
                    const page = await ctx.newPage();
                    page.setDefaultTimeout(12_000);
                    await page.goto(`${emptyServer.origin}/avalon`, {waitUntil: "domcontentloaded"});
                    await page.locator("#nl-sync-pill").waitFor({state: "visible"});
                    await page.waitForFunction(() => document.querySelector("#nl-sync-pill")?.getAttribute("data-state") === "offline");
                    await page.locator("#nl-sync-pill").click();
                    await page.locator("#nl-gap-banner").waitFor({state: "visible"});
                    const gapText = await page.locator("#nl-gap-banner").textContent();
                    assert.match(gapText, /not initialized|empty/i);
                    assert.equal(await page.locator("#nl-sync-refresh-free").isDisabled(), true);
                    assert.equal(await page.locator("#nl-sync-wn3").isDisabled(), true);
                    assert.match(await page.locator("#nl-horizon-box").textContent(), /access_status="unknown"/);
                } finally {
                    await ctx.close();
                }
            });
        } finally {
            await stopServer(emptyServer.child);
        }

        // 3. Auto-sync enabled automatically triggers non-blocking free refresh on app open
        const autoServer = await startConfiguredServer({archiveDir: autoDir, mode: "autosync"});
        try {
            await t.test("auto-sync enabled triggers non-blocking free refresh on app open", async () => {
                const ctx = await browser.newContext({viewport: {width: 1366, height: 826}, serviceWorkers: "block"});
                const refreshPayloads = [];
                try {
                    await ctx.route("**/*", route => {
                        const req = route.request();
                        const url = new URL(req.url());
                        if (url.origin !== autoServer.origin) return route.abort();
                        if (url.pathname === "/avalon/sync/refresh") {
                            refreshPayloads.push(req.postDataJSON());
                        }
                        return route.continue();
                    });
                    const page = await ctx.newPage();
                    page.setDefaultTimeout(12_000);
                    const refreshResPromise = page.waitForResponse(
                        r => r.url().endsWith("/avalon/sync/refresh") && r.request().method() === "POST",
                    );
                    await page.goto(`${autoServer.origin}/avalon`, {waitUntil: "domcontentloaded"});
                    const refreshRes = await refreshResPromise;
                    assert.equal(refreshRes.ok(), true);
                    await page.waitForFunction(() =>
                        document.querySelector("#nl-sync-pill")?.getAttribute("data-state") === "up_to_date",
                    );
                    assert.ok(refreshPayloads.length >= 1, "Expected app-open auto-sync refresh POST");
                    assert.deepEqual(refreshPayloads[0], {force: false, include_billable: false});
                } finally {
                    await ctx.close();
                }
            });
        } finally {
            await stopServer(autoServer.child);
        }
    } finally {
        if (browser) await browser.close();
        rmSync(tmpRoot, {recursive: true, force: true});
    }
});
