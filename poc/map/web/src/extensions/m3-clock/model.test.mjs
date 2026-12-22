import { test } from "node:test";
import assert from "node:assert/strict";
import { createClock, local } from "./model.ts";
const times = [1, 2, 3, 4].map((h) => `2027-01-10T0${h}:00:00Z`);
const provenance = {
  units: "%",
  packageId: "synthetic-clock",
  run: "2027-01-09T12:00:00Z",
  source: "HRDPS",
  synthetic: true,
  issueUtc: null,
  releaseUtc: null,
  fullReceiptUtc: "2027-01-09T13:00:00Z",
  revision: "1",
};
test("four native dates cross Newfoundland midnight", () => {
  for (const [i, t] of times.entries())
    assert.match(local(t), new RegExp(["21:30", "22:30", "23:30", "00:30"][i]));
  assert.match(local(times[0]), /2027-01-09/);
  assert.match(local(times[3]), /2027-01-10/);
});
test("missing middle lead and old response preserve final identity", async () => {
  const pending = [];
  const clock = createClock(async (url) => {
    if (url.endsWith("catalogue"))
      return {
        ok: true,
        json: async () => ({
          packages: [
            {
              provenance,
              coverage: { nativeTimes: [times[0], times[2], times[3]] },
            },
          ],
        }),
      };
    return new Promise((resolve) => pending.push({ url, resolve }));
  });
  await clock.init();
  const last = clock.select(2);
  assert.equal(clock.state.area, null);
  function finish(i) {
    const p = pending[i],
      q = new URL(p.url, "http://localhost").searchParams;
    p.resolve({
      ok: true,
      json: async () => ({
        generation: Number(q.get("generation")),
        provenance: {
          ...provenance,
          validUtc: q.get("validUtc"),
          cutoffUtc: q.get("cutoffUtc"),
        },
        cells: [],
        sites: {},
        coverage: { status: "outside" },
      }),
    });
  }
  finish(1);
  await last;
  finish(0);
  await new Promise((r) => setImmediate(r));
  assert.equal(clock.state.validUtc, times[3]);
  assert.equal(clock.state.area.provenance.validUtc, times[3]);
  assert.deepEqual(clock.times, [times[0], times[2], times[3]]);
});
test("play stops at final frame and pause stops advance", async () => {
  const clock = createClock(async (url) => {
    if (url.endsWith("catalogue"))
      return {
        ok: true,
        json: async () => ({
          packages: [{ provenance, coverage: { nativeTimes: times } }],
        }),
      };
    const q = new URL(url, "http://localhost").searchParams;
    return {
      ok: true,
      json: async () => ({
        generation: Number(q.get("generation")),
        provenance: {
          ...provenance,
          validUtc: q.get("validUtc"),
          cutoffUtc: q.get("cutoffUtc"),
        },
        cells: [],
        sites: {},
        coverage: { status: "outside" },
      }),
    };
  });
  await clock.init();
  await clock.select(2);
  clock.play();
  await new Promise((r) => setTimeout(r, 2200));
  assert.equal(clock.state.validUtc, times[3]);
  const g = clock.state.generation;
  await new Promise((r) => setTimeout(r, 1100));
  assert.equal(clock.state.generation, g);
  await clock.select(0);
  clock.play();
  clock.pause();
  await new Promise((r) => setTimeout(r, 1100));
  assert.equal(clock.state.validUtc, times[0]);
});
test("rejects changed source, revision, receipt, units and malformed cells", async () => {
  for (const patch of [
    { source: "other" },
    { synthetic: false },
    { revision: "2" },
    { fullReceiptUtc: times[0] },
    { units: "fraction" },
    { malformed: true },
  ]) {
    const clock = createClock(async (url) => {
      if (url.endsWith("catalogue"))
        return {
          ok: true,
          json: async () => ({
            packages: [{ provenance, coverage: { nativeTimes: times } }],
          }),
        };
      const q = new URL(url, "http://localhost").searchParams;
      return {
        ok: true,
        json: async () => ({
          generation: Number(q.get("generation")),
          provenance: {
            ...provenance,
            validUtc: q.get("validUtc"),
            cutoffUtc: q.get("cutoffUtc"),
            ...patch,
          },
          cells: patch.malformed ? [{ value: 999 }] : [],
          sites: {},
          coverage: { status: "available" },
        }),
      };
    });
    await clock.init();
    await clock.select(1);
    assert.equal(clock.state.loading, false);
    assert.equal(clock.state.area, null);
    assert.ok(clock.state.error);
  }
});
test("missing store and empty catalogue publish unavailable once without fake selection", async () => {
  for (const ok of [false, true]) {
    let requests = 0;
    const clock = createClock(async () => {
      requests++;
      return { ok, json: async () => ({ packages: [] }) };
    });
    const seen = [];
    clock.subscribe((s) => seen.push(s));
    await clock.init();
    assert.equal(seen.length, 0);
    assert.equal(clock.state, null);
    seen.push(clock.unavailable);
    assert.equal(seen[0].loading, false);
    assert.match(seen[0].error, /Configure M3_STORE/);
    assert.equal(seen[0].packageId, "");
    assert.equal(seen[0].validUtc, "");
    assert.equal(seen[0].area, null);
    assert.deepEqual(clock.times, []);
    await clock.init();
    await clock.select(0);
    clock.play();
    clock.pause();
    assert.equal(requests, 1);
  }
});
test("concurrent mounts share pending catalogue and completed unavailable state", async () => {
  let resolve;
  let calls = 0;
  const clock = createClock(() => {
    calls++;
    return new Promise((r) => {
      resolve = r;
    });
  });
  const first = clock.init(),
    second = clock.init();
  assert.equal(first, second);
  assert.equal(calls, 1);
  resolve({ ok: true, json: async () => ({ packages: [] }) });
  await second;
  assert.ok(clock.unavailable);
  assert.equal(clock.state, null);
});
