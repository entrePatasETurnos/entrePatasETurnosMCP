# Implementation Plan: Continuous Integration and Image Publication

**Branch**: `002-ci-github-actions` (work currently on `main`) | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-ci-github-actions/spec.md`

## Summary

Add `.github/workflows/ci.yaml`, modeled on entrePatasETurnosAPI's `ci.yml`:

- **gate**: the single place publication is decided (push or manual run on `main`); when publishing, it checks the 3 variables and 3 secrets.
- **checks** ∥ **test**: ruff, format check and mypy; pytest with a JUnit-based verdict.
- **image**: built once (linux/amd64), exported as a checksummed tarball.
- **container-check**: the existing hardened smoke test runs against **that** tarball (the script gains a "don't build, use this image" mode).
- **publish**: immutable `sha-<commit>` + `latest`; never re-pushes an existing `sha-` tag.
- **deploy**: always-on `workflow_dispatch` handoff to deployEntrePatasETurnos (the five-input contract).
- **summary**: one table of all stages.

Configuration is repository-level, as in the API (3 variables, 3 secrets): [contracts/repository-configuration.md](./contracts/repository-configuration.md).

## Technical Context

**Language/Version**: GitHub Actions workflow YAML; bash and Python 3 (runner stdlib) in steps; the project itself is Python 3.13.

**Primary Dependencies** (all pinned to commit SHAs; versions identical to the API/WEB pipelines where shared):
- `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (v7.0.1)
- `actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a` (v7.0.1)
- `actions/download-artifact@3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c` (v8.0.1)
- `docker/setup-buildx-action@37fe631027851001ddb9b187196cc803df7f5f0e` (v4.3.0)
- `docker/build-push-action@53b7df96c91f9c12dcc8a07bcb9ccacbed38856a` (v7.3.0)
- `docker/login-action@dbcb813823bdd20940b903addbd779551569679f` (v4.6.0)
- `astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951` (v10.4.2), new in this repository (research R2)
- Runner-provided: `gh`, `jq`, `docker`, `python3`

**Storage**: N/A. Artifacts are kept 1 day.

**Testing**: `actionlint` (local, in a container), a pinning grep, the smoke script in `SKIP_BUILD` mode, then real pull-request and `main` runs (quickstart).

**Target Platform**: GitHub-hosted `ubuntu-latest`; image for `linux/amd64`.

**Project Type**: CI pipeline for a single web service.

**Performance Goals**: pull-request run < 10 min (SC-002); `checks` and `test` in parallel.

**Constraints**: no credentials outside `publish` and `deploy`; no value interpolation into `run:`; the publication decision comes only from event + ref; immutable `sha-` tags.

**Scale/Scope**: one workflow file (~600 lines, most of it copied from the API), one small script change, and README docs.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` is still the unfilled template, so there are **no gates**. The design follows the API repository's ratified CI practices (its specs 010 and 011). Post-design re-check: no gates; nothing to justify.

## Project Structure

### Documentation (this feature)

```text
specs/002-ci-github-actions/
├── spec.md
├── plan.md              # this file
├── research.md          # Phase 0: job layout, uv, verdicts, build-once, publish, handoff, config, hygiene
├── data-model.md        # job outputs, artifacts, summary rows
├── quickstart.md        # how to validate locally and on GitHub
├── contracts/
│   ├── ci-pipeline.md              # triggers, jobs, guarantees G1–G6
│   ├── repository-configuration.md # the 3 variables + 3 secrets you create, with permissions
│   └── deployment-handoff.md       # the five-input dispatch, statuses, behavior before D-101
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
.github/workflows/ci.yaml          # NEW  the pipeline
scripts/container-smoke-test.sh    # EDIT SKIP_BUILD=1 mode (use an existing local IMAGE); print a final "N checks passed" count
README.md                          # EDIT CI section: stages, badge, configuration table, D-101/D-102
```

**Structure Decision**: one workflow file, as in the sibling repositories. The pipeline logic stays in the workflow (same style as the API). The only reusable logic, the hardened-container check, stays in the existing script, so developers and CI run the same check.

## Implementation phases (input for `/speckit-tasks`)

1. **Script**: `SKIP_BUILD` mode and the passed-check count in `scripts/container-smoke-test.sh`; verify locally (quickstart §2).
2. **US1 (P1)**: `ci.yaml` with `gate` (decision only), `checks`, `test` (verdict), `image`, `container-check`, `summary` (first four rows). actionlint clean.
3. **US3 (P1)**: the gate's configuration check (6 items, no values printed).
4. **US2 (P1)**: the `publish` job, copied from the API (`sha-`/`latest`, no re-push), and summary publication rows.
5. **US4 (P2)**: the `deploy` job, copied from the API (`permissions: {}`, retries, per-status messages, re-enable schedules), and the summary deployment row.
6. **US5 (P3)**: finish the summary (published image block, deployment link).
7. **Polish**: README CI section (configuration table from the contract), pin check, quickstart §3–§6 on GitHub.

## Risks

| Risk | Mitigation |
|---|---|
| Deployment runs fail in deployEntrePatasETurnos until it has an `mcp` component | Accepted by decision Q1 = B; documented as D-101 in the README and spec; this pipeline still shows "requested" |
| Docker Hub repository doesn't exist and the account can't auto-create it | D-102; the first `publish` fails with a clear push error; create the repository |
| setup-uv v10 input names change | Pinned by SHA; inputs verified at that commit (research R2) |
| The smoke test needs Docker on the runner | `ubuntu-latest` provides Docker; the script uses a named volume, not bind mounts |
| Copy drift from the API pipeline | Jobs `publish`/`deploy` copied verbatim except naming; the contract file points to the API contract |

## Complexity Tracking

No constitution violations to justify.
