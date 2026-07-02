# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`verify-plugin-speckit` is a **plugin for `verify-runtime`** (a sibling repo, `../verify-runtime`). It adds seven Spec-Kit + Graphify verification stages that gate a *Spec-Kit → implementation* pipeline **before and around** code, not just the code itself. The runtime discovers these stages at runtime through `verify.evaluators` entry points — this package never patches or subclasses the runtime.

The core design constraint: **the runtime stays stack-agnostic.** All Spec-Kit / Graphify domain knowledge lives here, and every evaluator touches the runtime only through the public `ctx` contract (`ctx.root`, `ctx.run`, `ctx.which`, `ctx.config`, `ctx.finding`, `ctx.score_from_findings`, `ctx.log`, `ctx.iter_source_files`). Anything Spec-Kit-specific that once lived on the runtime `Context` was relocated into `_graphify.py` — keep it that way.

## Commands

```bash
# Install for development (needs the runtime; install it first)
pip install verify-runtime          # or: pip install -e ../verify-runtime
pip install -e .

# Run the two test suites directly
python -m unittest discover -s verify_speckit/tests -v

# Run a single test
python -m unittest verify_speckit.tests.test_speckit_evaluators.TestSpecEvaluator.test_defective_spec_caught

# End-to-end: runtime + speckit selftests via the registered suite
verify selftest

# Confirm the stages are discoverable once installed
verify --list        # spec/plan/architecture/tasks/graph/coverage/prompts → source plugin:verify-plugin-speckit
verify plugins
```

Releasing: follow `PUBLISHING.md` — **publish `verify-runtime` first**, then this package. TestPyPI dry-runs must use `--no-deps` (TestPyPI can't resolve the real runtime).

## Architecture

**Seven evaluators**, each a module exposing a single `evaluate(ctx) -> dict` function, registered in `pyproject.toml` under `[project.entry-points."verify.evaluators"]`:

| Module | Stage | Gates on |
|--------|-------|----------|
| `spec.py` | `spec` | requirement quality (missing sections, ambiguity, duplicates, non-normative FRs, unmeasurable SCs) |
| `plan.py` | `plan` | plan completeness + Constitution gate verdict + justified tech decisions |
| `architecture.py` | `architecture` | design quality across scalability/security/reliability/perf/maintainability |
| `tasks.py` | `tasks` | every story has tasks + tests; tasks cite real artifacts |
| `graph.py` | `graph` | requirement→task→code→test traceability vs the Graphify graph |
| `coverage.py` | `coverage` | end-to-end coverage % + spec↔implementation convergence |
| `prompts.py` | `prompts` | LLM prompts carry Role/Goal/Context/Constraints/Output/Examples/Guardrails |

Every `evaluate()` returns a dict with `passed` (bool or `None` when skipped), `score`, `summary`, `findings` (built via `ctx.finding(severity, msg, file=, line=)`), and `metrics`. `passed` is derived from severity: a `critical`/`high` finding fails the stage. Stages return `{"passed": None, "skipped": True, ...}` when there's nothing to check (e.g. no `spec.md`).

**Two underscore-prefixed helper modules** (never registered as evaluators, imported directly by the evaluators since the package dir is on `sys.path`):

- `_speckit.py` — pure-text parsers for the Spec-Kit templates. All regex ID/structure patterns (`FR_RE`, `SC_RE`, `STORY_RE`, `TASK_RE`, backtick-path extraction), `WEAK_WORDS`/`NORMATIVE_WORDS` lexicons, and the `Feature`/`Task` dataclasses live here. `find_features()`, `parse_spec()`, `parse_plan()`, `parse_tasks()` are the entry points. **Changing an evaluator's expectations usually means changing a pattern here**, and the parser tests in `test_speckit.py` pin these.
- `_graphify.py` — the only surfaces that reach outside `ctx`: `specs_dir(ctx)` (→ `<root>/specs`), `manifest(ctx)` (reads/caches `graphify-out/manifest.json` — the graph's small file inventory; the 69 MB `graph.json` is deliberately never loaded), and `graphify(ctx, args)` (best-effort `graphify` CLI call, returns `None` when the CLI is absent). Manifest is cached per-root in a module-level dict.

**AI-backed stages.** `architecture`, and `spec` when `ai: true` is set in rules, call `verify_runtime.ai` (`_ai.call`, `_ai.available`, `_ai.REVIEW_SCHEMA`) which uses `claude-opus-4-8` when `ANTHROPIC_API_KEY` is set. The heuristic result is always the floor — the AI score is merged in (averaged), never replaces the deterministic check. Everything must degrade to a deterministic result offline.

**Traceability chain.** `graph.py` builds requirement→task→code→test links from tasks' backtick file references, cross-checks them against the manifest (dangling = file not on disk; stale = on disk but not indexed), and emits `traceability`/coverage metrics that `coverage.py` consumes. Note the Laravel/PHP-oriented heuristics in `graph.py` (`backend/routes/api.php`, `app/Http`, OpenAPI-under-`contracts/`) — this plugin is calibrated to that stack's conventions.

## Testing model

Two suites under `verify_speckit/tests/`, both discovered by the registered `speckit` selftest (`selftest.py:run`):

- `test_speckit.py` — parser unit tests against `_speckit.py`.
- `test_speckit_evaluators.py` — behavioral fixtures: each test plants a known-good and known-defective Spec-Kit tree in a tmp dir and asserts each evaluator (a) stays quiet on clean input and (b) fires the specific expected finding on the defect. Tests build a real `verify_runtime.core.Context` and load evaluators via `verify_runtime.resolver.load_evaluator`, and stub `ctx.which` to `None` so tests never shell out to `graphify`. There's an explicit determinism test — evaluators must be deterministic given identical input.

When adding or changing an evaluator, add both a clean-passes and a defect-caught fixture case, and assert on the finding *message substring* (that's the established convention).
