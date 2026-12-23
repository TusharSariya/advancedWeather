import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync} from "node:fs";
import test from "node:test";
import {findTimedPaths} from "./timed_paths.mjs";

const workspace = process.env.AW_OSRM_WORKSPACE;
const referenceDir = new URL("../../../../docs/experiments/m5/693-acquisition/738-routing/", import.meta.url);
const reference = JSON.parse(readFileSync(new URL("reference.json", referenceDir), "utf8"));

const queries = `
import hashlib
import json
from pathlib import Path
import sys
from unittest import mock

from routing import MANIFEST, read_responses, pair_path, summarize, verify_graph

graph = Path(sys.argv[1]).resolve(strict=True) / "graph"
verify_graph(graph)

def with_steps(service, points, options):
    return pair_path(service, points, options.replace("steps=false", "steps=true"))

with mock.patch("routing.pair_path", with_steps):
    table, *routes = read_responses(graph)
public = summarize(table, *routes)
steps = []
for reply in routes:
    route, = reply["routes"]
    leg, = route["legs"]
    steps.append([{"mode": step["mode"], "duration": step["duration"],
                   "distance": step["distance"], "maneuver": step["maneuver"]["type"]}
                  for step in leg["steps"]])
print(json.dumps({"public": public, "steps": steps,
                  "manifestSha256": hashlib.sha256((graph / MANIFEST).read_bytes()).hexdigest()}))
`;

function projection(steps, origin, destination, prefix) {
    const {maneuver, duration, distance} = steps.at(-1);
    assert.deepEqual([maneuver, duration, distance], ["arrive", 0, 0]);
    const driving = steps.slice(0, -1);
    const vertices = [origin, ...driving.slice(1).map((_, i) => `${prefix}-${i + 1}`), destination];
    const edges = driving.map((step, i) => {
        assert.equal(step.mode, "driving");
        assert.ok(Number.isFinite(step.duration) && step.duration > 0);
        assert.ok(Number.isFinite(step.distance) && step.distance >= 0);
        return {id: `${prefix}-${i + 1}`, from: vertices[i], to: vertices[i + 1],
            kind: "road", durationMs: Math.round(step.duration * 1000)};
    });
    const distanceTenths = driving.reduce((sum, step) => sum + Math.round(step.distance * 10), 0);
    return {vertices, edges, distanceM: distanceTenths / 10};
}

test("replay both public legs from verified OSRM driving steps", {skip: !workspace}, t => {
    const output = execFileSync("python3", ["-B", "-c", queries, workspace], {cwd: referenceDir, encoding: "utf8"});
    const {public: summary, steps, manifestSha256} = JSON.parse(output);
    assert.deepEqual(summary, reference);
    const [outbound, back] = steps.map((legSteps, i) =>
        projection(legSteps, summary.legs[i].origin, summary.legs[i].destination, i === 0 ? "out" : "back"));
    const graph = {
        version: `osrm6-mld:${summary.source_edition}:${manifestSha256}`,
        evidenceMode: "static_model",
        vertices: [...new Set([...outbound.vertices, ...back.vertices])],
        edges: [...outbound.edges, ...back.edges],
    };
    const result = findTimedPaths(graph, {
        decisionAt: "2026-12-23T04:00:00Z",
        outbound: {from: "St. John's", to: "Whitbourne",
            departAt: "2026-12-23T04:10:00Z", latestArrivalAt: "2026-12-23T06:00:00Z"},
        return: {from: "Whitbourne", to: "St. John's",
            departAt: "2026-12-23T07:00:00Z", latestArrivalAt: "2026-12-23T09:00:00Z"},
    });
    for (const [i, replay] of [result.outbound, result.return].entries()) {
        const {origin, destination, route_duration_s, table_duration_s, table_distance_m} = summary.legs[i];
        const [route] = replay.routes;
        const projected = [outbound, back][i];
        assert.equal(replay.routes.length, 1);
        assert.equal(replay.status, "modeled");
        assert.equal(route.steps.length, projected.edges.length);
        assert.equal(route.drivingMs / 1000, route_duration_s);
        assert.equal(route.elapsedMs / 1000, table_duration_s);
        assert.ok(Math.abs(projected.distanceM - table_distance_m) <= 0.1 * projected.edges.length);
        t.diagnostic(`${origin} → ${destination}: ${route.steps.length} steps, ${route.drivingMs / 1000} s driving, ${route.elapsedMs / 1000} s elapsed, ${projected.distanceM} m, ${route.arrivedAt}`);
    }
    t.diagnostic(result.graphVersion);
});
