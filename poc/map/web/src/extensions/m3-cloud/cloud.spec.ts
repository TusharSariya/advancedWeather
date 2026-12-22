import { test, expect } from "@playwright/test";
for (const width of [320, 1280])
  for (const zoom of [8, 11])
    test(`native cells ${width}px zoom ${zoom}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await page.route("**/*", (route) =>
        new URL(route.request().url()).hostname === "127.0.0.1"
          ? route.continue()
          : route.abort(),
      );
      await page.goto("/?offline=1");
      const result = await page.evaluate(
        async ({ zoom }) => {
          const { default: extension, color } = await import(
            /* @vite-ignore */ String("/src/extensions/m3-cloud/index.ts")
          );
          const app = document.createElement("div");
          document.body.append(app);
          const host = document.createElement("div");
          app.append(host);
          const mapHost = document.createElement("div");
          app.append(mapHost);
          Object.assign(mapHost.style, { width: "300px", height: "300px" });
          const controls = document.createElement("div");
          controls.id = "timeline";
          app.append(controls);
          let mount: any, restore: any;
          let broken = false;
          const hidden: Record<string, string> = { "weather-cloud": "visible" };
          const map = {
            getContainer: () => mapHost,
            on: () => {},
            off: () => {},
            fitBounds: () => {},
            getStyle: () => ({ layers: [{ id: "weather-cloud" }] }),
            getLayer: () => true,
            getLayoutProperty: (id: string) => hidden[id],
            setLayoutProperty: (id: string, _: string, v: string) =>
              (hidden[id] = v),
            project: ([x, y]: number[]) => {
              if (broken) throw Error();
              return { x: (x + 54) * zoom * 20, y: (48 - y) * zoom * 20 };
            },
          };
          const context: any = {
            app,
            panel: (p: any) => {
              mount = p.mount;
              return () => {};
            },
            openPanel: () => {},
            basemap: { getMap: () => map },
            controls: {
              clock: {
                state: { playing: false },
                pause: () => {},
                play: () => {},
              },
            },
          };
          let update: any;
          window.addEventListener(
            "m3:mount-clock",
            (event: any) => {
              update = event.detail.onFrame;
              event.detail.dispose = () => {};
            },
            { once: true },
          );
          extension.activate(context);
          restore = mount(host);
          const cells = [
            {
              index: 1,
              lat: 47.56,
              lon: -52.71,
              corners: [
                [-52.72, 47.55],
                [-52.7, 47.55],
                [-52.7, 47.57],
                [-52.72, 47.57],
              ],
              value: 0,
            },
            {
              index: 2,
              lat: 47.42,
              lon: -53.55,
              corners: [
                [-53.56, 47.41],
                [-53.54, 47.41],
                [-53.54, 47.43],
                [-53.56, 47.43],
              ],
              value: null,
            },
          ];
          update({
            validUtc: "2026-12-22T12:00:00Z",
            area: {
              cells,
              sites: { stjohns: 1, whitbourne: 2 },
              provenance: { synthetic: true, source: "fixture" },
            },
            loading: false,
            error: null,
          });
          const text = host.textContent;
          const suppressed =
            controls.hidden && hidden["weather-cloud"] === "none";
          broken = true;
          update({
            validUtc: "2026-12-22T12:00:00Z",
            area: {
              cells,
              sites: { stjohns: 1, whitbourne: 2 },
              provenance: { synthetic: true },
            },
            loading: false,
            error: null,
          });
          const failed = host.textContent?.includes("renderer unavailable");
          const retained = host.textContent?.includes("0% total cloud");
          restore();
          return {
            text,
            suppressed,
            failed,
            retained,
            restored: !controls.hidden && hidden["weather-cloud"] === "visible",
            distinct: color(0) !== color(null),
          };
        },
        { zoom },
      );
      expect(result.text).toContain("St. John’s: 0%");
      expect(result.text).toContain("Whitbourne: Missing");
      expect(result.suppressed).toBe(true);
      expect(result.failed).toBe(true);
      expect(result.retained).toBe(true);
      expect(result.restored).toBe(true);
      expect(result.distinct).toBe(true);
    });

for (const width of [1001, 1280]) {
  test(`provider map retry is unobstructed at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 830 });
    await page.route("**/*", (route) =>
      new URL(route.request().url()).hostname === "127.0.0.1"
        ? route.continue()
        : route.abort(),
    );
    await page.goto("/?offline=1");
    await page
      .locator('[aria-label="Explorer panel"]')
      .selectOption("m3-cloud");
    await page.waitForFunction(
      () => (window as any).basemap?.getState() === "ready",
    );
    await page.evaluate(() => (window as any).basemap.fail());
    const retry = page.locator("#retry");
    await expect(retry).toBeVisible();
    const status = await page.locator(".map-status").boundingBox();
    const tools = await page.locator(".map-tools").boundingBox();
    const panel = await page.locator("#extension-shell").boundingBox();
    expect(status!.x + status!.width).toBeLessThan(panel!.x);
    expect(status!.x + status!.width).toBeLessThan(tools!.x);
    await retry.click();
    await expect(page.locator("#app")).toHaveAttribute(
      "data-map-state",
      "ready",
    );
  });
}
