import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
const bytes = Array.from(
  execFileSync("python3", [
    "-c",
    "import sys;sys.path.insert(0,'../scene');from generate import frame;sys.stdout.buffer.write(frame(6))",
  ]),
);
test("offline registration and stale reveal", async ({ page }) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  await page.goto("/src/weather/harness.html");
  await page.waitForFunction(() => Boolean(window.harness));
  const result = await page.evaluate(async (bytes) => {
    const { map, WeatherRenderer, sample, cellCentre, raster } = window.harness;
    const frame = {
      scene: "test",
      index: 6,
      validTime: "2027-01-10T01:30:00Z",
      decisionTime: "2027-01-10T00:00:00Z",
      cloud: bytes.slice(0, 65536),
      fog: bytes.slice(65536),
    };
    const renderer = new WeatherRenderer(map);
    const ticket = { scene: "test", index: 6, generation: 1, map };
    await renderer.prepare(frame, ticket);
    renderer.reveal(ticket);
    renderer.setLayer("fog", false, 1);
    const pixels = [];
    for (const zoom of [6, 10]) {
      map.jumpTo({ center: cellCentre(234, 198), zoom });
      await new Promise((resolve) => map.once("idle", resolve));
      const gl = map.getCanvas().getContext("webgl2");
      const pixel = new Uint8Array(4);
      gl.readPixels(500, 350, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
      pixels.push(Array.from(pixel));
    }
    const registration = [];
    for (const [column, row] of [
      [234, 198],
      [209, 204],
    ]) {
      const centre = cellCentre(column, row);
      const boundary = -60.5 + (column * 8.5) / 256;
      map.jumpTo({ center: [boundary, centre[1]], zoom: 14 });
      await new Promise((resolve) => map.once("idle", resolve));
      for (const dx of [-10, 10]) {
        const pixel = new Uint8Array(4);
        map
          .getCanvas()
          .getContext("webgl2")
          .readPixels(500 + dx, 350, 1, 1, 6408, 5121, pixel);
        const expected =
          (frame.cloud[row * 256 + column + (dx < 0 ? -1 : 0)] / 100) * 215;
        registration.push(Math.abs(pixel[0] - expected) < 3);
      }
    }
    const merc = (lat) =>
      Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
    const latitudeAt = (row) =>
      ((2 *
        Math.atan(
          Math.exp(merc(51.85) - (row / 256) * (merc(51.85) - merc(46.25))),
        ) -
        Math.PI / 2) *
        180) /
      Math.PI;
    for (const [column, row] of [
      [234, 198],
      [209, 204],
    ]) {
      map.jumpTo({
        center: [cellCentre(column, row)[0], latitudeAt(row)],
        zoom: 14,
      });
      await new Promise((resolve) => map.once("idle", resolve));
      for (const dy of [-10, 10]) {
        const pixel = new Uint8Array(4);
        map
          .getCanvas()
          .getContext("webgl2")
          .readPixels(500, 350 + dy, 1, 1, 6408, 5121, pixel);
        const expected =
          (frame.cloud[(row + (dy > 0 ? -1 : 0)) * 256 + column] / 100) * 215;
        registration.push(Math.abs(pixel[0] - expected) < 3);
      }
    }
    const probes = [
      [-56.25033203125, 50.15704466654913, 127, 80],
      [-56.24966796875, 50.15704466654913, 128, 80],
      [-57.8271484375, 49.1292035194369, 80, 127],
      [-57.8271484375, 49.128766077468796, 80, 128],
    ];
    for (const [lon, lat, column, row] of probes) {
      const reading = sample(frame, lon, lat);
      registration.push(reading.column === column && reading.row === row);
      map.jumpTo({ center: [lon, lat], zoom: 16 });
      await new Promise((resolve) => map.once("idle", resolve));
      const pixel = new Uint8Array(4);
      map
        .getCanvas()
        .getContext("webgl2")
        .readPixels(500, 350, 1, 1, 6408, 5121, pixel);
      registration.push(
        Math.abs(pixel[0] - (frame.cloud[row * 256 + column] / 100) * 215) < 3,
      );
    }
    map.jumpTo({ center: cellCentre(234, 198), zoom: 10 });
    await new Promise((resolve) => map.once("idle", resolve));
    const visibility = [];
    for (const [cloud, fog, opacity] of [
      [true, false, 1],
      [false, true, 1],
      [true, true, 1],
      [false, false, 1],
      [true, true, 0],
    ]) {
      renderer.setLayer("cloud", cloud, opacity);
      renderer.setLayer("fog", fog, opacity);
      await new Promise((resolve) => map.once("idle", resolve));
      const pixel = new Uint8Array(4);
      map
        .getCanvas()
        .getContext("webgl2")
        .readPixels(500, 350, 1, 1, 6408, 5121, pixel);
      visibility.push(Array.from(pixel));
    }
    renderer.setLayer("cloud", true, 1);
    renderer.setLayer("fog", false, 1);
    const next = { ...frame, index: 7, cloud: Array(65536).fill(0) };
    const nextTicket = { ...ticket, index: 7, generation: 2 };
    await renderer.prepare(next, nextTicket);
    renderer.reveal(nextTicket);
    await new Promise((resolve) => map.once("idle", resolve));
    const refreshed = new Uint8Array(4);
    map
      .getCanvas()
      .getContext("webgl2")
      .readPixels(500, 350, 1, 1, 6408, 5121, refreshed);
    const boundaries = [];
    for (const [c, r] of [
      [234, 198],
      [209, 204],
      [0, 0],
    ]) {
      const centre = cellCentre(c, r);
      boundaries.push(
        sample(frame, ...centre).column === c &&
          sample(frame, ...centre).row === r,
      );
    }
    const edge = -60.5 + (234 * 8.5) / 256;
    boundaries.push(
      sample(frame, edge - 1e-8, cellCentre(234, 198)[1]).column === 233,
      sample(frame, edge + 1e-8, cellCentre(234, 198)[1]).column === 234,
    );
    const readings = [
      [234, 198],
      [209, 204],
      [0, 0],
      [2, 0],
      [3, 0],
    ].map(([c, r]) => sample(frame, ...cellCentre(c, r)));
    const edges = [
      [-60.5, 51.85],
      [-52, 50],
      [-55, 46.25],
      [-60.5001, 50],
    ].map(([x, y]) => sample(frame, x, y).state);
    const pending = renderer.prepare(frame, ticket);
    renderer.hide();
    let stale = false;
    try {
      await pending;
    } catch {
      stale = true;
    }
    return {
      registration,
      pixels,
      readings,
      edges,
      stale,
      visibility,
      refreshed: Array.from(refreshed),
      boundaries,
    };
  }, bytes);
  expect(result.readings.map((r) => [r.column, r.row, r.cloud, r.fog])).toEqual(
    [
      [234, 198, 80, true],
      [209, 204, 20, false],
      [0, 0, 100, true],
      [2, 0, null, false],
      [3, 0, 0, null],
    ],
  );
  expect(result.edges).toEqual([
    "inside",
    "outside-coverage",
    "outside-coverage",
    "outside-coverage",
  ]);
  expect(result.registration.every(Boolean)).toBe(true);
  expect(result.refreshed).toEqual([0, 0, 0, 255]);
  expect(result.visibility[3]).toEqual([0, 0, 0, 255]);
  expect(result.visibility[4]).toEqual([0, 0, 0, 255]);
  expect(result.boundaries.every(Boolean)).toBe(true);
  expect(result.stale).toBe(true);
  for (const pixel of result.pixels) {
    expect(pixel[0]).toBeGreaterThan(150);
    expect(pixel[2]).toBeGreaterThan(pixel[0]);
  }
});

test("controller outage, timeout, retry, selection and style replacement", async ({
  page,
}) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort(),
  );
  const frames = Object.fromEntries(
    [5, 6, 7, 8].map((index) => [
      index,
      Array.from(
        execFileSync("python3", [
          "-c",
          `import sys;sys.path.insert(0,'../scene');from generate import frame;sys.stdout.buffer.write(frame(${index}))`,
        ]),
      ),
    ]),
  );
  await page.goto("/src/weather/harness.html");
  await page.waitForFunction(() => Boolean(window.harness));
  const result = await page.evaluate(async (frames) => {
    const {
      map,
      WeatherRenderer,
      WeatherSelection,
      FrameController,
      contract,
      cellCentre,
    } = window.harness;
    const wait = async (predicate) => {
      for (let i = 0; i < 400; i++) {
        if (predicate()) return;
        await new Promise((r) => setTimeout(r, 5));
      }
      throw Error("State deadline");
    };
    const fetcher = async (url) => {
      const index = Number(url.split("/").pop());
      return new Response(new Uint8Array(frames[index] ?? []), {
        headers: {
          "content-type": "application/octet-stream",
          "X-Scene-Id": contract.scene_id,
          "X-Frame-Index": String(index),
          "X-Valid-UTC": contract.frames[index].valid_utc,
        },
      });
    };
    const controller = new FrameController(contract, {
      fetch: fetcher,
      deadlineMs: 300,
    });
    const selection = new WeatherSelection();
    selection.select(-52.71, 47.56);
    let renderer = new WeatherRenderer(map);
    controller.setRenderer(renderer);
    await wait(() => controller.state.status === "ready");
    const first = selection.read(controller.state.displayed);
    let release;
    const delayed = {
      instance: map,
      hide: () => renderer.hide(),
      prepare: async (frame, ticket) => {
        await renderer.prepare(frame, ticket);
        await new Promise((r) => (release = r));
        return ticket;
      },
      reveal: (ticket) => renderer.reveal(ticket),
    };
    controller.setRenderer(delayed);
    await wait(() => Boolean(release));
    selection.select(-53.55, 47.42);
    controller.seek(7);
    await wait(() => controller.state.status === "rendering");
    controller.setRenderer(null); // basemap outage cancels the pending frame
    release();
    await wait(() => controller.state.status === "ready");
    const hidden =
      map.getLayoutProperty("weather-cloud", "visibility") === "none";
    const selected = selection.read(controller.state.displayed);
    renderer.dispose();
    const style = {
      version: 8,
      sources: {},
      layers: [
        {
          id: "background",
          type: "background",
          paint: { "background-color": "#000000" },
        },
      ],
    };
    const loaded = new Promise((r) => map.once("style.load", r));
    map.setStyle(style, { diff: false });
    await loaded;
    renderer = new WeatherRenderer(map);
    controller.setRenderer(renderer);
    await wait(
      () =>
        controller.state.status === "ready" && controller.state.weatherVisible,
    );
    const restored = controller.state.displayed.index === 7;
    const originalPrepare = renderer.prepare.bind(renderer);
    let late;
    renderer.prepare = async (frame, ticket) => {
      await originalPrepare(frame, ticket);
      await new Promise((r) => (late = r));
      return ticket;
    };
    controller.seek(6);
    await wait(() => controller.state.status === "render-error");
    const timeoutHidden =
      map.getLayoutProperty("weather-cloud", "visibility") === "none";
    late();
    renderer.prepare = originalPrepare;
    controller.retry();
    await wait(() => controller.state.status === "ready");
    const retry =
      controller.state.displayed.index === 6 && controller.state.weatherVisible;
    // A local sprite needs no fonts, glyph server or external geography.
    const sprite = new Uint8Array(16 * 16 * 4);
    for (let i = 0; i < sprite.length; i += 4) sprite.set([0, 255, 0, 255], i);
    map.addImage("test-label", { width: 16, height: 16, data: sprite });
    map.addSource("annotation", {
      type: "geojson",
      data: {
        type: "Feature",
        properties: {},
        geometry: { type: "Point", coordinates: cellCentre(234, 198) },
      },
    });
    map.addLayer({
      id: "test-label",
      type: "symbol",
      source: "annotation",
      layout: { "icon-image": "test-label", "icon-allow-overlap": true },
    });
    controller.setRenderer(null);
    renderer.dispose();
    renderer = new WeatherRenderer(map, "test-label");
    controller.setRenderer(renderer);
    await wait(() => controller.state.status === "ready");
    map.jumpTo({ center: cellCentre(234, 198), zoom: 10 });
    await new Promise((r) => map.once("idle", r));
    const pixel = new Uint8Array(4);
    map
      .getCanvas()
      .getContext("webgl2")
      .readPixels(500, 350, 1, 1, 6408, 5121, pixel);
    const order = map.getStyle().layers.map((l) => l.id);
    controller.dispose();
    renderer.dispose();
    return {
      first,
      selected,
      hidden,
      restored,
      timeoutHidden,
      retry,
      pixel: Array.from(pixel),
      order,
    };
  }, frames);
  expect(result.first.cloud).toBe(80);
  expect(result.selected.column).toBe(209);
  expect(result.selected.row).toBe(204);
  expect(
    result.hidden && result.restored && result.timeoutHidden && result.retry,
  ).toBe(true);
  expect(result.pixel).toEqual([0, 255, 0, 255]);
  expect(result.order.indexOf("weather-cloud")).toBeLessThan(
    result.order.indexOf("test-label"),
  );
  expect(result.order.indexOf("weather-fog")).toBeLessThan(
    result.order.indexOf("test-label"),
  );
});
