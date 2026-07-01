"""Behavioral tests for the Spec-Kit evaluators (spec/plan/tasks/graph/coverage).

Re-homed from ai_dashboard/verification/tests/test_evaluators.py as part of the
verify-runtime extraction. These plant known-good and known-defective Spec-Kit
fixtures and assert that each evaluator (a) stays quiet on clean input and
(b) fires the expected finding on the defect.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from verify_runtime.core import Context
from verify_runtime.resolver import load_evaluator

RULES = {"severity_weights": {"critical": 40, "high": 20, "medium": 8, "low": 2, "info": 0}}


def _write(root: Path, rel: str, content: str):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _ctx(root: Path, config=None):
    ctx = Context(RULES, config or {}, root, {}, [], lambda m: None)
    ctx.which = lambda name: None  # never shell out to `graphify` during tests
    return ctx


def _load(name: str, root: Path):
    return load_evaluator(name, rules={}, root=root)


def _msgs(res):
    return " || ".join(f["message"] for f in res["findings"])


def _sev(res):
    return {f["severity"] for f in res["findings"]}


# --- fixtures ---------------------------------------------------------------
GOOD_SPEC = """# Feature Specification: Good

## User Scenarios & Testing
### User Story 1 - Save a thing (Priority: P1)

### Edge Cases
- duplicate save is rejected

## Requirements
### Functional Requirements
- **FR-001**: System MUST persist the thing for the authenticated user.
- **FR-002**: System MUST reject an unauthenticated save.

## Success Criteria
### Measurable Outcomes
- **SC-001**: 99% of valid saves succeed within 1 second.
"""

GOOD_PLAN = """# Implementation Plan: Good

## Summary
We chose Laravel because it fits the team's skills.

## Technical Context
Postgres was selected to enable relational integrity; Redis chosen for caching.

## Constitution Check
**Initial gate: PASS** — no violations.

## Project Structure
backend/ and frontend/.
"""

GOOD_TASKS = """## Tasks

### Setup
- [X] T001 Verify the app builds in `backend/`

### User Story 1
- [X] T002 [US1] Create Thing model in `app/Models/Thing.php`
- [X] T003 [P] [US1] Feature test for saving in `tests/Feature/ThingTest.php`
"""

BAD_SPEC = """# Feature Specification: Bad

## User Scenarios & Testing
### User Story 1 - Handle auth somehow (Priority: P1)

## Requirements
### Functional Requirements
- **FR-001**: The system should maybe handle it somehow when appropriate.
- **FR-001**: The system should maybe handle it somehow when appropriate.
"""

BAD_PLAN = """# Implementation Plan: Bad

## Summary
stuff

## Constitution Check
Principle III Security **FAIL** — violations found; must be resolved.
"""

BAD_TASKS = """## Tasks

### User Story 1
- [ ] T001 [US1] Implement save in `app/Models/Missing.php`
"""


class BaseFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vdd-speckit-test-"))
        # Good repo.
        self.good = self.tmp / "good"
        _write(self.good, "specs/feat-good/spec.md", GOOD_SPEC)
        _write(self.good, "specs/feat-good/plan.md", GOOD_PLAN)
        _write(self.good, "specs/feat-good/tasks.md", GOOD_TASKS)
        _write(self.good, "specs/feat-good/quickstart.md", "run it")
        _write(self.good, "app/Models/Thing.php", "<?php class Thing {}")
        _write(self.good, "tests/Feature/ThingTest.php", "<?php // test")
        # Bad repo.
        self.bad = self.tmp / "bad"
        _write(self.bad, "specs/feat-bad/spec.md", BAD_SPEC)
        _write(self.bad, "specs/feat-bad/plan.md", BAD_PLAN)
        _write(self.bad, "specs/feat-bad/tasks.md", BAD_TASKS)
        # note: app/Models/Missing.php deliberately NOT created

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestSpecEvaluator(BaseFixture):
    def test_clean_spec_passes(self):
        res = _load("spec", self.good).evaluate(_ctx(self.good))
        self.assertTrue(res["passed"])
        self.assertGreaterEqual(res["score"], 90)
        self.assertNotIn("high", _sev(res))

    def test_defective_spec_caught(self):
        res = _load("spec", self.bad).evaluate(_ctx(self.bad))
        m = _msgs(res)
        self.assertIn("success criteria", m)            # missing SC section
        self.assertIn("ambiguous", m)                   # weak wording
        self.assertIn("not normative", m)               # no MUST/SHALL
        self.assertIn("duplicates", m)                  # duplicate FR
        self.assertLess(res["score"], 90)


class TestPlanEvaluator(BaseFixture):
    def test_clean_plan_passes(self):
        res = _load("plan", self.good).evaluate(_ctx(self.good))
        self.assertTrue(res["passed"])
        self.assertGreaterEqual(res["score"], 90)

    def test_failing_constitution_is_critical(self):
        res = _load("plan", self.bad).evaluate(_ctx(self.bad))
        self.assertFalse(res["passed"])
        self.assertIn("critical", _sev(res))
        self.assertIn("Constitution", _msgs(res))


class TestTasksEvaluator(BaseFixture):
    def test_clean_tasks_pass(self):
        res = _load("tasks", self.good).evaluate(_ctx(self.good))
        self.assertTrue(res["passed"])
        self.assertNotIn("references missing file", _msgs(res))

    def test_missing_file_and_missing_test_caught(self):
        res = _load("tasks", self.bad).evaluate(_ctx(self.bad))
        m = _msgs(res)
        self.assertIn("Missing.php", m)                 # dangling artifact
        self.assertIn("no test task", m)                # auth story w/o test


class TestGraphEvaluator(BaseFixture):
    def test_dangling_reference_caught(self):
        res = _load("graph", self.bad).evaluate(_ctx(self.bad))
        self.assertIn("Missing.php", _msgs(res))
        self.assertGreater(res["metrics"]["dangling_refs"], 0)

    def test_clean_repo_no_dangling(self):
        res = _load("graph", self.good).evaluate(_ctx(self.good))
        self.assertEqual(res["metrics"]["dangling_refs"], 0)


class TestCoverageEvaluator(BaseFixture):
    def test_full_coverage_on_good(self):
        res = _load("coverage", self.good).evaluate(_ctx(self.good))
        self.assertGreaterEqual(res["score"], 80)
        self.assertEqual(res["metrics"]["features"]["feat-good"]["implemented"], 1)
        self.assertEqual(res["metrics"]["features"]["feat-good"]["tested"], 1)

    def test_gap_on_bad(self):
        res = _load("coverage", self.bad).evaluate(_ctx(self.bad))
        self.assertLess(res["score"], 80)


class TestDeterminism(BaseFixture):
    def test_same_input_same_output(self):
        ev = _load("spec", self.good)
        a = ev.evaluate(_ctx(self.good))
        b = ev.evaluate(_ctx(self.good))
        self.assertEqual(a["score"], b["score"])
        self.assertEqual(len(a["findings"]), len(b["findings"]))


if __name__ == "__main__":
    unittest.main()
