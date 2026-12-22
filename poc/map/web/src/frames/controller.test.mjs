import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import manifest from "./contract.json" with { type: "json" };
import { FrameController, localTime } from "./index.ts";
const bodies = Array.from({ length: 19 }, (_, i) =>
  execFileSync("python3", [
    "-c",
    `import sys; sys.path.insert(0,'poc/map/scene'); from generate import frame; sys.stdout.buffer.write(frame(${i}))`,
  ]),
);
const flush = () => new Promise((r) => setTimeout(r, 30));
class Clock {
  jobs = new Map();
  id = 0;
  set(fn, ms) {
    this.jobs.set(++this.id, { fn, ms });
    return this.id;
  }
  clear(id) {
    this.jobs.delete(id);
  }
  tick(ms) {
    for (const [id, j] of [...this.jobs]) {
      j.ms -= ms;
      if (j.ms <= 0) {
        this.jobs.delete(id);
        j.fn();
      }
    }
  }
}
function response(i, body = bodies[i], headers = {}) {
  return new Response(body, {
    headers: {
      "content-type": "application/octet-stream",
      "X-Scene-Id": manifest.scene_id,
      "X-Frame-Index": String(i),
      "X-Valid-UTC": manifest.frames[i].valid_utc,
      ...headers,
    },
  });
}
function setup(fetcher) {
  const clock = new Clock();
  const calls = [];
  const c = new FrameController(manifest, {
    clock,
    fetch: async (url, opt) => {
      const i = Number(url.split("/").at(-1));
      calls.push({ i, opt });
      return fetcher ? fetcher(i, opt) : response(i);
    },
  });
  return { c, clock, calls };
}
test("immutable planes, unknowns, local times, cutoff and bounds", async () => {
  const { c } = setup();
  for (const [i, label] of [
    [0, "Jan 9, 20:30"],
    [6, "Jan 9, 22:00"],
    [14, "Jan 10, 00:00"],
    [18, "Jan 10, 01:00"],
  ]) {
    c.seek(i);
    await flush();
    assert.equal(c.state.status, "ready");
    assert.equal(localTime(c.state.displayed), label);
    assert.equal(c.state.displayed.decisionTime, manifest.decision_utc);
    assert.equal(c.state.displayed.cloud[2], 255);
    assert.equal(c.state.displayed.fog[2], 0);
    assert.throws(() => (c.state.displayed.cloud[0] = 0));
  }
  c.step(1);
  assert.equal(c.state.requestedIndex, 18);
  c.seek(0);
  c.step(-1);
  assert.equal(c.state.requestedIndex, 0);
  c.dispose();
});
test("late success and late failure cannot replace frame 6", async () => {
  for (const fail of [false, true]) {
    let resolve, reject;
    const { c } = setup((i) =>
      i === 5
        ? new Promise((a, b) => {
            resolve = a;
            reject = b;
          })
        : response(i),
    );
    c.seek(5);
    c.seek(6);
    await flush();
    if (fail) reject(Error("late"));
    else resolve(response(5));
    await flush();
    assert.equal(c.state.displayed.index, 6);
    c.dispose();
  }
});
test("malformed manifest and foreign URLs rejected before fetch", () => {
  let requests = 0;
  for (const mutation of [
    (m) => (m.frames[0].url = "https://foreign.invalid/0"),
    (m) => m.frames.pop(),
    (m) => (m.schema_version = 2),
    (m) => (m.grid.width = 1),
  ]) {
    const m = structuredClone(manifest);
    mutation(m);
    assert.throws(
      () =>
        new FrameController(m, {
          fetch: () => {
            requests++;
          },
        }),
    );
  }
  assert.equal(requests, 0);
});
test("headers length range digest and missing response fail closed", async () => {
  for (const make of [
    (i) => response(i, bodies[i], { "X-Valid-UTC": "wrong" }),
    (i) => response(i, new Uint8Array(1)),
    (i) => {
      const b = Buffer.from(bodies[i]);
      b[65536] = 2;
      return response(i, b);
    },
    (i) => {
      const b = Buffer.from(bodies[i]);
      b[10] = b[10] === 0 ? 1 : 0;
      return response(i, b);
    },
    () => new Response("", { status: 404 }),
  ]) {
    const { c } = setup(make);
    c.seek(6);
    await flush();
    assert.equal(c.state.status, "data-error");
    assert.equal(c.state.displayed, null);
    c.dispose();
  }
});
test("load timeout retry same index and scene reset invalidate late work", async () => {
  let resolve;
  let first = true;
  const { c, clock } = setup((i) =>
    first ? ((first = false), new Promise((r) => (resolve = r))) : response(i),
  );
  c.seek(6);
  clock.tick(10000);
  assert.equal(c.state.status, "data-error");
  c.retry();
  await flush();
  assert.equal(c.state.status, "ready");
  resolve(response(6));
  await flush();
  assert.equal(c.state.status, "ready");
  c.setScene(manifest);
  assert.equal(c.cachedIndices.length, 0);
  await flush();
  assert.equal(c.state.displayed.index, 6);
  c.dispose();
});
test("render timeout keeps text; late ack cannot reveal; outage is text only", async () => {
  let complete;
  let reveals = 0;
  const { c, clock } = setup();
  c.setRenderer({
    instance: {},
    hide() {},
    prepare(f, t) {
      return new Promise((r) => (complete = () => r(t)));
    },
    reveal() {
      reveals++;
    },
  });
  await flush();
  assert.equal(c.state.status, "rendering");
  clock.tick(10000);
  assert.equal(c.state.status, "render-error");
  assert.equal(c.state.displayed.index, 6);
  complete();
  await flush();
  assert.equal(reveals, 0);
  c.setRenderer(null);
  await flush();
  assert.equal(c.state.status, "ready");
  c.dispose();
});
test("cache adjacency bounds dedup playback prefetch errors disposal", async () => {
  const { c, clock, calls } = setup((i) =>
    i === 5 ? Promise.reject(Error("prefetch")) : response(i),
  );
  c.seek(6);
  c.seek(6);
  await flush();
  assert.equal(calls.filter((x) => x.i === 6).length, 1);
  assert.equal(c.state.status, "ready");
  assert.ok(c.cachedIndices.length <= 3);
  assert.ok(calls.every((x) => [5, 6, 7].includes(x.i)));
  c.play();
  clock.tick(999);
  assert.equal(c.state.requestedIndex, 6);
  clock.tick(1);
  await flush();
  assert.equal(c.state.requestedIndex, 7);
  for (let i = 8; i <= 18; i++) {
    clock.tick(1000);
    await flush();
    assert.ok(c.cachedIndices.length <= 3);
  }
  assert.equal(c.state.playing, false);
  c.dispose();
  assert.equal(c.cachedIndices.length, 0);
  assert.equal(c.state.status, "disposed");
  const n = calls.length;
  c.seek(3);
  assert.equal(calls.length, n);
});
