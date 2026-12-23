"""Regression checks for M6.7.3 walkthrough and release evidence (#851).

Verifies relative Markdown links across all M6 reports, advertised Avalon HTTP
routes, ADR 0002 honesty markers, event-class matrix coverage, and privacy
hygiene offline at $0 spend.
"""

from __future__ import annotations

import glob
import os
import re
import unittest
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI

from poc.map.server.avalon import event_index, routes

REPO_ROOT = Path(__file__).resolve().parents[4]
WALKTHROUGH_PATH = REPO_ROOT / "docs/experiments/m6/7/3/README.md"
EPIC_INDEX_PATH = REPO_ROOT / "docs/experiments/m6/7/README.md"

_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")
_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_ROUTE_RE = re.compile(r"\b(?:GET|POST)\s+(/avalon/[a-zA-Z0-9_./-]+)")
_CLOSING_RE = re.compile(r"\b(?:Closes|Fixes|Resolves)\s+#\d+", re.IGNORECASE)
_PRIVATE_PATH_RE = re.compile(r"/Users/[A-Za-z0-9_.-]+|/home/[A-Za-z0-9_.-]+")


def find_broken_relative_links(paths: list[Path]) -> list[tuple[str, str]]:
    broken: list[tuple[str, str]] = []
    for path in paths:
        text = _FENCE_RE.sub("", path.read_text(encoding="utf-8"))
        for target in _LINK_RE.findall(text):
            cleaned = target.strip()
            if not cleaned or cleaned.startswith(("http://", "https://", "mailto:", "file://")):
                continue
            resolved = os.path.normpath(os.path.join(path.parent, unquote(cleaned)))
            if not os.path.exists(resolved):
                broken.append((str(path.relative_to(REPO_ROOT)), cleaned))
    return broken


def find_missing_honesty_markers(text: str) -> list[str]:
    required = [
        "ADR 0002",
        "uncalibrated-withheld",
        "$0.00 / $20.00",
        "America/St_Johns",
        "2026-12-23T21:00:00Z",
        "Simulation-only",
        "Incomplete",
        "Open release gates",
        "public-site night access",
        "HRDEM",
        "overview=false",
        "#739",
        "action: \"abstain\"",
    ]
    missing = [token for token in required if token not in text]
    for category in event_index.CATEGORIES:
        if f"`{category}`" not in text:
            missing.append(f"category:{category}")
    return missing


def find_privacy_or_policy_violations(text: str) -> list[str]:
    issues: list[str] = []
    if _PRIVATE_PATH_RE.search(text):
        issues.append("local_user_home_path_found")
    if _CLOSING_RE.search(text):
        issues.append("github_closing_keyword_found")
    return issues


class M6ReleaseEvidenceTests(unittest.TestCase):
    def test_all_m6_relative_markdown_links_resolve(self) -> None:
        m6_docs = [
            Path(p)
            for p in sorted(
                glob.glob(str(REPO_ROOT / "docs/experiments/m6/**/README.md"), recursive=True)
            )
        ]
        paths = m6_docs + [
            REPO_ROOT / "docs/experiments/README.md",
            REPO_ROOT / "poc/map/README.md",
        ]
        self.assertIn(WALKTHROUGH_PATH, m6_docs)
        self.assertIn(EPIC_INDEX_PATH, m6_docs)
        self.assertEqual(find_broken_relative_links(paths), [])

    def test_walkthrough_covers_all_categories_and_adr0002_honesty_gates(self) -> None:
        text = WALKTHROUGH_PATH.read_text(encoding="utf-8")
        self.assertEqual(find_missing_honesty_markers(text), [])
        self.assertEqual(find_privacy_or_policy_violations(text), [])

        epic_text = EPIC_INDEX_PATH.read_text(encoding="utf-8")
        self.assertEqual(find_privacy_or_policy_violations(epic_text), [])
        self.assertIn("uncalibrated-withheld", epic_text)
        self.assertIn("$0.00 / $20.00", epic_text)
        self.assertIn("OPEN", epic_text)

    def test_advertised_avalon_routes_exist(self) -> None:
        app = FastAPI()
        routes.register(app)
        registered = {
            (method, route.path)
            for route in app.routes
            for method in getattr(route, "methods", ())
        }
        text = WALKTHROUGH_PATH.read_text(encoding="utf-8")
        advertised = {
            (match.group(0).split()[0], match.group(1))
            for match in _ROUTE_RE.finditer(text)
        }
        self.assertGreaterEqual(len(advertised), 12)
        missing = sorted(item for item in advertised if item not in registered)
        self.assertEqual(missing, [])

    def test_negative_cases_detect_broken_link_missing_gate_and_privacy_leak(self) -> None:
        bad_text = "See [missing](does-not-exist.md). Closes #851. Path /Users/example/data."
        self.assertIn("local_user_home_path_found", find_privacy_or_policy_violations(bad_text))
        self.assertIn("github_closing_keyword_found", find_privacy_or_policy_violations(bad_text))
        missing = find_missing_honesty_markers(bad_text)
        self.assertIn("ADR 0002", missing)
        self.assertIn("uncalibrated-withheld", missing)
        self.assertIn("category:aurora", missing)


if __name__ == "__main__":
    unittest.main()
