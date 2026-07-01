"""Unit tests for the Spec-Kit parsers (verify_speckit/_speckit.py)."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from verify_speckit import _speckit as sk

SPEC = """# Feature Specification: Sample

## User Scenarios & Testing
### User Story 1 - Do the thing (Priority: P1)
### User Story 2 - Another thing

### Edge Cases
- something odd happens

## Requirements
### Functional Requirements
- **FR-001**: System MUST do the thing.
- **FR-002**: System MUST validate input.

## Success Criteria
### Measurable Outcomes
- **SC-001**: 95% of attempts succeed.
"""


class TestSpecParser(unittest.TestCase):
    def test_counts(self):
        s = sk.parse_spec(SPEC)
        self.assertEqual([f["id"] for f in s["functional_requirements"]], ["FR-001", "FR-002"])
        self.assertEqual([c["id"] for c in s["success_criteria"]], ["SC-001"])
        self.assertEqual(len(s["user_stories"]), 2)
        self.assertEqual(s["user_stories"][0]["priority"], "P1")
        self.assertIsNone(s["user_stories"][1]["priority"])
        self.assertEqual(len(s["edge_cases"]), 1)

    def test_weak_words(self):
        self.assertIn("and/or", sk.weak_word_hits("the rating and/or text"))
        self.assertEqual(sk.weak_word_hits("System MUST reject invalid input"), [])


class TestTaskParser(unittest.TestCase):
    def test_task_fields(self):
        text = (
            "- [X] T001 Verify setup in `backend/`\n"
            "- [X] T002 [US1] Create model in `app/Models/Thing.php`\n"
            "- [ ] T003 [P] [US1] Feature test in `tests/Feature/ThingTest.php` (depends on T002)\n"
        )
        tasks = sk.parse_tasks(text)
        self.assertEqual([t.id for t in tasks], ["T001", "T002", "T003"])

        t1, t2, t3 = tasks
        # Directory reference (no extension) -> refs, not files.
        self.assertEqual(t1.files, [])
        self.assertIn("backend/", t1.refs)
        self.assertTrue(t1.done)

        self.assertEqual(t2.files, ["app/Models/Thing.php"])
        self.assertEqual(t2.story, "US1")
        self.assertFalse(t2.is_test)

        self.assertTrue(t3.is_test)         # path under tests/ + Test.php
        self.assertTrue(t3.parallel)
        self.assertFalse(t3.done)
        self.assertIn("T002", t3.depends)


class TestConstitutionVerdict(unittest.TestCase):
    """Regression: 'no violations' must NOT be read as FAIL (bug fixed once)."""

    def _verdict(self, body: str):
        text = f"## Constitution Check\n{body}\n\n## Project Structure\n"
        return sk.parse_plan(text)["constitution"]

    def test_pass_with_no_violations(self):
        self.assertEqual(self._verdict("**Initial gate: PASS** — no violations."), "PASS")

    def test_explicit_gate_pass(self):
        self.assertEqual(self._verdict("Gate: PASS. All principles satisfied."), "PASS")

    def test_real_fail(self):
        self.assertEqual(self._verdict("Principle III Security **FAIL** — violations found."), "FAIL")

    def test_missing_gate(self):
        self.assertIsNone(sk.parse_plan("## Summary\nhi\n")["constitution"])


# The original in-repo test discovered the *real* ai_dashboard specs/ tree
# (specs/001-ecommerce-mvp, 002-wishlist, 003-product-reviews) because
# verify.py and this test both lived inside that repo. Now that the parser
# lives in a standalone sibling package, there is no guaranteed ai_dashboard
# checkout alongside it. We preserve the same assertion but resolve the path
# to the ai_dashboard repo explicitly (overridable via AI_DASHBOARD_ROOT) and
# skip cleanly — rather than fake a pass — when that repo isn't present.
_AI_DASHBOARD_ROOT = Path(os.environ.get("AI_DASHBOARD_ROOT", r"C:/trumatics_demos/ai_dashboard"))
_AI_DASHBOARD_SPECS = _AI_DASHBOARD_ROOT / "specs"


class TestFeatureDiscovery(unittest.TestCase):
    @unittest.skipUnless(
        _AI_DASHBOARD_SPECS.is_dir(),
        f"ai_dashboard repo specs/ not found at {_AI_DASHBOARD_SPECS} in this environment",
    )
    def test_finds_repo_features(self):
        # Cross-repo regression check: the real ai_dashboard repo has 3
        # feature specs; discovery should see them.
        feats = sk.find_features(_AI_DASHBOARD_SPECS)
        names = {f.name for f in feats}
        self.assertTrue({"001-ecommerce-mvp", "002-wishlist", "003-product-reviews"} <= names)
        for f in feats:
            self.assertTrue(f.spec and f.plan and f.tasks)


if __name__ == "__main__":
    unittest.main()
