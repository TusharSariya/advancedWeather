import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";
import {buildRecheckComparison} from "./recheck_view.mjs";

const origin = process.env.BASE_URL;
const endpoint = "/avalon/recheck";
const readCatalogue = `
from hashlib import sha256
import json, sqlite3, sys
from pathlib import Path
from contextlib import closing

root = Path(sys.argv[1]).resolve()
with closing(sqlite3.connect((root / 'catalogue.sqlite3').as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
    identity, receipt = map(json.loads, db.execute(
        "SELECT identity, receipt FROM packages WHERE id=?", (sys.argv[2],)).fetchone())
manifest = receipt['manifest']
frame = next(f for f in manifest['frames'] if f['validUtc'] == sys.argv[3])
descriptor = receipt['objects'][frame['file']]
blob = (root / 'blobs' / descriptor['sha256']).read_bytes()
assert sha256(blob).hexdigest() == descriptor['sha256']
cells = {cell['index']: cell for cell in json.loads(blob)}
print(json.dumps(dict(identity=identity, units=manifest['units'], receipt=manifest['fullReceiptUtc'],
                      release=manifest['releaseUtc'], issue=manifest['issueUtc'],
                      expires=manifest.get('expires_at'), digest=frame['sha256'],
                      sites={site: cells[index] for site, index in frame['sites'].items()})))
`;

test("fixed API replay retains original plans and suppresses expected scores", {skip: !origin}, async () => {
    const response = await fetch(origin + endpoint);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get("cache-control"), "no-store");
    const api = await response.json();
    const {routes, plans, result, cases, departure, earlyPlans} = buildRecheckComparison(api);
    assert.equal(departure.cutoff, "2027-01-11T00:00:00Z");
    assert.equal(departure.support[0].snapshot.snapshot_id, "cloud-initial");
    assert.equal(cases.late.history.cutoff, "2027-01-11T00:35:00Z");
    assert.deepEqual(cases.late.history.support[0], departure.support[0]);
    assert.equal(cases.late.finalReceipt, "2027-01-11T00:36:00Z");
    assert.ok(cases.late.exclusions.some(row => row.snapshot_id === "cloud-revision" && row.reason === "late"));
    assert.ok(cases.expired.history.support[0].reasons.includes("expired"));
    assert.deepEqual(result.decisions.map(row => [row.id, row.actionId, row.weight]),
        [["late", "abort", null], ["timely", "fixture-b", null], ["expired", "abort", null], ["early", "fixture-b", null]]);
    assert.equal(cases.early.homeHistory.cutoff, "2027-01-11T00:10:00Z");
    assert.equal(earlyPlans.get("early").branchId, "fixture-b");
    assert.equal(earlyPlans.get("early").observing.durationMs, 600000);
    assert.equal(earlyPlans.get("late").sourceId, "home");
    assert.equal(plans.get("abort").approach.departedAt, routes.decisionAt);
    assert.equal(plans.get("abort").departAt, "2027-01-11T00:35:00.000Z");
    assert.equal(plans.get("abort").homeArrivalAt, "2027-01-11T01:05:00.000Z");
    assert.equal(plans.get("abort").drivingMs, 3600000);
    assert.equal(plans.get("fixture-a").observing.durationMs, 900000);
    assert.equal(plans.get("fixture-b").observing.durationMs, 900000);
    assert.equal(result.status, "conditional");
    assert.equal(result.memberWeights, null);
    assert.deepEqual(result.original.bestIds, []);
    assert.deepEqual(result.stop.bestIds, []);
    assert.ok(result.candidates.every(row => row.netBounds === null));
    assert.ok(result.comparisons.every(row => row.bounds === null));
    const switchHome = result.comparisons.find(row => row.ids.join() === "switch,home");
    assert.deepEqual(switchHome.rows.find(row => row.scenarioId === "late").net.map(n => n.toFixed(2)),
        ["-1.13", "-1.13"]);
    const homeWait = result.comparisons.find(row => row.ids.join() === "home,wait-home");
    assert.ok(homeWait.rows.every(row => row.net.every(value => Math.abs(value - 0.07) < 1e-12)));
    assert.ok(result.candidates.find(row => row.id === "home").rows.find(row =>
        row.scenarioId === "expired").observation === "unknown");

    const [query, crossSite, post] = await Promise.all([
        fetch(origin + endpoint + "?site=home"),
        fetch(origin + endpoint, {headers: {"Sec-Fetch-Site": "cross-site"}}),
        fetch(origin + endpoint, {method: "POST"}),
    ]);
    assert.deepEqual([query.status, crossSite.status, post.status], [400, 403, 405]);
});

test("Trip recheck works by keyboard and matches immutable HRDPS evidence", {skip: !origin}, async t => {
    const module = process.env.PLAYWRIGHT_MODULE ?? "poc/map/web/node_modules/playwright-core/index.mjs";
    const {chromium} = await import(pathToFileURL(resolve(module)));
    const browser = await chromium.launch({executablePath: process.env.CHROMIUM_EXECUTABLE});
    try {
        for (const width of [1366, 320]) {
            await t.test(`${width}px`, async () => {
                const context = await browser.newContext({viewport: {width, height: 740}, serviceWorkers: "block"});
                try {
                    const external = [];
                    await context.route("**/*", route => {
                        const url = new URL(route.request().url());
                        if (url.origin === origin) return route.continue();
                        external.push(url.origin);
                        return route.abort();
                    });
                    const page = await context.newPage();
                    page.setDefaultTimeout(15_000);
                    const errors = [];
                    page.on("pageerror", error => errors.push(error.message));
                    let replayRequests = 0;
                    page.on("request", request => {
                        if (new URL(request.url()).pathname === endpoint) replayRequests++;
                    });
                    const incoming = page.waitForResponse(r => new URL(r.url()).pathname === endpoint);
                    await page.goto(origin + "/avalon?variant=C");
                    const {retainedCloud: cloud} = await (await incoming).json();
                    const panel = page.getByRole("region", {name: "One recheck before continuing"});
                    const result = panel.locator("#recheck-choice");
                    const readout = await result.textContent();
                    assert.match(readout, /Original departure at 20:30.*At 21:05: Return home.*60 driving minutes.*21:35/);
                    const timing = panel.getByText("Plan timing, effort and usable minutes", {exact: true});
                    assert.equal(await panel.locator("#recheck-plans").isVisible(), false);
                    await timing.press("Enter");
                    assert.equal(await panel.locator("#recheck-plans").isVisible(), true);
                    assert.equal(await panel.locator("[data-plan]").count(), 14);
                    assert.match(await panel.getByRole("heading", {name: "Fixed delay · Branch A"}).nth(1)
                        .locator("..").textContent(), /22:15.*5 scheduled min.*insufficient gap/s);
                    const receipt = panel.getByRole("radio", {name: "Late receipt at 21:06"});
                    await receipt.press("ArrowDown");
                    assert.match(await result.textContent(), /20:30.*At 21:05: Recheck · Continue to B.*160 driving minutes.*00:00/);
                    await panel.getByRole("radio", {name: "Timely receipt at 21:04"}).press("ArrowDown");
                    assert.match(await result.textContent(), /Return home/);
                    await panel.getByText("Visibility unknown after expiry.", {exact: false}).waitFor();
                    const paired = panel.getByText("Paired net scores", {exact: true});
                    await paired.press("Enter");
                    await panel.getByText(/Expected gains are unavailable/).waitFor();
                    assert.match(await panel.locator("#recheck-pairs").textContent(), /Return home ·\s+0.00/);
                    const history = panel.getByText("Frozen histories and exclusions", {exact: true});
                    await history.press("Enter");
                    await panel.getByText("21:05 decision history").waitFor();
                    assert.match(await panel.locator("#recheck-history").textContent(), /cloud-initial · expired/);
                    await panel.getByRole("radio", {name: "Initial snapshot expires"}).press("ArrowDown");
                    await panel.getByRole("heading", {name: "Home recheck at 20:40 · Leave for Branch B"}).waitFor();
                    assert.match(await panel.locator("#recheck-home-choice").textContent(), /20:40 · Leave for Branch B/);
                    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
                    assert.equal(replayRequests, 1);

                    if (process.env.AVALON_M3_STORE) {
                        const raw = JSON.parse(execFileSync("python3", ["-B", "-c", readCatalogue,
                            process.env.AVALON_M3_STORE, cloud.packageId, cloud.validUtc], {encoding: "utf8"}));
                        assert.equal(cloud.status, "available");
                        assert.equal(cloud.validUtc, "2026-12-23T01:00:00Z");
                        assert.equal(cloud.cutoffUtc, raw.receipt);
                        const source = panel.getByText("Retained source record", {exact: true});
                        await source.press("Enter");
                        assert.match(await source.locator("..").textContent(), /Revision 1.*Release unknown.*Complete receipt 2026-12-22T10:14:37.210127Z/s);
                        assert.equal(cloud.source, raw.identity.provider);
                        assert.equal(cloud.revision, raw.identity.revision);
                        assert.equal(cloud.run, raw.identity.run);
                        assert.equal(cloud.grid, raw.identity.grid);
                        assert.equal(cloud.units, raw.units);
                        assert.equal(cloud.fullReceiptUtc, raw.receipt);
                        assert.equal(cloud.releaseUtc, raw.release);
                        assert.equal(cloud.issueUtc, raw.issue);
                        assert.equal(cloud.expiresUtc, raw.expires);
                        assert.equal(cloud.originalSha256, raw.digest);
                        for (const [site, value] of Object.entries({stjohns: "98.975%", whitbourne: "82.775%"})) {
                            const native = raw.sites[site];
                            const expected = Object.fromEntries(["index", "lat", "lon", "value"]
                                .map(key => [key, native[key]]));
                            assert.deepEqual(cloud.samples[site], {...expected, masked: false, reason: null});
                            const displayed = await panel.locator(`[data-hrdps-site="${site}"]`).textContent();
                            for (const label of [value, native.index, native.lat.toFixed(6), native.lon.toFixed(6), "Mask clear"]) {
                                assert.ok(displayed.includes(String(label)), displayed);
                            }
                        }
                    }
                    assert.deepEqual(external, []);
                    assert.deepEqual(errors, []);
                } finally {
                    await context.close();
                }
            });
        }
    } finally {
        await browser.close();
    }
});
