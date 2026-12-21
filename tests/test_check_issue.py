import io
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from scripts import check_issue as check


def connection(*nodes):
    return {"totalCount": len(nodes), "nodes": list(nodes)}


def candidate():
    return {
        "number": 16, "title": "Snapshot times", "state": "OPEN", "updatedAt": "sample",
        "labels": connection({"name": "task"}), "assignees": connection(),
        "openPullRequests": connection(),
        "closedByPullRequestsReferences": connection(), "blockedBy": connection(),
        "projectItems": connection({
            "project": {"url": check.PROJECT}, "status": {"name": "Ready"},
            "isArchived": False,
        }),
    }


class Preflight(unittest.TestCase):
    def test_eligible_still_requires_permission(self):
        for status in ("Ready", "Research"):
            issue = candidate()
            issue["projectItems"]["nodes"][0]["status"]["name"] = status
            output = io.StringIO()
            with patch.object(check, "fetch_issue", return_value=issue), \
                    patch("sys.argv", ["check_issue.py", "16"]), redirect_stdout(output):
                self.assertEqual(check.main(), 0)
                self.assertIn("approval is still required", output.getvalue())

    def test_dependencies(self):
        for state, reason, hold in [
            ("OPEN", None, True), ("CLOSED", "NOT_PLANNED", True),
            ("CLOSED", None, True), ("CLOSED", "COMPLETED", False),
        ]:
            item = {"state": state, "stateReason": reason, "number": 14,
                    "repository": {"nameWithOwner": "test/repo"}}
            self.assertEqual(bool(check.reasons_to_hold(
                dict(candidate(), blockedBy=connection(item)))), hold)

    def test_missing_or_unsuitable_work(self):
        for update in [
            {"projectItems": connection()}, {"state": "CLOSED"},
            {"labels": connection({"name": "epic"})},
            {"assignees": connection({})},
            {"closedByPullRequestsReferences": connection({})},
            {"blockedBy": {"nodes": [], "totalCount": 1}},
            {"openPullRequests": {"nodes": [], "totalCount": 1}},
        ]:
            self.assertTrue(check.reasons_to_hold(dict(candidate(), **update)))

    def test_open_pr_claims(self):
        for branch, fork, body, hold in [
            ("issue/16-snapshot-time", False, "", True),
            ("experiment", False, "Refs #16\n\n## Evidence", True),
            ("experiment", True, "Summary\r\nrefs #16 \r\n", True),
            ("issue/160-other", False, "Refs #160", False),
            ("issue/16-unrelated", True, "Parent #16", False),
            ("docs/planning", False, "Use 'Refs #16' as an example.", False),
        ]:
            with self.subTest(branch=branch, body=body):
                pr = {"number": 48, "headRefName": branch, "body": body,
                      "isCrossRepository": fork}
                reasons = check.reasons_to_hold(dict(candidate(), openPullRequests=connection(pr)))
                self.assertEqual(bool(reasons), hold)
                if hold:
                    self.assertIn("#48", reasons[0])

    def test_status_and_project_identity(self):
        for change in [{"isArchived": True}, {"status": None},
                       {"status": {"name": "In Progress"}}, {"project": {"url": "other"}}]:
            issue = candidate()
            issue["projectItems"]["nodes"][0].update(change)
            self.assertTrue(check.reasons_to_hold(issue))

    def test_hold_is_nonzero(self):
        issue = dict(candidate(), assignees=connection({}))
        with patch.object(check, "fetch_issue", return_value=issue), \
                patch("sys.argv", ["check_issue.py", "16"]), redirect_stdout(io.StringIO()):
            self.assertEqual(check.main(), 1)

    def test_partial_graphql_response_does_not_clear_issue(self):
        with patch("sys.argv", ["check_issue.py", "16"]), redirect_stderr(io.StringIO()), \
                patch("subprocess.run") as run:
            run.return_value.stdout = '{"data": {}, "errors": [{"message":"incomplete"}]}'
            self.assertEqual(check.main(), 2)
            self.assertIn("query($number: Int!)", run.call_args.args[0][4])
            self.assertNotIn("mutation", run.call_args.args[0][4])

    def test_api_failure_does_not_clear_issue(self):
        with patch("sys.argv", ["check_issue.py", "16"]), redirect_stderr(io.StringIO()), \
                patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "gh")):
            self.assertEqual(check.main(), 2)


if __name__ == "__main__":
    unittest.main()
