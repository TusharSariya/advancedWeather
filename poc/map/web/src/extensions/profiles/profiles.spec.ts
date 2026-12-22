import { test, expect } from "@playwright/test";
import { loadProfile, linePath, localTime, utcForFrame } from "./model";
import { FieldsClient, specs, type Field } from "../fields/client";
const selection = {
  scene: "newfoundland-evening-v1",
  scenario: "coastal-band-01",
  source: "v1",
  site: "st-johns",
  target: null,
  cutoff: "2027-01-10T00:00:00Z",
  validUTC: utcForFrame(6),
  frameStatus: "ready",
  generation: 0,
};
test("production API evidence, gaps, unsupported and replay", async () => {
  test.setTimeout(120000);
  const client = new FieldsClient(
    "http://127.0.0.1:49272/api/extensions/v1/fields",
  );
  const signal = new AbortController().signal;
  const d = await loadProfile(selection, signal, client);
  expect(d!.series).toHaveLength(19);
  expect(d!.series[6]!.values.cloud_total).toBe(80);
  expect(d!.series[6]!.values.fog).toBe(1);
  for (const p of [...d!.series, ...d!.levels.map((l) => l.point)])
    for (const field of Object.keys(specs) as Field[]) {
      const raster = await client.raster("A", p!.frame, field, p!.level_m_agl);
      const i = 198 * 256 + 234;
      const actual = p!.values[field];
      if (raster.validity[i]) expect(actual).toBeCloseTo(raster.values[i], 4);
      else expect(actual).toBeNull();
    }
  const west = await loadProfile(
    { ...selection, site: "whitbourne" },
    signal,
    client,
  );
  expect(west!.series[6]!.values.cloud_total).toBe(20);
  expect(west!.series[6]!.values.fog).toBe(0);
  const original = client.point.bind(client);
  client.point = async (s, f, c, r, l, abort) => {
    if (f === 7 || l === 500) throw Error("removed");
    return original(s, f, c, r, l, abort);
  };
  const gaps = await loadProfile(selection, signal, client);
  expect(gaps!.series[7]).toBeNull();
  expect(gaps!.levels[1].point).toBeNull();
  expect(
    linePath(
      [1, null, 3],
      (i) => i,
      (v) => v,
    ),
  ).toBe("M0,1  M2,3");
  expect(
    await loadProfile({ ...selection, site: "unsupported" }, signal, client),
  ).toBeNull();
  expect(
    await loadProfile({ ...selection, source: "retained-m1" }, signal, client),
  ).toBeNull();
  expect(localTime(utcForFrame(14))).toContain("Jan 10");
});
for (const width of [320, 375, 1280])
  test(`real offline UI ${width}`, async ({ page }) => {
    await page.route("**/*", (r) =>
      new URL(r.request().url()).hostname === "127.0.0.1"
        ? r.continue()
        : r.abort(),
    );
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?offline=1");
    await page
      .getByRole("combobox", { name: "Explorer panel" })
      .selectOption("profiles");
    await page
      .getByLabel("Profile site", { exact: true })
      .selectOption("st-johns");
    await expect(page.locator(".profiles [role=status]")).toHaveText(
      "Simulated profile ready.",
    );
    await expect(page.locator('.profiles tr[data-frame="6"]')).toHaveAttribute(
      "aria-current",
      "true",
    );
    await page.locator('.profiles tr[data-frame="7"] button').focus();
    await page.keyboard.press("Enter");
    await expect(page.locator('.profiles tr[data-frame="7"]')).toHaveAttribute(
      "aria-current",
      "true",
    );
    await expect(page.locator("#seek")).toHaveValue("7");
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.route("**/fields/point/A/7?**", (r) =>
      r.fulfill({ status: 404, body: "missing" }),
    );
    await page.route("**/fields/point/**?*level=500", (r) =>
      r.fulfill({ status: 404, body: "missing" }),
    );
    await page
      .getByLabel("Profile site", { exact: true })
      .selectOption("whitbourne");
    await expect(page.locator('.profiles tr[data-frame="7"]')).toContainText(
      "Unavailable",
    );
    await page.getByLabel("Profile site", { exact: true }).selectOption("");
    await expect(page.locator(".profiles table")).toHaveCount(0);
  });
