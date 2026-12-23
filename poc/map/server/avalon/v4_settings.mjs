export const SETTINGS_STORAGE_KEY = "avalon.trip.v4.settings";
const VERSION = 1;
const EXPOSURE_MODES = new Map([
    ["continuous", "Continuous recording"],
    ["scheduled", "Scheduled exposure"],
]);

// These IDs name synthetic cases. The replay supplies the actual model parameters.
const PATH_MODELS = new Map([
    ["stationary", "Stationary tiles"],
    ["advected", "Moving tiles"],
    ["advected-wide", "Moving tiles, wider cloud structures"],
    ["strips", "Parallel strips"],
]);

export function defaultV4Settings() {
    return {
        version: VERSION,
        timing: {mode: "continuous", minimumContinuousSeconds: 600, maxOutboundDriveSeconds: 3600},
        preferences: {
            preferredDriveHours: 1,
            prices: null,
            switchHurdle: 0,
            legacySensitivity: {strictness: 1, goalMinutes: 20, delayWeight: 0},
        },
        assumptions: {pathModels: [...PATH_MODELS.keys()]},
    };
}

function record(value, keys) {
    if (value == null || typeof value !== "object" ||
        ![Object.prototype, null].includes(Object.getPrototypeOf(value)) ||
        Reflect.ownKeys(value).length !== keys.length ||
        !keys.every(key => Object.hasOwn(value, key))) {
        throw new TypeError("Invalid Trip settings fields");
    }
    return value;
}

function amount(value, label, positive = false) {
    if (!Number.isFinite(value) || value < 0 || (positive && value === 0)) {
        throw new RangeError(label + (positive ? " must be positive and finite" : " must be nonnegative and finite"));
    }
    return value;
}

export function validateV4Settings(input) {
    const {version, timing, preferences, assumptions} = record(input,
        ["version", "timing", "preferences", "assumptions"]);
    if (version !== VERSION) throw new RangeError("Unsupported Trip settings version");

    const {mode, minimumContinuousSeconds, maxOutboundDriveSeconds} = record(timing,
        ["mode", "minimumContinuousSeconds", "maxOutboundDriveSeconds"]);
    if (!EXPOSURE_MODES.has(mode)) throw new RangeError("Unknown observing timing mode");

    const {preferredDriveHours, prices, switchHurdle, legacySensitivity} = record(preferences,
        ["preferredDriveHours", "prices", "switchHurdle", "legacySensitivity"]);
    const {strictness, goalMinutes, delayWeight} = record(legacySensitivity,
        ["strictness", "goalMinutes", "delayWeight"]);
    const priceKeys = ["drive", "excess", "wait", "regret"];
    const priceRecord = prices === null ? null : record(prices, priceKeys);
    const validatedPrices = priceRecord && Object.fromEntries(priceKeys.map(
        key => [key, amount(priceRecord[key], key + " price")],
    ));

    const {pathModels} = record(assumptions, ["pathModels"]);
    if (!Array.isArray(pathModels) || pathModels.length === 0 ||
        new Set(pathModels).size !== pathModels.length ||
        [...pathModels].some(id => !PATH_MODELS.has(id))) {
        throw new RangeError("Choose at least one known and distinct physical hypothesis");
    }

    return {
        version,
        timing: {
            mode,
            minimumContinuousSeconds: amount(minimumContinuousSeconds, "Uninterrupted observing time", true),
            maxOutboundDriveSeconds: amount(maxOutboundDriveSeconds, "Hard outbound drive cap"),
        },
        preferences: {
            preferredDriveHours: amount(preferredDriveHours, "Preferred round-trip driving limit"),
            prices: validatedPrices,
            switchHurdle: amount(switchHurdle, "Minimum improvement over home"),
            legacySensitivity: {
                strictness: amount(strictness, "Cloud strictness"),
                goalMinutes: amount(goalMinutes, "Session goal", true),
                delayWeight: amount(delayWeight, "Earliness weight"),
            },
        },
        assumptions: {pathModels: [...PATH_MODELS.keys()].filter(id => pathModels.includes(id))},
    };
}

function loadSettings(storage) {
    let saved;
    try {
        if (!storage) throw new Error("Storage unavailable");
        saved = storage.getItem(SETTINGS_STORAGE_KEY);
    } catch {
        return {settings: defaultV4Settings(), message: "Settings are available for this session."};
    }
    try {
        return {settings: saved === null ? defaultV4Settings() : validateV4Settings(JSON.parse(saved)), message: ""};
    } catch {
        return {settings: defaultV4Settings(), message: "Saved settings could not be read. Defaults loaded."};
    }
}

/**
 * Mount within the host's Trip view. The callback receives only validated settings.
 * The host must apply them to its full frozen comparison library.
 */
export function mountV4Settings(container, {onChange, storage} = {}) {
    if (typeof onChange !== "function") throw new TypeError("Expected a Trip settings change callback");
    const document = container.ownerDocument;
    if (storage === undefined) {
        try {
            storage = document.defaultView.localStorage;
        } catch {
            storage = null;
        }
    }
    let {settings, message} = loadSettings(storage);

    function append(parent, tag, text) {
        const element = document.createElement(tag);
        if (text !== undefined) element.textContent = text;
        parent.append(element);
        return element;
    }

    const form = document.createElement("form");
    form.setAttribute("aria-label", "Trip settings");
    form.style.display = "grid";
    form.style.gap = "0.75rem";

    function group(parent, title) {
        const fieldset = append(parent, "fieldset");
        append(fieldset, "legend", title);
        fieldset.style.minInlineSize = "0";
        return fieldset;
    }

    function labeled(parent, title, tag) {
        const label = append(parent, "label");
        label.style.display = "block";
        label.style.marginBlock = "0.5rem";
        append(label, "span", title);
        return append(label, tag);
    }

    function number(parent, title, value) {
        const input = labeled(parent, title, "input");
        input.type = "number";
        input.required = true;
        input.min = "0";
        input.step = "any";
        input.value = value;
        input.style.display = "block";
        input.style.boxSizing = "border-box";
        input.style.inlineSize = "min(100%, 12rem)";
        input.style.minBlockSize = "2rem";
        return input;
    }

    function checkbox(parent, title, checked) {
        const input = labeled(parent, title, "input");
        input.type = "checkbox";
        input.checked = checked;
        input.style.marginInlineStart = "0.5rem";
        input.parentElement.style.minBlockSize = "1.5rem";
        return input;
    }

    const timing = group(form, "Observing timing and limits");
    const mode = labeled(timing, "Timing mode", "select");
    mode.style.display = "block";
    for (const [id, title] of EXPOSURE_MODES) append(mode, "option", title).value = id;
    mode.value = settings.timing.mode;
    const duration = number(timing, "Uninterrupted observing time (seconds)", settings.timing.minimumContinuousSeconds);
    const hardCap = number(timing, "Hard outbound drive cap (seconds)", settings.timing.maxOutboundDriveSeconds);

    const observer = group(form, "Observer preferences");
    const preferredDrive = number(observer, "Preferred round-trip driving limit (hours)",
        settings.preferences.preferredDriveHours);
    const hurdle = number(observer, "Minimum improvement over home (quality units)", settings.preferences.switchHurdle);
    const priced = checkbox(observer, "Use prices in the comparison", settings.preferences.prices !== null);
    const pricing = group(observer, "Prices in quality units");
    pricing.disabled = !priced.checked;
    priced.addEventListener("change", () => { pricing.disabled = !priced.checked; });
    const drive = number(pricing, "Per hour driving", settings.preferences.prices?.drive ?? 0);
    const excess = number(pricing, "Per excess hour driving", settings.preferences.prices?.excess ?? 0);
    const wait = number(pricing, "Per hour deliberately waiting", settings.preferences.prices?.wait ?? 0);
    const regret = number(pricing, "Per unit of quality lost versus home", settings.preferences.prices?.regret ?? 0);

    const details = append(observer, "details");
    append(details, "summary", "Cloud-power sensitivity");
    append(details, "p", "Synthetic session score settings for sensitivity comparisons.");
    const {legacySensitivity} = settings.preferences;
    const strictness = number(details, "Cloud strictness", legacySensitivity.strictness);
    const goal = number(details, "Session goal (minutes)", legacySensitivity.goalMinutes);
    const delay = number(details, "Earliness weight (per hour)", legacySensitivity.delayWeight);

    const models = group(form, "Physical hypotheses");
    append(models, "p", "Synthetic cloud scenarios to include in the comparison.");
    const choices = [...PATH_MODELS].map(([id, title]) => [id,
        checkbox(models, title, settings.assumptions.pathModels.includes(id)),
    ]);

    const apply = append(form, "button", "Apply settings");
    apply.type = "submit";
    apply.style.minBlockSize = "2.75rem";
    const feedback = append(form, "p", message);
    feedback.setAttribute("role", "status");
    const error = append(form, "p");
    error.setAttribute("role", "alert");
    error.style.margin = "0";
    details.addEventListener("invalid", () => { details.open = true; }, true);
    form.addEventListener("submit", event => {
        event.preventDefault();
        let next;
        error.textContent = "";
        feedback.textContent = "";
        try {
            next = validateV4Settings({
                version: VERSION,
                timing: {mode: mode.value, minimumContinuousSeconds: duration.valueAsNumber,
                    maxOutboundDriveSeconds: hardCap.valueAsNumber},
                preferences: {
                    preferredDriveHours: preferredDrive.valueAsNumber, switchHurdle: hurdle.valueAsNumber,
                    prices: priced.checked ? {drive: drive.valueAsNumber, excess: excess.valueAsNumber,
                        wait: wait.valueAsNumber, regret: regret.valueAsNumber} : null,
                    legacySensitivity: {strictness: strictness.valueAsNumber, goalMinutes: goal.valueAsNumber,
                        delayWeight: delay.valueAsNumber},
                },
                assumptions: {pathModels: choices.filter(([, input]) => input.checked).map(([id]) => id)},
            });
        } catch (invalid) {
            error.textContent = invalid.message;
            if (!choices.some(([, input]) => input.checked)) choices[0][1].focus();
            else if (duration.valueAsNumber === 0) duration.focus();
            else if (goal.valueAsNumber === 0) {
                details.open = true;
                goal.focus();
            }
            return;
        }
        onChange(validateV4Settings(next));
        settings = next;
        try {
            storage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
            feedback.textContent = "Settings applied.";
        } catch {
            feedback.textContent = "Settings applied for this session.";
        }
    });

    container.append(form);
    return {getState: () => validateV4Settings(settings), destroy: () => form.remove()};
}
