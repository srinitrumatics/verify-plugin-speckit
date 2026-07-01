# verify-plugin-speckit

Spec-Kit + Graphify evaluators for [verify-runtime](../verify-runtime). Adds the pre-code and
traceability stages that gate a Spec-Kit → implementation pipeline, not just the code.

## Evaluators (registered as `verify.evaluators` entry points)

| Stage | Verifies |
|-------|----------|
| `spec` | requirement quality: missing sections, ambiguity, duplicates, unmeasurable criteria |
| `plan` | plan completeness + Constitution gate + justified tech decisions |
| `architecture` | design quality (scalability/security/reliability/perf/maintainability) |
| `tasks` | every story has tasks + tests; tasks cite real artifacts |
| `graph` | requirement→task→code→test integrity vs the Graphify graph; dangling/stale/untracked |
| `coverage` | end-to-end coverage % + spec↔implementation convergence |
| `prompts` | LLM prompts carry Role/Goal/Context/Constraints/Output/Examples/Guardrails |

The Claude-backed stages (`architecture`, optional `spec` deep review) call `claude-opus-4-8` when
`ANTHROPIC_API_KEY` is set and fall back to deterministic heuristics offline.

## Install

```bash
pip install verify-runtime verify-plugin-speckit
verify            # spec-kit stages resolve automatically via entry points
verify --list     # spec/plan/architecture/tasks/graph/coverage/prompts show source `plugin:verify-plugin-speckit`
```

Releasing this package? See **[PUBLISHING.md](PUBLISHING.md)** — publish `verify-runtime` first.

Depends on `verify-runtime>=1.0`. The Graphify/spec surfaces the evaluators need (`specs_dir`,
`manifest`, `graphify`) live in `verify_speckit/_graphify.py` and use only the public runtime
`ctx` contract, so the runtime stays stack-agnostic. Ships its own `verify.selftests` suite
(parser + behavioral fixtures), run by `verify selftest`.
