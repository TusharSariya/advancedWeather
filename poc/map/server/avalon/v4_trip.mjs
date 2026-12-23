import {defaultV4Settings, mountV4Settings} from "./v4_settings.mjs";

const POLICIES = {
    home: "Stay in St. John’s", drive: "Drive to Whitbourne", delayed: "Leave 10 minutes later",
    "real-trip": "Real trip", return: "Return from the stop", continue: "Continue from the stop", recheck: "Recheck at the stop",
};
const PATH_MODELS = {
    stationary: "Stationary tiles", advected: "Moving tiles",
    "advected-wide": "Wider moving tiles", strips: "Parallel strips",
};
const REASONS = {
    "outbound-cap": "exceeds the outbound driving cap",
    "completion-budget": "too many unresolved outcomes to compare",
    "event-evidence-unavailable": "directional event evidence is missing",
    "event-detection-unresolved": "event detection is unresolved",
    "exposure-rule-unavailable": "exposure rule is missing",
    "schedule-or-clearance-failed": "the usable interval cannot meet the observing goal",
    unresolved: "access or timing is unresolved",
    "return-deadline": "cannot return by the deadline",
    "access-denied": "access denied",
};
const localTime = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns", dateStyle: "medium", timeStyle: "short",
});
const decimal = new Intl.NumberFormat("en-CA", {maximumFractionDigits: 3});
const signed = new Intl.NumberFormat("en-CA", {
    signDisplay: "exceptZero", minimumFractionDigits: 2, maximumFractionDigits: 4,
});

function add(parent, tag, text, attributes = {}) {
    const element = parent.ownerDocument.createElement(tag);
    if (text !== undefined) element.textContent = text;
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    parent.append(element);
    return element;
}

function interval(bounds, format = decimal) {
    if (!bounds) return "unresolved";
    if (bounds[0] === bounds[1]) return format.format(bounds[0]);
    return "[" + bounds.map(value => format.format(value)).join(", ") + "]";
}

function reason(id) {
    const [kind, model] = id.split("/");
    const label = REASONS[kind] ?? kind.replaceAll("-", " ");
    return model ? (PATH_MODELS[model] ?? POLICIES[model] ?? model) + " · " + label : label;
}

function finding(parent, result) {
    if (result.winner) {
        add(parent, "p", POLICIES[result.winner] + " leads under these assumptions.", {class: "v4-finding"});
        if (result.limitingRival) add(parent, "p", "Limiting rival · " + POLICIES[result.limitingRival]);
        if (result.winner !== "home") {
            const hurdle = decimal.format(result.switchHurdle);
            add(parent, "p", (result.clearsSwitchHurdle ? "Clears" : "Falls below") +
                " the " + hurdle + " minimum improvement over home.");
        }
    } else if (result.frontier.length && result.comparisons.every(row => !row.utility)) {
        add(parent, "p", "Trade-offs without prices · " + result.frontier.map(id => POLICIES[id]).join(", "));
    } else {
        add(parent, "p", "No clear winner", {class: "v4-finding"});
    }
}

function paired(parent, row) {
    const label = POLICIES[row.candidate] + " vs " + POLICIES[row.rival];
    add(parent, "p", label + " · " + (row.utility ? interval(row.utility, signed) + " utility" : "unpriced") +
        " · quality gain " + interval(row.qualityGain) + " · quality loss " + interval(row.qualityLoss));
}

function comparisons(parent, result, policyFilter) {
    const details = add(parent, "details");
    add(details, "summary", "Paired alternatives and gaps");
    const list = add(details, "ul");
    for (const [id, state] of Object.entries(result.policies)) {
        const row = result.expected[id];
        const limit = result.bottlenecks[id];
        const label = POLICIES[id] + " · ";
        if (!row) {
            add(list, "li", label + (state === "feasible" ? "outcome unresolved" : reason(state)));
            continue;
        }
        add(list, "li", label + "quality " + interval(row.quality) +
            " · " + decimal.format(row.maximumDriveHours) + " h maximum round trip · " +
            interval(row.wait) + " h deliberate wait" + (limit ? " · limiting rival " + POLICIES[limit.rival] : ""));
    }
    for (const row of result.comparisons) {
        if (!policyFilter || policyFilter(row)) paired(details, row);
    }
    for (const gap of result.abstentions) add(details, "p", reason(gap));
    for (const [name, entry] of Object.entries(result.cases)) {
        if (entry.missingMass) {
            add(details, "p", (PATH_MODELS[name] ?? name) + " · unresolved outcome mass " +
                decimal.format(entry.missingMass));
        }
        const reasons = [...new Set(entry.outcomeReasons.map(row => row.reason))];
        if (reasons.includes("event-evidence-unavailable")) {
            add(details, "p", reason("event-evidence-unavailable"));
        }
        if (reasons.includes("exposure-rule-unavailable")) {
            add(details, "p", reason("exposure-rule-unavailable"));
        }
    }
}

function renderRetained(parent, retained) {
    add(parent, "h4", "Retained provider evidence");
    add(parent, "p", "WeatherNext 3 · St. John’s and Whitbourne native grid centres");
    if (retained.status !== "available" || !Number.isFinite(Date.parse(retained.expires)) ||
            Date.parse(retained.expires) <= Date.now()) {
        add(parent, "p", "No clear winner · the required local snapshot is unavailable or expired.",
            {class: "v4-finding"});
        return;
    }
    const result = retained.decision;
    const support = result.support;
    add(parent, "p", "No clear winner · directional visibility and real trip feasibility are unresolved.",
        {class: "v4-finding"});
    const supported = Math.round(support.pairedInputMass * retained.members);
    add(parent, "p", supported + " of " + retained.members + " members support both towns at both hours " +
        "under the explicit common-area cloud-union hypothesis. " +
        (retained.members - supported) + " retain unresolved paired cloud input.");
    add(parent, "p", "Valid " + localTime.format(new Date(retained.start)) + " to " +
        localTime.format(new Date(retained.end)) + " · Newfoundland time");
    const details = add(parent, "details");
    add(details, "summary", "Source coverage and assumptions");
    add(details, "p", "Initialized " + localTime.format(new Date(retained.run)) +
        " · complete receipt and replay cutoff " + localTime.format(new Date(retained.cutoff)) +
        " · Newfoundland time");
    const frames = support.frames;
    add(details, "p", Object.entries(frames).map(([key, count]) =>
        count + " " + (key === "impossible" ? "incompatible with the union hypothesis" : key)).join(" · "));
    for (const [id, label] of Object.entries(PATH_MODELS)) {
        const check = support[id];
        if (!check) continue;
        const {widthKm, velocityKmPerSecond} = check.parameters;
        add(details, "p", label + " · " + widthKm + " km · " +
            velocityKmPerSecond.map(value => decimal.format(value * 1000)).join(", ") +
            " m/s · synthetic vertical column output only");
    }
    add(details, "p", "Directional geometry, opacity and sky brightness are unavailable. " +
        "Schedules are illustrative. Live route and site access remain unresolved.");
    comparisons(details, result);
}

function renderOpening(parent, opening, option, sampling) {
    const result = option ? sampling && opening.samplingControl || opening.bounded : opening.unknown;
    const drive = result.comparisons.find(row => row.candidate === "drive" && row.rival === "home");
    add(parent, "p", "Invented event start · " + localTime.format(new Date(opening.start)) + " Newfoundland time");
    finding(parent, result);
    if (drive) paired(parent, drive);
    if (!option) add(parent, "p", "Hourly values leave the opening time unresolved.");
    if (drive?.adjustedLower != null && !result.winner) {
        const limit = result.bottlenecks.drive;
        if (limit) add(parent, "p", "Drive’s limiting rival · " + POLICIES[limit.rival]);
    }
    const reversal = result.reversals.find(row => row.candidate === "drive" && row.rival === "home");
    if (reversal) {
        add(parent, "p", "Tie at late-opening weight " + decimal.format(reversal.massAtTie) +
            ". Driving leads " + (reversal.positiveAbove ? "above" : "below") + " that weight.");
    }
    if (result.samplingAllowance > 0 && drive) {
        add(parent, "p", "Simulated error allowance " + signed.format(result.samplingAllowance) +
            " · adjusted low margin " + signed.format(drive.adjustedLower) + ".");
    }
    const {early, late} = opening.paths;
    for (const [label, row] of [["Early opening", early], ["Late opening", late]]) {
        if (!row.home || !row.drive) continue;
        add(parent, "p", label + " · home quality " + interval(row.home.quality) +
            " · drive quality " + interval(row.drive.quality));
    }
    comparisons(parent, result);
}

function renderAdaptive(parent, adaptive, open) {
    const details = add(parent, "details");
    details.open = open;
    add(details, "summary", "Simulated wait and recheck policies");
    add(details, "p", "The declared rule continues on a qualified update and returns home on stale, late, " +
        "absent or uninformative history. Fixed continuations at the same stop provide the comparison.");
    add(details, "p", "The two openings and four update conditions have equal synthetic weights.");
    finding(details, adaptive.decision);
    if (adaptive.stopGap) add(details, "p", "The stop approach " + reason(adaptive.stopGap) + ".");
    const list = add(details, "ul");
    for (const choice of adaptive.choices.filter(row => row.opening === "early")) {
        add(list, "li", choice.history + " update · " + POLICIES[choice.action] + " · " +
            decimal.format(choice.driveHours) + " h round-trip driving · " +
            decimal.format(choice.waitHours) + " h stopped");
    }
    comparisons(details, adaptive.decision, row => row.candidate === "recheck");
}

function initialSettingsStorage(window) {
    let storage;
    try {
        storage = window.localStorage;
    } catch {
        // The settings mount already handles inaccessible browser storage.
    }
    const demo = defaultV4Settings();
    demo.preferences.prices = {drive: .08, excess: 0, wait: 0, regret: 0};
    demo.preferences.switchHurdle = .15;
    return {
        getItem: key => storage?.getItem(key) ?? JSON.stringify(demo),
        setItem: (key, value) => {
            if (!storage) throw new Error("Settings persist for this session");
            storage.setItem(key, value);
        },
    };
}

export function mountV4Trip(container) {
    const window = container.ownerDocument.defaultView;
    const panel = add(container, "section", undefined, {class: "v4-trip"});
    add(panel, "h3", "Trip decision · v4");
    add(panel, "p", "Pinned two-town replay. The map pin, forecast scrubber and Trip origin do not change this comparison.");
    const status = add(panel, "p", undefined, {role: "status"});
    const retained = add(panel, "section");
    const opening = add(panel, "section");
    add(opening, "h4", "Early or late opening · simulation");
    add(opening, "p", "Two 12-minute openings share the same hourly cloud values. Home records during " +
        "minutes 5–25 and Whitbourne during minutes 35–55. Quality uses the selected uninterrupted goal.");
    const controls = add(opening, "div");
    const openingResult = add(opening, "div");
    const alternatives = add(panel, "div");
    const settings = add(panel, "details");
    add(settings, "summary", "Trip settings");
    add(settings, "p", "The initial example charges 0.08 quality units per driving hour and requires a " +
        "0.15 improvement to switch. Physical hypotheses apply to the retained cloud replay. " +
        "Cloud-power sensitivity belongs to the earlier comparison below.");
    const lateLabel = add(controls, "label", "Assume late-opening weight is 0.60–0.80 ");
    const late = add(lateLabel, "input", undefined, {type: "checkbox"});
    const sampleLabel = add(controls, "label", "Apply simulated error allowance ");
    const sampled = add(sampleLabel, "input", undefined, {type: "checkbox"});
    controls.hidden = true;
    let active, data, expiryTimer, retainedState;
    let adaptiveOpen = false;

    function refresh() {
        if (!data) return;
        window.clearTimeout(expiryTimer);
        const remaining = Date.parse(data.retained.expires) - Date.now();
        const state = remaining > 0 ? "current" : "unavailable";
        if (retainedState !== state) {
            retainedState = state;
            retained.replaceChildren();
            renderRetained(retained, data.retained);
        }
        if (remaining > 0) expiryTimer = window.setTimeout(refresh, Math.min(remaining, 2_147_000_000));
    }

    function refreshOpening() {
        openingResult.replaceChildren();
        if (!data) return;
        sampled.disabled = !late.checked || !data.opening.samplingControl;
        if (sampled.disabled) sampled.checked = false;
        renderOpening(openingResult, data.opening, late.checked, sampled.checked);
    }

    function clear(message) {
        active?.abort();
        active = undefined;
        data = undefined;
        retainedState = undefined;
        const adaptiveDetails = alternatives.querySelector("details");
        if (adaptiveDetails) adaptiveOpen = adaptiveDetails.open;
        window.clearTimeout(expiryTimer);
        status.textContent = message;
        controls.hidden = true;
        for (const slot of [retained, openingResult, alternatives]) slot.replaceChildren();
    }

    async function calculate(next) {
        clear("Comparing the frozen alternatives…");
        const controller = new AbortController();
        active = controller;
        try {
            const response = await window.fetch("/avalon/trip-v4", {
                method: "POST", headers: {"Content-Type": "application/json"},
                credentials: "same-origin", cache: "no-store", signal: controller.signal,
                body: JSON.stringify(next),
            });
            if (!response.ok) throw new Error("Trip decision unavailable");
            const received = await response.json();
            if (active !== controller) return;
            if (received.version !== 1 || !received.opening?.unknown || !received.opening?.bounded ||
                !received.adaptive?.decision || !["available", "unavailable"].includes(received.retained?.status)) {
                throw new Error("Invalid Trip response");
            }
            data = received;
            refresh();
            refreshOpening();
            renderAdaptive(alternatives, received.adaptive, adaptiveOpen);
            controls.hidden = false;
            status.textContent = "";
        } catch {
            if (active === controller) clear("Trip decision unavailable. Apply settings to retry.");
        }
    }

    const form = mountV4Settings(settings, {onChange: calculate, storage: initialSettingsStorage(window)});
    settings.addEventListener("input", () => clear("Apply settings to compare the alternatives."));
    late.addEventListener("change", refreshOpening);
    sampled.addEventListener("change", refreshOpening);
    calculate(form.getState());
    return {refresh};
}
