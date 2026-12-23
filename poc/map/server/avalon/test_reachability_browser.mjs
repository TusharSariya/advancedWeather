import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";
import {defaultV4Settings} from "./v4_settings.mjs";

const origin = process.env.BASE_URL;
const source = "wx654-frames";
const valid = "2026-12-23T00:00:00+00:00";

test("public replay endpoint rejects selector parameters and cross-site calls", {skip: !origin}, async () => {
    const path = origin + "/avalon/reachability";
    const [query, crossSite, write] = await Promise.all([
        fetch(path + "?destination=whitbourne"),
        fetch(path, {headers: {"Sec-Fetch-Site": "cross-site"}}),
        fetch(path, {method: "POST"}),
    ]);
    assert.deepEqual([query.status, crossSite.status, write.status], [400, 403, 405]);
});
const sqliteWeather = `
import hashlib, json, sqlite3, sys
from pathlib import Path

cache = Path(sys.argv[1]).expanduser().resolve()
with sqlite3.connect(cache.as_uri() + '?mode=ro&immutable=1', uri=True) as db:
    row = db.execute("""
        SELECT key, receipt, digest, payload FROM objects
        WHERE source=? AND valid=? AND json_extract(key, '$.member')='wn'
        AND json_extract(key, '$.field')='cloud'
        ORDER BY json_extract(key, '$.initialization') DESC LIMIT 1
    """, (sys.argv[2], sys.argv[3])).fetchone()
key, receipt, digest, payload = row
assert hashlib.sha256(payload).hexdigest() == digest
record = json.loads(payload)
cell_id = record['sites']['whitbourne']
cell = next(cell for cell in record['cells'] if cell['index'] == cell_id)
print(json.dumps(dict(key=json.loads(key), receipt=receipt, digest=digest,
                      units=record['units'], cell=cell)))
`;

async function activate(control) {
    await control.focus();
    await control.press("Enter");
}

for (const viewport of [{width: 1366, height: 826}, {width: 320, height: 680}]) {
    test(`offline Avalon reachability and privacy at ${viewport.width}px`, {skip: !origin}, async t => {
        const modulePath = process.env.PLAYWRIGHT_MODULE ?? "poc/map/web/node_modules/playwright-core/index.mjs";
        const {chromium} = await import(pathToFileURL(resolve(modulePath)));
        const browser = await chromium.launch({
            ...(process.env.CHROMIUM_EXECUTABLE ? {executablePath: process.env.CHROMIUM_EXECUTABLE} : {}),
        });
        try {
            const context = await browser.newContext({viewport, serviceWorkers: "block"});
            const page = await context.newPage();
            page.setDefaultTimeout(15_000);
            const requests = [], errors = [], downloads = [];
            await context.route("**/*", route => {
                const request = route.request();
                const url = new URL(request.url());
                requests.push({url: url.href, method: request.method(), body: request.postData()});
                return url.origin === origin ? route.continue() : route.abort();
            });
            page.on("pageerror", error => errors.push(error.message));
            page.on("console", message => { if (message.type() !== "error") errors.push(message.text()); });
            page.on("download", download => downloads.push(download.suggestedFilename()));
            await page.addInitScript(() => {
                Object.defineProperty(navigator, "geolocation", {value: {
                    getCurrentPosition(_success, deny) { deny({code: 1}); },
                }});
            });

            const replay = page.waitForResponse(response => new URL(response.url()).pathname === "/avalon/reachability");
            await page.goto(origin + "/avalon?variant=C");
            const records = await (await replay).json();
            assert.equal(records.version, "avalon-reachability/v1");
            assert.equal(records.windows.decisionAt, "2026-12-22T23:30:00Z");
            const now = page.locator('[data-plan="now"]');
            const later = page.locator('[data-plan="fixed_delay"]');
            await now.getByText("20 min attainable · Meets minimum").waitFor();
            await later.getByText("5 min attainable · Excluded").waitFor();
            await now.getByText("95 driving min · 20 min to get ready · 15 min to pack and exit.").waitFor();
            await activate(now.getByText("Phase timing"));
            await now.getByText("Attainable observing · 21:00 to 21:20").waitFor();
            await now.getByText("Return route · 21:35 to 22:30").waitFor();
            const nowBands = await now.locator("[data-phase]").count();
            assert.equal(nowBands, 5);

            const forecast = page.getByRole("slider", {name: "Forecast time"});
            const oldForecast = await forecast.inputValue();
            const selectCase = async name => {
                const option = page.getByRole("radio", {name, exact: true});
                await option.focus();
                await option.press("Space");
            };
            await selectCase("Parking permission missing");
            await now.getByText("Parking permission is missing.", {exact: false}).waitFor();
            assert.equal(await now.locator("[data-phase]").count(), 0);
            await selectCase("Gate closure known by decision");
            await now.getByText("The gate closure blocks complete exit.").waitFor();
            await selectCase("Gate closure received after decision");
            await now.getByText("20 min attainable · Meets minimum").waitFor();
            assert.equal(await now.locator("[data-phase]").count(), nowBands);
            assert.equal(await forecast.inputValue(), oldForecast);

            await activate(page.getByRole("button", {name: "Use my location", exact: true}));
            await activate(page.getByRole("button", {name: "Locate once", exact: true}));
            await page.getByText("Location permission was denied.").waitFor();
            const set = page.getByRole("button", {name: "Set origin", exact: true});
            await activate(set);
            const destination = page.getByLabel("Destination", {exact: true});
            await destination.focus();
            await destination.press("w");
            await destination.press("Tab");
            const [outbound, returning] = records.road.legs;
            await page.locator(`[data-record-id="${outbound.id}"]`).getByText(/4179\.7 s/).waitFor();
            await page.locator(`[data-record-id="${returning.id}"]`).getByText(/4112\.2 s/).waitFor();

            if (process.env.AVALON_RETAINED_CACHE) {
                const raw = JSON.parse(execFileSync(process.env.PYTHON ?? "python3", [
                    "-B", "-c", sqliteWeather, process.env.AVALON_RETAINED_CACHE, source, valid,
                ], {encoding: "utf8"}));
                const frame = await page.evaluate(async valid => {
                    const response = await fetch("/frame?model=wn&field=cloud&valid=" + encodeURIComponent(valid));
                    return response.json();
                }, valid);
                assert.equal(frame.digest, raw.digest);
                assert.equal(frame.initialization, raw.key.initialization);
                assert.equal(frame.recordReceipt, raw.receipt);
                assert.equal(frame.valid, raw.key.valid);
                assert.equal(frame.units, raw.units);
                const cloud = frame.cells.find(cell => cell.index === frame.sites.whitbourne);
                assert.deepEqual(cloud, raw.cell);
                const sample = page.locator('section[aria-label="Total cloud"] div.row')
                    .filter({has: page.locator('button[title="2026-12-23T00:00:00Z"]')});
                await sample.getByText(cloud.value.toFixed(1) + raw.units, {exact: true}).first().waitFor();
                const cloudReadings = page.locator('section[aria-label="Total cloud"]');
                const settledReadings = await cloudReadings.innerText();
                await selectCase("Baseline");
                assert.equal(await cloudReadings.innerText(), settledReadings);
                t.diagnostic(`retained ${raw.key.source} ${raw.key.valid} · cell ${cloud.index} · ${cloud.value}${raw.units} · ${raw.digest}`);
            }

            await activate(page.getByRole("button", {name: "Pick point", exact: true}));
            await page.keyboard.press("ArrowRight");
            await page.keyboard.press("Enter");
            const originSource = page.getByLabel("Trip origin source");
            await originSource.focus();
            await originSource.press("i");
            await originSource.press("Tab");
            await activate(set);
            await page.getByText("Route evidence for this origin is unresolved.").waitFor();
            const coordinates = await page.evaluate(() => window.AvalonTrip.current().origin.coordinates);
            assert.equal(await page.locator("[data-record-id]").count(), 0);
            assert.ok(requests.every(request => new URL(request.url).origin === origin));
            assert.deepEqual(requests.filter(request => new URL(request.url).pathname === "/avalon/reachability"),
                [{url: origin + "/avalon/reachability", method: "GET", body: null}]);
            const v4Settings = defaultV4Settings();
            v4Settings.preferences.prices = {drive: .08, excess: 0, wait: 0, regret: 0};
            v4Settings.preferences.switchHurdle = .15;
            const tripPosts = requests.filter(request => new URL(request.url).pathname === "/avalon/trip-v4");
            assert.equal(tripPosts.length, 1);
            assert.equal(tripPosts[0].url, origin + "/avalon/trip-v4");
            assert.equal(tripPosts[0].method, "POST");
            assert.deepEqual(JSON.parse(tripPosts[0].body), v4Settings);
            assert.ok(requests.filter(request => request.method === "POST" && !tripPosts.includes(request))
                .every(request => Object.keys(JSON.parse(request.body)).sort().join(",") === "cellId,field,gridVersion,model"));
            const persisted = await page.evaluate(async () => ({
                url: location.href, history: history.state,
                local: {...localStorage}, session: {...sessionStorage}, cookies: document.cookie,
                caches: await caches.keys(), databases: (await indexedDB.databases()).map(db => db.name),
                overflow: document.documentElement.scrollWidth > innerWidth,
            }));
            assert.equal(persisted.overflow, false);
            const audit = JSON.stringify({requests, persisted, errors, downloads});
            assert.ok(coordinates.every(value => !audit.includes(String(value))));
            assert.deepEqual(downloads, []);
            assert.deepEqual(errors, []);
            await activate(page.getByRole("button", {name: "Clear origin", exact: true}));
            await page.getByText("Set a Trip origin to compare the public road model.").waitFor();
            assert.equal(await page.evaluate(() => document.activeElement.id), "trip-origin-set");
        } finally {
            await browser.close();
        }
    });
}
