import {planRecheckRoutes} from "./recheck_routes.mjs";
import {chooseRecheckAction, evaluateRecheckPolicy, recheckAlternatives} from "./recheck_policy.mjs";

const local = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const time = value => value == null ? "Unknown" : local.format(new Date(value));
const townNames = {stjohns: "St. John’s", whitbourne: "Whitbourne"};
const branch = id => id === "fixture-a" ? "A" : "B";
const costPerHour = 0.12;
const table = {
    feed: "branch-cloud", previousSnapshot: "cloud-initial",
    bySnapshot: {"cloud-revision": "LH"},
    actions: {LH: "fixture-b", stale: "abort", absent: "abort", uninformative: "fixture-a"},
};

function routeInput(fixture, template, departure) {
    // The route fixture uses the same local clocks one calendar day earlier.
    const offset = Date.parse(departure) - Date.parse(fixture.decisionAt);
    const data = JSON.parse(JSON.stringify(fixture), (_, value) =>
        typeof value === "string" && /^\d{4}-\d{2}-\d{2}T.*Z$/.test(value)
            ? new Date(Date.parse(value) + offset).toISOString() : value);
    const {stop, branches, sitePhases, graph, evidence} = data;
    const access = (candidateId, roadEndpoint, exit) => {
        const components = Object.fromEntries(Object.keys(template.components)
            .map(key => [key, `${candidateId}-${key}`]));
        Object.assign(components, {roadEndpoint, exit});
        return {...template, candidateId, components, records: template.records.map(record => ({
            ...record, ...evidence, candidateId, segmentId: components[record.component],
            ...(record.component === "gate" ? {permittedFrom: evidence.validFrom,
                permittedThrough: evidence.validThrough} : {}),
        }))};
    };
    for (const edge of graph.edges) {
        edge.evidence = {...evidence, id: `status-${edge.id}`, closures: []};
    }
    stop.access = access(stop.id, stop.node, stop.node);
    data.branches = branches.map(({id, outboundNode, exitNode, onwardEdges, returnEdges}) => ({
        site: {...sitePhases, id, access: access(id, outboundNode, exitNode)}, onwardEdges, returnEdges,
    }));
    return data;
}

/** Build one offline comparison without granting a weight to any replay history. */
export function buildRecheckComparison(data) {
    const {departure, cases} = data.histories;
    const input = routeInput(data.routes, data.access, departure.cutoff);
    const homeAt = new Date(cases.late.homeHistory.cutoff).toISOString();
    input.fixedDepartures.push(homeAt);
    input.fixedDepartures.sort();
    const routes = planRecheckRoutes(input);
    const projected = recheckAlternatives(routes);
    const stop = routes.adaptive.firstRecheck;
    const plans = new Map([
        ["home", {name: "Stay home", readyAt: routes.gap.startAt, drivingMs: 0,
            observing: {durationMs: Date.parse(routes.gap.endAt) - Date.parse(routes.gap.startAt)}}],
    ]);
    for (const row of routes.fixedDepartures) {
        for (const action of row.actions) {
            const id = `direct:${row.departAt}:${action.branchId}`;
            const mode = Date.parse(row.departAt) === Date.parse(routes.decisionAt) ? "Leave now" : "Fixed delay";
            plans.set(id, {...action, name: `${mode} · Branch ${branch(action.branchId)}`, departAt: row.departAt});
        }
    }
    for (const action of stop.actions) {
        plans.set(action.branchId, {...action, name: `Recheck · Continue to ${branch(action.branchId)}`});
    }
    plans.set("abort", {...stop.support.abort, name: "Recheck · Return home"});
    const limits = {eventStartUtc: routes.gap.startAt, eventEndUtc: routes.gap.endAt,
        returnDeadlineUtc: routes.returnBy, minimumContinuousSeconds: routes.minimumMs / 1000};
    // The only home-recheck clock is 21:05. Both direct branches then miss
    // the window, so the contingent plan stays home under every history.
    const homeAtRecheck = routes.fixedDepartures.find(row => row.departAt === stop.at);
    if (!homeAtRecheck || homeAtRecheck.actions.some(action => action.status === "feasible")) {
        throw new Error("The home fallback requires the fixed fixture's missed window");
    }
    const homeRecheck = {id: "wait-home", group: "original",
        waitSeconds: (Date.parse(stop.at) - Date.parse(routes.decisionAt)) / 1000,
        evidence: {access: "verified_open", outboundDriveSeconds: 0, returnDriveSeconds: 0,
            readyUtc: limits.eventStartUtc, observingEndUtc: limits.eventEndUtc, returnUtc: limits.eventEndUtc}};
    plans.set(homeRecheck.id, {...plans.get("home"), name: "Wait at home · Recheck then stay"});
    projected.alternatives.push(homeRecheck);
    const homeWaitSeconds = (Date.parse(homeAt) - Date.parse(routes.decisionAt)) / 1000;
    const homeFallback = {...homeRecheck, id: "abort", group: "stop", waitSeconds: homeWaitSeconds};
    const homeChoices = routes.fixedDepartures.find(row => row.departAt === homeAt).actions.map(action => {
        const planId = `direct:${homeAt}:${action.branchId}`;
        return {...projected.alternatives.find(row => row.id === planId),
            id: action.branchId, planId, group: "stop"};
    });
    const earlyPlans = new Map();
    const paired = Object.entries(cases).map(([id, record]) => {
        const choice = chooseRecheckAction({history: record.homeHistory, at: homeAt,
            alternatives: [...homeChoices, homeFallback], table, maxOutboundDriveSeconds: 5400});
        const selected = homeChoices.find(row => row.id === choice.actionId);
        const sourceId = selected?.planId ?? "home";
        const plan = plans.get(sourceId);
        earlyPlans.set(id, {...plan, name: `Home recheck at ${time(homeAt)} · ${selected
            ? `Leave for Branch ${branch(selected.id)}` : "Stay home"}`, sourceId, signal: choice.signal});
        const earlyHome = {...(selected ?? homeFallback), id: "early-home", group: "original"};
        const outcomes = Object.fromEntries([...plans].map(([actionId, action]) => {
            // Outcome assumptions are independent of whether a packet was eligible.
            const visible = id === "expired" ? "unknown" : "pass";
            const status = actionId === "abort" ? "fail" : visible;
            const capacity = action.observing?.durationMs ?? action.gapCapacityMs;
            const bounds = status === "fail" || (capacity != null && capacity < routes.minimumMs)
                ? [0, 0] : status === "unknown" || capacity == null ? [0, 1] : [1, 1];
            const sharedQualityId = actionId === "wait-home" ? "home" : actionId;
            return [actionId, {qualityScoreBounds: bounds, sharedQualityId, intervals: [
                {startUtc: routes.gap.startAt, endUtc: routes.gap.endAt, status},
            ]}];
        }));
        outcomes[earlyHome.id] = outcomes[sourceId];
        return {...projected, alternatives: [...projected.alternatives, earlyHome],
            id, memberId: "fixture-evening", history: record.history, outcomes};
    });
    const result = evaluateRecheckPolicy({cases: paired, table, limits, decisionUtc: routes.decisionAt,
        preferences: {maxOutboundDriveSeconds: 5400, hourlyEffort: costPerHour, hourlyWait: costPerHour,
            goalMinutes: routes.minimumMs / 60000, strictness: 0, delayWeight: 0, regretWeight: 0}, weightBasis: null});
    return {routes, plans, result, stop, cases, departure, earlyPlans, homeAt};
}

const escape = value => String(value).replace(/[&<>"']/g, char =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[char]);
const bounds = (range, digits = 2) => {
    if (!range || !range.every(Number.isFinite)) return "Unavailable";
    const [low, high] = range.map(value => Number(value.toFixed(digits)).toFixed(digits));
    return low === high ? low : `${low} to ${high}`;
};
const reasons = codes => codes.map(code => escape(code.replaceAll("_", " ").toLowerCase())).join(", ");

function historyView(history) {
    return `<h4>${time(history.cutoff)} decision history</h4>
        <p>Arrival ${time(history.arrival)} · Setup complete ${time(history.setup)} · End ${time(history.end)}</p><ul>${history.support.map(item => {
        const {snapshot} = item;
        const evidence = snapshot
            ? `${escape(snapshot.snapshot_id)}. Complete receipt ${time(snapshot.complete_receipt)}.
               Arrival ${item.arrival ? "covered" : "unsupported"}, setup ${item.setup ? "covered" : "unsupported"},
               interval ${item.continuous ? "covered" : "unsupported"}.`
            : "No eligible snapshot.";
        return `<li><b>${escape(item.feed)}</b> · ${evidence} ${reasons(item.reasons)}</li>`;
    }).join("")}</ul>`;
}

function planCard(plan, row, id) {
    const known = row?.eligibility === "eligible";
    const capacity = plan.observing?.durationMs ?? plan.gapCapacityMs;
    const usable = id === "abort" ? "0" : known
        ? bounds([row.continuity.lowerSeconds / 60, row.continuity.upperSeconds / 60], 0) : "Unavailable";
    const price = known
        ? bounds(row.driveHoursBounds.map(hours => hours * costPerHour + row.waitCost)) : "Unavailable";
    const routeReason = reasons(plan.reasons ?? row?.routeReasons ?? []);
    return `<section class="trip-preference-card" data-plan="${escape(id)}">
        <h4>${escape(plan.name)}</h4>
        <p>${id === "home" ? "Ready" : plan.departAt ? `Depart ${time(plan.departAt)} · Ready` :
            id === "abort" ? "Leave stop" : "Ready"} ${time(id === "abort" ? plan.departAt : plan.readyAt)}
            ${plan.homeArrivalAt ? ` · Home ${time(plan.homeArrivalAt)}` : ""}</p>
        <p>${plan.drivingMs != null ? `${plan.drivingMs / 60000} driving min · ` : ""}
            ${capacity != null ? `${capacity / 60000} scheduled min · ` : ""}
            ${usable} usable min</p>
        <p>${known ? `Outcome ${row.observation} · Wait ${row.waitSeconds / 60} min · Cost ${price} · Net score ${bounds(row.netBounds)}` :
            `${escape(row?.eligibility ?? "unresolved")}${routeReason ? ` · ${routeReason}` : ""}`}</p>
        <small>${escape(id)}</small>
    </section>`;
}

function retainedView(cloud) {
    const header = "<h3>Retained HRDPS total cloud</h3>";
    const valid = "<p>December 22, 2026 at 21:30 NST · December 23, 01:00 UTC</p>";
    if (cloud.status !== "available" || (cloud.expiresUtc && Date.parse(cloud.expiresUtc) <= Date.now())) {
        return `${header}${valid}<p>Cloud unavailable. Visibility unknown. ${escape(cloud.reason ?? "Retention expired")}</p>`;
    }
    return `${header}${valid}
        <p>Data source: ${escape(cloud.attribution)} · ${escape(cloud.source)} ${escape(cloud.member)}</p>
        <ul>${Object.entries(cloud.samples).map(([site, cell]) => `<li data-hrdps-site="${site}">
            <b>${townNames[site]}</b> · ${cell.masked ? `Unavailable (${reasons([cell.reason])})`
                : `${cell.value.toFixed(3)}${escape(cloud.units)}`}
            · Native cell ${cell.index} · ${cell.lat.toFixed(6)}°, ${cell.lon.toFixed(6)}°
            · Mask ${cell.masked ? "set" : "clear"}</li>`).join("")}</ul>
        <p>Visibility unknown from total cloud alone.</p>
        <details><summary>Retained source record</summary>
            <p>Run ${escape(cloud.run)} · Revision ${escape(cloud.revision)} · Grid ${escape(cloud.grid)}</p>
            <p>Issue ${escape(cloud.issueUtc ?? "unknown")} · Release ${escape(cloud.releaseUtc ?? "unknown")} · Complete receipt ${escape(cloud.fullReceiptUtc)}
                · Eligible at ${escape(cloud.cutoffUtc)} · Retention ${escape(cloud.expiresUtc ?? "expiry unspecified")}</p>
            <p>Native frame digest ${escape(cloud.originalSha256)}</p>
        </details>`;
}

export function mountRecheckView(panel, data) {
    const {routes, plans, result, stop, cases, departure, earlyPlans, homeAt} = buildRecheckComparison(data);
    panel.className = "trip-recheck-view";
    panel.setAttribute("aria-labelledby", "recheck-title");
    panel.innerHTML = `<h2 id="recheck-title">One recheck before continuing</h2>
        <p>January 10, 2027 · Synthetic route and outcomes · Newfoundland local time</p>
        <p>Decide at ${time(routes.decisionAt)}. Recheck once while parked at ${time(stop.at)}.
            An eligible revision can change the destination. Return home if the update is missing or stale.</p>
        <p>Common window ${time(routes.gap.startAt)}–${time(routes.gap.endAt)} ·
            ${routes.minimumMs / 60000} continuous minutes required · Home by ${time(routes.returnBy)} next day.</p>
        <fieldset class="recheck-cases"><legend>Replay the update receipt</legend>
            <label><input type="radio" name="recheck-receipt" value="late" checked> Late receipt at 21:06</label>
            <label><input type="radio" name="recheck-receipt" value="timely"> Timely receipt at 21:04</label>
            <label><input type="radio" name="recheck-receipt" value="expired"> Initial snapshot expires</label>
            <label><input type="radio" name="recheck-receipt" value="early"> Earlier receipt at 20:39</label>
        </fieldset>
        <div class="trip-preference-cards">
            <section class="trip-preference-card">
                <h3>Fixed plans</h3>
                <p>Stay or leave at 20:30 for either branch. The 20:45 delay leaves only five scheduled minutes.</p>
            </section>
            <section class="trip-preference-card">
                <h3>Wait at home</h3>
                <p id="recheck-home-choice" role="status"></p>
                <p>Waiting until 21:05 misses the minimum at either branch. Stay home.</p>
            </section>
            <section class="trip-preference-card">
                <h3>Drive to the stop</h3>
                <p id="recheck-choice" role="status"></p>
            </section>
        </div>
        <p id="recheck-assumption"></p>
        <details><summary>Plan timing, effort and usable minutes</summary>
            <div class="trip-preference-cards" id="recheck-plans"></div>
        </details>
        <details><summary>Frozen histories and exclusions</summary>
            <p>Legal stop occupancy ${time(stop.support.occupiedFrom)}–${time(stop.support.occupiedThrough)}.
                ${routes.branches.map(row => `Branch ${branch(row.branchId)} latest useful departure
                    ${time(row.latestHome?.choiceAt)}, latest useful stop decision ${time(row.latestStop?.action.choiceAt)}.`).join(" ")}</p>
            ${historyView(departure)}<div id="recheck-history"></div>
        </details>
        <details><summary>Paired net scores</summary>
            <p>The chosen action is paired with fixed continuations from the same stop and with the original stay, leave now and delay plans.</p>
            <p>Costs are 0.12 score units per hour of round-trip driving and 0.12 per hour of deliberate waiting.
                Each difference uses the same stipulated evening. Expected gains are unavailable without joint update and outcome weights.</p>
            <ul id="recheck-pairs"></ul>
        </details>
        <div id="recheck-retained"></div>`;
    const choices = panel.querySelector(".recheck-cases");
    function render() {
        const id = choices.querySelector(":checked").value;
        const {homeHistory, history, exclusions, finalReceipt} = cases[id];
        const decision = result.decisions.find(row => row.id === id);
        const action = plans.get(decision.actionId);
        const decisionText = decision.actionId === "abort" ? "Return home" : action ? action.name : "Withheld";
        panel.querySelector("#recheck-choice").textContent =
            `Original departure at ${time(departure.cutoff)} stays frozen. At ${time(stop.at)}: ${decisionText}.` +
            (action?.homeArrivalAt ? ` ${action.drivingMs / 60000} driving minutes. Home at ${time(action.homeArrivalAt)}.` : "");
        const early = earlyPlans.get(id);
        panel.querySelector("#recheck-home-choice").textContent = early.name + "." +
            (early.homeArrivalAt ? ` Ready ${time(early.readyAt)}. Home at ${time(early.homeArrivalAt)}.`
                : " An eligible update could still change the destination at this earlier cutoff.");
        panel.querySelector("#recheck-assumption").textContent = id === "expired"
            ? "Visibility unknown after expiry. The return plan contains no observing session."
            : "Conditional example with clear observing intervals stipulated at home and at both branches.";
        const currentPlans = new Map([...plans, ["early-home", earlyPlans.get(id)]]);
        panel.querySelector("#recheck-plans").innerHTML = [...currentPlans].map(([key, plan]) =>
            planCard(plan, result.candidates.find(row => row.id === key).rows.find(row => row.scenarioId === id), key)).join("");
        panel.querySelector("#recheck-history").innerHTML = historyView(homeHistory) + historyView(history) +
            `<p>Retrospective audit · Final parent receipt ${time(finalReceipt)}.</p><ul>` +
            exclusions.map(item => `<li>${escape(item.snapshot_id)} · ${reasons([item.reason])}</li>`).join("") + "</ul>";
        panel.querySelector("#recheck-pairs").innerHTML = result.comparisons
            .filter(pair => pair.ids.some(key => ["switch", "wait-home", "early-home"].includes(key)))
            .map(pair => `<li>${escape(pair.ids[0] === "switch" ? "Parked recheck policy" : currentPlans.get(pair.ids[0]).name)}
                vs ${escape(currentPlans.get(pair.ids[1]).name)} ·
                ${bounds(pair.rows.find(row => row.scenarioId === id).net)}</li>`).join("");
    }
    let retainedMarkup;
    const refresh = () => {
        const retained = panel.querySelector("#recheck-retained");
        const markup = retainedView(data.retainedCloud);
        if (retainedMarkup !== markup) {
            retained.innerHTML = markup;
            retainedMarkup = markup;
        }
    };
    choices.addEventListener("change", render);
    render();
    refresh();
    return refresh;
}
