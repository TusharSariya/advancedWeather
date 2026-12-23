import assert from "node:assert/strict";
import {resolve} from "node:path";
import test from "node:test";
import {pathToFileURL} from "node:url";

const base = process.env.AVALON_POINT_TEST_URL;
const modulePath = process.env.PLAYWRIGHT_MODULE ?? "poc/map/web/node_modules/playwright-core/index.mjs";
const evidencePath = "/avalon/point-evidence";

async function waitText(page, selector, expected) {
    await page.waitForFunction(([target, text]) =>
        document.querySelector(target)?.textContent.includes(text), [selector, expected]);
}

test("retained Avalon replay on desktop and phone with keyboard access and no external requests", {
    skip: !base,
}, async () => {
    const {chromium} = await import(pathToFileURL(resolve(modulePath)));
    const browser = await chromium.launch({channel: "chrome"});
    try {
        for (const width of [1280, 390]) {
            const context = await browser.newContext({viewport: {width, height: 850}, isMobile: width < 700,
                hasTouch: width < 700});
            try {
                await replay(context, width);
            } finally {
                await context.close();
            }
        }
    } finally {
        await browser.close();
    }
});

async function replay(context, width) {
    const requests = [];
    const external = [];
    const navigation = [];
    let startManifest, releaseManifest;
    const manifestStarted = new Promise(resolve => { startManifest = resolve; });
    const manifestPaused = new Promise(resolve => { releaseManifest = resolve; });
    await context.route("**/*", async route => {
        const request = route.request();
        const url = new URL(request.url());
        navigation.push(url.href + (request.postData() ?? ""));
        if (url.origin !== new URL(base).origin) {
            external.push(url.origin);
            return route.abort();
        }
        if (url.pathname.startsWith(evidencePath)) requests.push({url, request});
        if (url.pathname === evidencePath + "/manifest") {
            startManifest();
            await manifestPaused;
        }
        return route.continue();
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(new URL("/avalon", base).href);
    const preset = page.getByLabel("Public town");
    const more = page.getByText("More", {exact: true});
    const opener = page.getByRole("link", {name: "Point evidence"});
    const dialog = page.getByRole("dialog", {name: "Point evidence"});
    const close = dialog.getByRole("button", {name: "Close"});
    const read = product => `[data-evidence-product="${product}"]`;
    const cutoff = dialog.getByLabel("Decision cutoff (UTC)");
    await preset.selectOption("whitbourne");
    assert.equal(await preset.inputValue(), "whitbourne");

    async function open(wait = true) {
        await more.focus();
        await page.keyboard.press("Enter");
        await opener.focus();
        await page.keyboard.press("Enter");
        assert.equal(await dialog.isVisible(), true);
        assert.equal(await close.evaluate(el => el === document.activeElement), true);
        if (wait) await page.waitForSelector(read("hrdem"));
    }

    async function exit() {
        await page.keyboard.press("Escape");
        await dialog.waitFor({state: "hidden"});
        await page.waitForFunction(() => document.querySelector(".avalon-more summary") === document.activeElement);
    }

    await open(false);
    await manifestStarted;
    await exit();
    await open(false);
    const originalCutoff = await cutoff.inputValue();
    await cutoff.fill("2026-12-22T15:21:29Z");
    const finished = page.waitForResponse(response => response.url().endsWith(evidencePath + "/manifest"));
    releaseManifest();
    await finished;
    await waitText(page, "[data-evidence-status]", "Apply the clocks");
    assert.equal(await dialog.locator("dd").count(), 0);
    assert.equal(requests.filter(({url}) => url.pathname.endsWith("/manifest")).length, 1);
    assert.equal(requests.length, 1);
    await cutoff.fill(originalCutoff);
    await cutoff.press("Enter");
    await waitText(page, read("hrdem"), "Ground 67.672 m");
    await waitText(page, read("hrdem"), "Surface 69.508 m");
    await waitText(page, read("hrdem"), "Native row 200, column 200");
    await waitText(page, read("c13"), "Outside retained coverage");
    await waitText(page, read("daily"), "No qualified snow pair");
    await waitText(page, read("daily"), "0.545 nW/sr/cm²");
    await waitText(page, read("monthly"), "1.659 nW/sr/cm²");
    await waitText(page, read("annual"), "1.192 nW/sr/cm²");
    await waitText(page, "[data-evidence-status]", "12:34:00");
    assert.ok(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth + 1));
    await exit();

    const picker = page.getByRole("button", {name: "Pick point"});
    await picker.focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Enter");
    await open();
    await waitText(page, read("hrdem"), "Outside retained coverage");
    assert.doesNotMatch(await dialog.textContent(), /67\.672|69\.508/);
    await exit();

    await preset.selectOption("stjohns");
    assert.equal(await preset.inputValue(), "stjohns");
    await open();
    await waitText(page, read("c13"), "241.410 K");
    await waitText(page, read("c13"), "DQF 0");
    await cutoff.focus();
    assert.equal(await cutoff.evaluate(el => el === document.activeElement), true);
    await page.keyboard.press("ControlOrMeta+A");
    await page.keyboard.insertText("2026-12-22T15:21:29Z");
    assert.doesNotMatch(await dialog.textContent(), /241\.410 K/);
    await page.keyboard.press("Enter");
    await waitText(page, read("c13"), "Source receipt is after the cutoff");
    assert.doesNotMatch(await dialog.textContent(), /241\.410 K/);
    await exit();

    const exampleDevice = [-53.514293, 47.437823];
    await page.evaluate(coordinates => window.AvalonSelection.selectDevice(coordinates, {accuracyM: 30}), exampleDevice);
    await open();
    await waitText(page, "[data-evidence-status]", "Device location");
    assert.doesNotMatch(await dialog.textContent(), /241\.410 K|67\.672 m/);
    await exit();
    assert.ok(navigation.every(value => exampleDevice.every(number => !value.includes(String(number)))));

    const fixedResource = /^\/avalon\/point-evidence\/(manifest|tile\/[a-z0-9-]{1,64})$/;
    assert.ok(requests.length, "observed evidence requests");
    assert.ok(requests.every(({url, request}) =>
        fixedResource.test(url.pathname) && url.search === "" && request.method() === "GET" && !request.postData()));
    assert.deepEqual(external, []);
    assert.deepEqual(errors, []);
    console.log(`${width}px retained replay: two HRDEM heights, crop exit, C13 late cutoff, and no snow pair; ${requests.length} fixed-ID requests`);
}
