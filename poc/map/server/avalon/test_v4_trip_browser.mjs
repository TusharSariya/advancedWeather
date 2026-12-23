import assert from "node:assert/strict";
import {resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";

const origin = process.env.BASE_URL;
const endpoint = "/avalon/trip-v4";

test("v4 Trip works offline on desktop and phone", {skip: !origin}, async t => {
    const module = process.env.PLAYWRIGHT_MODULE ?? "poc/map/web/node_modules/playwright-core/index.mjs";
    const {chromium} = await import(pathToFileURL(resolve(module)));
    const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_EXECUTABLE,
        args: ["--disable-background-networking"],
    });
    try {
        for (const viewport of [{width: 1366, height: 826}, {width: 320, height: 680}]) {
            await t.test(viewport.width + "px", async () => {
                const context = await browser.newContext({viewport, serviceWorkers: "block"});
                try {
                    const external = [], requests = [], errors = [], traffic = [], finished = [];
                    await context.route("**/*", async route => {
                        const url = new URL(route.request().url());
                        traffic.push(url.href + (route.request().postData() ?? ""));
                        if (url.origin !== origin) {
                            external.push(url.origin);
                            return route.abort();
                        }
                        if (url.pathname === endpoint) requests.push(route.request().postDataJSON());
                        return route.continue();
                    });
                    const page = await context.newPage();
                    page.on("requestfinished", request => {
                        if (new URL(request.url()).origin === origin) finished.push(request.sizes());
                    });
                    page.setDefaultTimeout(15_000);
                    page.on("pageerror", error => errors.push(error.message));
                    await page.addInitScript(() => {
                        const originalNow = Date.now;
                        Date.now = () => originalNow() + (window.testClockJump ?? 0);
                    });
                    const initial = page.waitForResponse(response => new URL(response.url()).pathname === endpoint);
                    const navigationStart = performance.now();
                    await page.goto(origin + "/avalon?variant=C");
                    const replay = await (await initial).json();
                    const panel = page.locator(".v4-trip");
                    await panel.getByText("No clear winner", {exact: true}).waitFor();
                    const firstTripMs = Math.round(performance.now() - navigationStart);
                    await panel.getByText(/\[-1\.08, \+0\.92\] utility/).first().waitFor();
                    await panel.getByText(/Tie at late-opening weight 0\.54/).waitFor();
                    assert.equal(await page.locator("article").evaluate(article =>
                        article.firstElementChild.id), "trip-v4-slot");

                    if (process.env.AVALON_CHECK_RETAINED === "1") {
                        assert.equal(replay.retained.status, "available");
                    }
                    if (replay.retained.status === "available") {
                        await panel.getByText(/36 of 64 members/).waitFor();
                        await page.evaluate(() => {
                            window.testClockJump = 30 * 24 * 60 * 60 * 1000;
                            window.dispatchEvent(new Event("pageshow"));
                        });
                        await panel.getByText(/local snapshot is unavailable or expired/).waitFor();
                        assert.equal(await panel.getByText(/36 of 64 members/).count(), 0);
                        await page.evaluate(() => {
                            window.testClockJump = 0;
                            window.dispatchEvent(new Event("pageshow"));
                        });
                    }
                    const late = panel.getByLabel(/Assume late-opening weight/);
                    await late.focus();
                    await late.press("Space");
                    await panel.getByText(/\[\+0\.12, \+0\.52\] utility/).first().waitFor();
                    await panel.getByText(/Falls below the 0\.15 minimum/).waitFor();
                    await panel.getByLabel("Apply simulated error allowance").check();
                    await panel.getByText(/Simulated error allowance \+0\.1324/).waitFor();
                    await panel.getByText("No clear winner", {exact: true}).waitFor();
                    await panel.getByText("Simulated wait and recheck policies").click();
                    await panel.getByText(/late update.*Return from the stop.*0\.4 h/).waitFor();

                    const originControl = page.getByLabel("Trip origin source");
                    const oldOrigin = await originControl.inputValue();
                    const oldPoint = await page.evaluate(() => JSON.stringify(window.AvalonSelection.current()));
                    await panel.getByText("Trip settings", {exact: true}).click();
                    const cap = panel.getByLabel("Hard outbound drive cap (seconds)");
                    await cap.fill("1200");
                    await panel.getByText("Apply settings to compare the alternatives.").waitFor();
                    assert.equal(await panel.getByText(/\[\+0\.12, \+0\.52\] utility/).count(), 0);
                    await panel.getByRole("button", {name: "Apply settings"}).press("Enter");
                    await panel.getByText(/late update.*Return from the stop.*0\.4 h/).waitFor();
                    await panel.getByText(/received update.*Return from the stop.*0\.4 h/).waitFor();
                    assert.equal(requests.at(-1).timing.maxOutboundDriveSeconds, 1200);
                    assert.equal(await originControl.inputValue(), oldOrigin);
                    assert.equal(await page.evaluate(() => JSON.stringify(window.AvalonSelection.current())), oldPoint);
                    const syntheticDevice = [-53.514293, 47.437823];
                    await page.evaluate(point => window.AvalonSelection.selectDevice(point, {accuracyM: 30}), syntheticDevice);
                    await cap.fill("3600");
                    const warmStart = performance.now();
                    await panel.getByRole("button", {name: "Apply settings"}).press("Enter");
                    await panel.getByText(/received update.*Continue from the stop.*1 h/).waitFor();
                    const warmTripMs = Math.round(performance.now() - warmStart);
                    assert.equal(requests.at(-1).timing.maxOutboundDriveSeconds, 3600);
                    assert.equal(await page.evaluate(() => window.AvalonSelection.current().origin), "device");
                    const persisted = await page.evaluate(async () => ({
                        local: Object.entries(localStorage), session: sessionStorage.length, cookies: document.cookie,
                        indexes: (await indexedDB.databases()).length, caches: (await caches.keys()).length,
                    }));
                    const {local, ...storage} = persisted;
                    assert.deepEqual(storage, {session: 0, cookies: "", indexes: 0, caches: 0});
                    assert.deepEqual(local.map(([key]) => key), ["avalon.trip.v4.settings"]);
                    assert.deepEqual(JSON.parse(local[0][1]), requests.at(-1));
                    assert.ok(traffic.every(entry => syntheticDevice.every(value => !entry.includes(String(value)))));
                    for (const options of requests) {
                        assert.deepEqual(Object.keys(options).sort(), ["assumptions", "preferences", "timing", "version"]);
                        assert.doesNotMatch(JSON.stringify(options), /coordinates|latitude|longitude|position|origin|gps/i);
                    }

                    await page.locator("#trip-preference-result").getByText(/Nearby leads/).waitFor();
                    await page.locator(".trip-recheck-view").waitFor();
                    const laidOut = await panel.evaluate(node => node.scrollWidth <= node.clientWidth);
                    assert.equal(laidOut, true);
                    await page.reload();
                    await panel.getByText("No clear winner", {exact: true}).waitFor();
                    assert.equal(await page.evaluate(() => window.AvalonSelection.current().origin), "preset");
                    assert.ok(traffic.every(entry => syntheticDevice.every(value => !entry.includes(String(value)))));
                    assert.deepEqual(external, []);
                    assert.deepEqual(errors, []);
                    const sizes = await Promise.all(finished);
                    t.diagnostic(JSON.stringify({
                        viewport: viewport.width, firstTripMs, warmTripMs,
                        loopbackObservedRequests: traffic.length, loopbackFinishedRequests: sizes.length,
                        loopbackFinishedRequestBodyBytes: sizes.reduce((n, size) => n + size.requestBodySize, 0),
                        loopbackFinishedResponseBodyBytes: sizes.reduce((n, size) => n + size.responseBodySize, 0),
                        externalRequests: external.length,
                    }));
                } finally {
                    await context.close();
                }
            });
        }
    } finally {
        await browser.close();
    }
});
