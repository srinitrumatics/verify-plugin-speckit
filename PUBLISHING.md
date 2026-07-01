# Publishing verify-plugin-speckit

This package depends on `verify-runtime>=1.0` and registers its evaluators via
`verify.evaluators` entry points. **Publish `verify-runtime` first** — a plugin release that
raises its runtime floor is useless until the matching runtime is on PyPI.

## Prerequisites

```bash
python -m pip install --upgrade build twine
```

- PyPI account + an **API token** (or [Trusted Publishing](#trusted-publishing-oidc) for CI).
- If you renamed `verify-runtime`, update this package's dependency string in
  `pyproject.toml` (`dependencies = ["verify-runtime>=1.0"]`) to match.

## 1. Bump the version & check the runtime floor

Edit `[project].version` in `pyproject.toml`. If you rely on new runtime API, also raise the
floor:

```toml
dependencies = ["verify-runtime>=1.1"]   # only if you need >=1.1 features
```

Confirm the entry points are intact (they are what makes the stages discoverable):

```bash
grep -A9 'project.entry-points."verify.evaluators"' pyproject.toml
```

## 2. Build

```bash
rm -rf dist build ./*.egg-info
python -m build
twine check dist/*
```

## 3. Dry-run on TestPyPI (recommended)

TestPyPI can't resolve the real `verify-runtime`, so install the dependency from the *real*
index while pulling this package from TestPyPI:

```bash
python -m venv /tmp/vps && . /tmp/vps/bin/activate
pip install verify-runtime                                   # from PyPI (already published)
pip install -i https://test.pypi.org/simple/ --no-deps verify-plugin-speckit
verify plugins        # should list spec/plan/architecture/tasks/graph/coverage/prompts
verify selftest       # both runtime + speckit suites must pass
deactivate
```

## 4. Publish to PyPI

```bash
twine upload dist/*
```

Verify the whole stack resolves from a clean environment:

```bash
pip install verify-runtime verify-plugin-speckit
verify plugins        # spec-kit stages show source `plugin:verify-plugin-speckit`
verify selftest       # runtime + speckit suites green
```

## 5. Tag the release

```bash
git tag -a vX.Y.Z -m "verify-plugin-speckit X.Y.Z"
git push origin vX.Y.Z
```

## Trusted Publishing (OIDC)

Same as the runtime — register a pending publisher on PyPI for this repo and publish from a
`v*` tag with `permissions: id-token: write` and `pypa/gh-action-pypi-publish`. See
`verify-runtime/PUBLISHING.md` for the full workflow snippet.

## Pre-publish alternative — install straight from Git

```bash
pip install "git+https://github.com/<org>/verify-runtime@vX.Y.Z" \
            "git+https://github.com/<org>/verify-plugin-speckit@vX.Y.Z"
```

Order matters only in that pip must be able to resolve `verify-runtime`; passing both URLs (or
having the runtime already installed) satisfies it.

## Release checklist

- [ ] `verify-runtime` at the required version is already on PyPI
- [ ] version bumped in `pyproject.toml`; runtime floor correct
- [ ] entry-point block unchanged (7 evaluators + `verify.selftests`)
- [ ] `python -m build` + `twine check dist/*` clean
- [ ] TestPyPI (`--no-deps`) install smoke-tested; `verify plugins` lists the 7 stages
- [ ] `twine upload dist/*`
- [ ] `git tag vX.Y.Z && git push --tags`
