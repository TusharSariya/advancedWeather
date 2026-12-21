"""Read-only scheduling checks for one advancedWeather issue. Never grants approval."""

import argparse
import json
import re
import subprocess
import sys

PROJECT = "https://github.com/users/TusharSariya/projects/1"
QUERY = """
query($number: Int!) {
  repository(owner: "TusharSariya", name: "advancedWeather") {
    openPullRequests: pullRequests(first: 100, states: [OPEN]) {
      totalCount
      nodes { number headRefName isCrossRepository body }
    }
    issue(number: $number) {
      number title state updatedAt
      labels(first: 25) { totalCount nodes { name } }
      assignees(first: 5) { totalCount }
      blockedBy(first: 50) {
        totalCount
        nodes { number state stateReason repository { nameWithOwner } }
      }
      closedByPullRequestsReferences(first: 5, includeClosedPrs: false) {
        totalCount
      }
      projectItems(first: 10) {
        totalCount
        nodes {
          isArchived
          project { url }
          status: fieldValueByName(name: "Status") {
            ... on ProjectV2ItemFieldSingleSelectValue { name }
          }
        }
      }
    }
  }
}
"""


def fetch_issue(number):
    result = subprocess.run(
        ["gh", "api", "graphql", "-f", "query=" + QUERY, "-F", f"number={number}"],
        capture_output=True, text=True, timeout=30, check=True,
    )
    response = json.loads(result.stdout)
    if response.get("errors"):
        raise ValueError("Incomplete GitHub response")
    repository = response["data"]["repository"]
    issue = repository["issue"]
    if not issue or issue["number"] != number:
        raise ValueError("Issue unavailable")
    return dict(issue, openPullRequests=repository["openPullRequests"])


def reasons_to_hold(issue):
    reasons = []
    for key in ("labels", "blockedBy", "projectItems", "openPullRequests"):
        group = issue[key]
        if group["totalCount"] != len(group["nodes"]):
            reasons.append(f"Incomplete {key} list. Check it manually.")

    labels = {label["name"] for label in issue["labels"]["nodes"]}
    if issue["state"] != "OPEN" or "task" not in labels or "epic" in labels:
        reasons.append("Select an open task, not an epic, PR or closed issue.")
    if issue["assignees"]["totalCount"]:
        reasons.append("Existing assignee. Confirm ownership before creating another worker.")
    if issue["closedByPullRequestsReferences"]["totalCount"]:
        reasons.append("An open PR already references this issue for closure.")

    # A draft can have the task branch before the worker fills in the PR body.
    number = issue["number"]
    reference = re.compile(rf"^[ \t]*Refs[ \t]+#{number}[ \t]*\r?$", re.I | re.M)
    for pr in issue["openPullRequests"]["nodes"]:
        task_branch = (not pr["isCrossRepository"]
                       and pr["headRefName"].startswith(f"issue/{number}-"))
        if task_branch or reference.search(pr["body"]):
            reasons.append(f"Open PR #{pr['number']} may already cover this task. Check ownership.")

    for item in issue["blockedBy"]["nodes"]:
        if item["state"] != "CLOSED" or item["stateReason"] != "COMPLETED":
            ref = item["repository"]["nameWithOwner"] + "#" + str(item["number"])
            reasons.append(f"Unresolved dependency {ref}. Check the required evidence.")

    entries = [p for p in issue["projectItems"]["nodes"]
               if p["project"]["url"] == PROJECT and not p["isArchived"]]
    if len(entries) != 1:
        reasons.append("Planning project entry missing, archived or inaccessible.")
    else:
        status = (entries[0]["status"] or {}).get("name")
        if status not in ("Ready", "Research"):
            reasons.append(f"Project status {status!r}. Reconcile readiness first.")
    return reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", type=int, help="One candidate issue number")
    args = parser.parse_args()
    if args.number <= 0:
        parser.error("Supply a positive issue number.")
    try:
        issue = fetch_issue(args.number)
        reasons = reasons_to_hold(issue)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        print("UNKNOWN. Check GitHub login, project access and complete issue data. "
              "No dispatch authorized.", file=sys.stderr)
        return 2

    print(f"#{args.number} {issue['title']!r} (updated {issue['updatedAt']})")
    if reasons:
        for reason in reasons:
            print("HOLD.", reason)
        return 1

    print("No automatic hold. Check the brief, open work and evidence manually. "
          "Explicit owner approval is still required for this issue.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
