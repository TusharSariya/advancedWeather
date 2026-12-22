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
