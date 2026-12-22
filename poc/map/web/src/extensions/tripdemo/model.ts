import { calculate, type Inputs } from "../timeline/model";
import { explain, type Counterfactual } from "../outcomes/model";
import { evaluateAccess, fixture, type Scenario } from "../access/model";
import { journeyTrace } from "../route/model";
export function computeTrip(
  inputs: Inputs,
  counterfactual: Counterfactual = "baseline",
  access: Scenario = "assumed",
  cutoff = "2027-01-10T00:00:00Z",
) {
  const options = calculate(inputs);
  return explain(inputs, counterfactual).map((row) => {
    const option = options.find((o) => o.id === row.id)!;
    const permission = evaluateAccess(
      option,
      fixture(
        option.site,
        cutoff,
        null,
        row.id === "home" ? "assumed" : access,
      ),
    );
    const supported =
      permission.state === "assumed" ||
      (access === "assumed" && option.usableMinutes === 0);
    return {
      ...row,
      usableMinutes: supported ? row.usableMinutes : null,
      extraMinutes: supported ? row.extraMinutes : null,
      success: supported ? row.success : null,
      option,
      access: permission,
      journey: journeyTrace(inputs, "baseline", cutoff).find(
        (j) => j.option.id === row.id,
      ),
    };
  });
}
