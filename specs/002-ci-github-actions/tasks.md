---

description: "Task list for the CI pipeline (GitHub Actions) of the entrePatasETurnos MCP server"
---

# Tasks: Continuous Integration and Image Publication

**Input**: Design documents from `specs/002-ci-github-actions/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Branch**: `002-ci-github-actions`. Every spec gets its own branch.

**Tests**: No automated test suite is requested for the workflow itself. Each story ends with **verification tasks** taken from [quickstart.md](./quickstart.md): actionlint, the pinning check, the smoke script locally, and real GitHub runs.

**Organization**: grouped by user story. US1, US2 and US3 are P1, US4 is P2, US5 is P3. Most stories edit the same file (`.github/workflows/ci.yaml`), so tasks in different stories are sequential even when the stories are logically independent.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on unfinished tasks)
- **[Story]**: US1–US5 from spec.md
- **Reference file**: `../entrePatasETurnosAPI/.github/workflows/ci.yml` (called **API ci.yml** below). Line numbers are from the version read on 2026-12-06.

## Reference facts

- Action pins, exact strings to use (research R2 and the plan's Technical Context):
  - `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`
  - `actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a # v7.0.1`
  - `actions/download-artifact@3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c # v8.0.1`
  - `docker/setup-buildx-action@37fe631027851001ddb9b187196cc803df7f5f0e # v4.3.0`
  - `docker/build-push-action@53b7df96c91f9c12dcc8a07bcb9ccacbed38856a # v7.3.0`
  - `docker/login-action@dbcb813823bdd20940b903addbd779551569679f # v4.6.0`
  - `astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2` (inputs `version`, `python-version`, `enable-cache`, `cache-dependency-glob`)
- Workflow-level `env`: `IMAGE_ARTIFACT: container-image`, `LOCAL_IMAGE: local/entrepataseturnos-mcp`.
- Security rules for every `run:` step:
  - values reach scripts only through `env:`, never `${{ }}` inside the script text;
  - start with `set -euo pipefail`;
  - never `set -x` where a credential is in the environment.

---

## Phase 1: Setup

- [X] T001 Confirm you're on branch `002-ci-github-actions` (`git branch --show-current`), and create the folder `.github/workflows/`

---

## Phase 2: Foundational (blocks US1's container check)

**Purpose**: the smoke script must be able to check an image that was already built, so CI checks the exact image it publishes (FR-006, FR-007, research R4).

- [X] T002 Edit `scripts/container-smoke-test.sh`:
  - add `SKIP_BUILD="${SKIP_BUILD:-0}"` next to the other settings, and document it in the header usage block: `SKIP_BUILD=1 use the existing local IMAGE instead of building it (CI)`;
  - in the `== build $IMAGE` section, if `SKIP_BUILD=1`, run `docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "  FAIL image $IMAGE not found locally (SKIP_BUILD=1)"; exit 1; }` and print `== using existing image $IMAGE (size …)` instead of building. Otherwise keep the current build.
- [X] T003 Edit `scripts/container-smoke-test.sh`: count passed checks. Add `PASSED=0` and increment it in `pass()`. Replace the final line with `echo "ALL CHECKS PASSED ($PASSED checks)"`, and, when `GITHUB_OUTPUT` is set, append `checks=$PASSED checks passed` to it (data-model §4).
- [X] T004 Verify locally (quickstart §2):
  - `docker build -t local/entrepataseturnos-mcp:test . && SKIP_BUILD=1 IMAGE=local/entrepataseturnos-mcp:test scripts/container-smoke-test.sh` → `ALL CHECKS PASSED (N checks)`, with no build step in the output;
  - `SKIP_BUILD=1 IMAGE=local/does-not-exist:x scripts/container-smoke-test.sh` → exits non-zero with "not found locally";
  - plain `scripts/container-smoke-test.sh` still builds and passes.

**Checkpoint**: the smoke script works in both modes.

---

## Phase 3: User Story 1 — Every change is checked automatically (Priority: P1) 🎯 MVP

**Goal**: pull requests and pushes get one box each for code checks, tests, image and container check. Nothing is ever published from a pull request.

**Independent Test**: open a pull request. Gate, Code checks, Tests, Docker image and Container check all pass, and the summary says `Publication | skipped (pull request)`. A failing test turns Tests red with counts.

- [X] T005 [US1] Create `.github/workflows/ci.yaml` with:
  - a header comment block in the style of API ci.yml lines 1–22. It must say: one job per stage; the image is built ONCE and checksummed at every hand-off; only `publish` and `deploy` get credentials; contract in `specs/002-ci-github-actions/`.
  - `name: CI`
  - `on:` `pull_request: branches: [main]`, `push: branches: [main]`, `workflow_dispatch:`
  - `permissions: contents: read`
  - `concurrency:` `group: ${{ github.workflow }}-${{ github.ref }}`, `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`, with the explanatory comment from API ci.yml lines 36–39
  - `env:` `IMAGE_ARTIFACT: container-image`, `LOCAL_IMAGE: local/entrepataseturnos-mcp`
- [X] T006 [US1] Add job `gate` (name `Publication gate`, `runs-on: ubuntu-latest`, `timeout-minutes: 5`, outputs `publish` and `reason`) to `.github/workflows/ci.yaml`. Copy the step "Decide whether this run publishes" verbatim from API ci.yml lines 64–85. It implements data-model §1 exactly: `publish=true` only when `REF == refs/heads/main` and `EVENT ∈ {push, workflow_dispatch}`; reason `published` / `skipped (pull request)` / `skipped (ref is not main)`; `EVENT` and `REF` passed through `env`. The configuration check comes in T014.
- [X] T007 [US1] Add job `checks` (name `Code checks`, `needs: gate`, `ubuntu-latest`, `timeout-minutes: 10`) to `.github/workflows/ci.yaml`. Steps:
  - checkout;
  - `astral-sh/setup-uv` with `version: "0.13.0"`, `python-version: "3.13"`, `enable-cache: true`, `cache-dependency-glob: uv.lock`;
  - `uv sync --locked`;
  - `uv run ruff check .`;
  - `uv run ruff format --check .`;
  - `uv run mypy`.
- [X] T008 [US1] Add job `test` (name `Tests`, `needs: gate`, `ubuntu-latest`, `timeout-minutes: 15`, output `verdict: ${{ steps.report.outputs.verdict }}`) to `.github/workflows/ci.yaml`. Steps:
  - checkout, setup-uv (same inputs as T007), `uv sync --locked`;
  - `uv run pytest --junitxml=reports/junit.xml`;
  - step `Report the test outcome` (`if: always()`, `id: report`): Python heredoc as in API ci.yml lines 142–164, but reading `reports/junit.xml`. Sum `tests`, `failures`, `errors` and `skipped` over every `<testsuite>` element (`root.iter("testsuite")`). Print `verdict=not reached` if the file is missing, else `verdict=passed (…)` or `verdict=FAILED (…)` with `N tests, F failures, E errors[, S skipped]` (data-model §2).
- [X] T009 [US1] Add job `image` (name `Docker image`, `needs: [checks, test]`, `ubuntu-latest`, `timeout-minutes: 20`, outputs `sha256` and `local_tag`) to `.github/workflows/ci.yaml`. Steps:
  - checkout;
  - `docker/setup-buildx-action`;
  - `docker/build-push-action` with `context: .`, `file: Dockerfile`, `platforms: linux/amd64`, `push: false`, `tags: ${{ env.LOCAL_IMAGE }}:${{ github.sha }}`, `outputs: type=docker,dest=/tmp/image.tar`;
  - step `Checksum the image` (`id: export`): `ls -lh /tmp/image.tar`, then write `sha256=$(sha256sum …)` and `local_tag=${LOCAL_IMAGE}:${SHA}` (via `env`) to `$GITHUB_OUTPUT`;
  - `actions/upload-artifact` with `name: ${{ env.IMAGE_ARTIFACT }}`, `path: /tmp/image.tar`, `if-no-files-found: error`, `retention-days: 1`, keeping the comment from API ci.yml lines 311–313.
- [X] T010 [US1] Add job `container-check` (name `Container check`, `needs: image`, `ubuntu-latest`, `timeout-minutes: 15`, output `checks`) to `.github/workflows/ci.yaml`. Steps:
  - checkout (for the script);
  - `actions/download-artifact` (`name: ${{ env.IMAGE_ARTIFACT }}`, `path: /tmp`);
  - step `Verify the image is the one this run built`, the same logic as API ci.yml lines 341–352, with `EXPECTED: ${{ needs.image.outputs.sha256 }}`;
  - `docker load -i /tmp/image.tar`;
  - step `Run the hardened container check` (`id: smoke`) with env `SKIP_BUILD: "1"`, `IMAGE: ${{ needs.image.outputs.local_tag }}`, `HOST_PORT: "18000"`, running `scripts/container-smoke-test.sh`. That script writes `checks=` to `$GITHUB_OUTPUT` (T003).
- [X] T011 [US1] Add job `summary` (name `Summary`, `needs: [gate, checks, test, image, container-check]`, `if: always()`, `ubuntu-latest`, `timeout-minutes: 5`) to `.github/workflows/ci.yaml`, based on API ci.yml lines 574–689. Pass the results and outputs through `env`. Write `### Pipeline` with these rows:
  - `Code checks`: `stage(CHECKS_RESULT, "passed")`;
  - `Tests`: `TEST_VERDICT or stage(TEST_RESULT, "passed")`;
  - `Docker image`: `stage(IMAGE_RESULT, "built")`;
  - `Container check`: `stage(CONTAINER_RESULT, CONTAINER_CHECKS or "passed")`;
  - `Publication`: `GATE_PUBLISH == 'false'` → `PUBLICATION_REASON`; `GATE_RESULT == 'failure'` → `FAILED (publishing configuration)`; otherwise `not reached`. US2 extends this row.

  The `stage()` helper returns the success detail only when the result is `success`, `FAILED` on `failure`, `cancelled`, and otherwise `not reached` (FR-018, G6).
- [X] T012 [US1] Verify `.github/workflows/ci.yaml` locally:
  - `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:latest -color` gives no findings;
  - `grep -nE '^\s*uses:' .github/workflows/ci.yaml | grep -vE '@[0-9a-f]{40} # v'` prints nothing (quickstart §1).

  Fix whatever they report.

**Checkpoint**: US1 is complete. After pushing the branch, a pull request run shows 5 green boxes plus Summary, with publication skipped (quickstart §3; checked in T024).

---

## Phase 4: User Story 3 — Publishing configuration is clear and checked early (Priority: P1)

**Goal**: a run that will publish fails in its first box, naming every missing setting, without printing values.

**Independent Test**: run the workflow manually on `main` with no settings. Publication gate fails within 1 minute with one line naming all 6 items.

- [X] T013 [US3] In job `gate` of `.github/workflows/ci.yaml`, add step `Check the publishing configuration` (`if: steps.decide.outputs.publish == 'true'`). Copy API ci.yml lines 87–113 verbatim (same 6 names: variables `DOCKERHUB_IMAGE`, `DEPLOY_REPOSITORY`, `DEPLOY_WORKFLOW`; secrets `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `DEPLOY_DISPATCH_TOKEN`). It tests emptiness only, never prints a value, and the error ends with "Set them under Settings -> Secrets and variables -> Actions."
- [X] T014 [US3] Re-run the T012 checks (actionlint and the pin grep) on `.github/workflows/ci.yaml`

**Checkpoint**: US3 is complete (verified on GitHub in T025).

---

## Phase 5: User Story 2 — Merges to main publish the exact image that was tested (Priority: P1)

**Goal**: on `main`, the checked image is pushed as `sha-<commit>` + `latest` (same digest), and an existing `sha-` tag is never pushed again.

**Independent Test**: merge to `main`. Both tags resolve to the digest printed in the summary. A re-run pushes nothing.

- [X] T015 [US2] Add job `publish` (name `Docker Hub`, `needs: [gate, image, container-check]`, `if: needs.gate.outputs.publish == 'true'`, `ubuntu-latest`, `timeout-minutes: 20`, outputs `digest`, `tags`, `image`, `revision_tag`) to `.github/workflows/ci.yaml`. Copy API ci.yml lines 323–410:
  - download the artifact;
  - verify the checksum against `needs.image.outputs.sha256`;
  - `docker/login-action` with `secrets.DOCKERHUB_USERNAME` / `secrets.DOCKERHUB_TOKEN`;
  - step `Tag and push` (`id: push`) unchanged: `revision="${DOCKERHUB_IMAGE}:sha-${SHA}"`, `moving="${DOCKERHUB_IMAGE}:latest"`. If `docker manifest inspect "$revision"` succeeds, read the digest with `docker buildx imagetools inspect … --format '{{.Manifest.Digest}}'`, check it matches `^sha256:[0-9a-f]{64}$`, emit a `::notice::`, push nothing and don't move `latest`. Otherwise tag both, push both, and read the digest from `RepoDigests`.

  Keep the immutability comment, adapted: drop the native-build sentence, keep "an existing revision tag is never pushed again" and the reason (the deployment's catch-up treats the newest tag as newest).
- [X] T016 [US2] Extend job `summary` in `.github/workflows/ci.yaml`:
  - add `publish` to `needs`;
  - make the `Publication` row follow API ci.yml lines 627–641: `published` if `PUBLISH_RESULT == success`, `FAILED` on failure, `FAILED (publishing configuration)` if the gate failed, the gate reason if `GATE_PUBLISH == 'false'`, else `not reached`.
- [X] T017 [US2] Re-run the T012 checks on `.github/workflows/ci.yaml`

**Checkpoint**: US1 + US2 + US3 are the P1 MVP: checked, configured and published.

---

## Phase 6: User Story 4 — A published image is handed to the deployment (Priority: P2)

**Goal**: after publishing, request a deployment from deployEntrePatasETurnos with the five-input contract (always on, decision Q1 = B).

**Independent Test**: after a publish, the summary reads `Deployment | requested`, and deployEntrePatasETurnos shows a `cd` run. Until D-101, that run fails with "not a deployable component".

- [X] T018 [US4] Add job `deploy` (name `Deployment handoff`, `needs: [gate, publish]`, `if: needs.gate.outputs.publish == 'true'`, `ubuntu-latest`, `timeout-minutes: 10`, `permissions: {}`, outputs `requested`, `target`, `handed_off`) to `.github/workflows/ci.yaml`. Copy API ci.yml lines 413–571 verbatim. That gives:
  - the step `Request a deployment` with env `GH_TOKEN`, `DEPLOY_REPOSITORY`, `DEPLOY_WORKFLOW`, `IMAGE: ${{ vars.DOCKERHUB_IMAGE }}`, `TAG: ${{ needs.publish.outputs.revision_tag }}`, `DIGEST`, `REVISION: ${{ github.sha }}`, `RUN_URL`;
  - the `jq -n` body with `ref: "main"` and the five inputs;
  - the loop that re-enables `"$DEPLOY_WORKFLOW"` and `watchdog.yml`, warning on failure;
  - up to 3 attempts retrying only `000|429|5??` (waits 5 s, then 15 s);
  - one `::error::` per status 401/403/404/422/other;
  - `requested=true`, `target` and `handed_off` written only on 204.

  Change the comment references from `specs/011-ci-trigger-cd/` to "entrePatasETurnosAPI specs/011-ci-trigger-cd (contract), and specs/002-ci-github-actions/contracts/deployment-handoff.md". Add one comment line: until deployEntrePatasETurnos has an `mcp` component (D-101), the dispatch returns 204 and the target's run refuses the image.
- [X] T019 [US4] Extend job `summary` in `.github/workflows/ci.yaml`: add `deploy` to `needs`, pass `DEPLOY_RESULT`, `DEPLOY_HANDED_OFF`, `DEPLOY_REPOSITORY`, `DEPLOY_WORKFLOW` and `SERVER_URL`, and add the `Deployment` row exactly as API ci.yml lines 646–663 (`requested` / `FAILED` / `cancelled` / `not requested (<reason>)` / `not reached`).
- [X] T020 [US4] Re-run the T012 checks on `.github/workflows/ci.yaml`

**Checkpoint**: US4 is complete.

---

## Phase 7: User Story 5 — One summary for the whole run (Priority: P3)

**Goal**: published runs show the image, tags and digest, plus a link to the deployment.

**Independent Test**: a published run's summary has the `Published image` and `Requested deployment` blocks. A pull request's summary has neither.

- [X] T021 [US5] In job `summary` of `.github/workflows/ci.yaml`:
  - pass `DOCKERHUB_IMAGE`, `IMAGE_TAGS: ${{ needs.publish.outputs.tags }}` and `IMAGE_DIGEST: ${{ needs.publish.outputs.digest }}`;
  - append the `### Published image` block (repository, tags, digest) when published, as in API ci.yml lines 674–678;
  - append the `### Requested deployment` block (image, digest, link `[<repo>](<server>/<repo>/actions/workflows/<workflow>)`) when requested, as in API ci.yml lines 680–688.
- [X] T022 [US5] Re-run the T012 checks on `.github/workflows/ci.yaml`

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T023 [P] Add a `## Continuous integration` section to `README.md`, before "Notes on the SDK":
  - the CI badge `![CI](https://github.com/<owner>/entrePatasETurnosMCP/actions/workflows/ci.yaml/badge.svg)`, with a note to replace `<owner>`;
  - the stage list (gate → checks ∥ tests → image → container check → Docker Hub → deployment handoff → summary);
  - what happens on a pull request vs on `main`;
  - the full "Repository configuration to create" table from `specs/002-ci-github-actions/contracts/repository-configuration.md`: 3 variables, 3 secrets, minimum permissions;
  - dependencies D-101 (an `mcp` component in deployEntrePatasETurnos) and D-102 (the Docker Hub repository);
  - in "3. Test", `SKIP_BUILD=1 IMAGE=… scripts/container-smoke-test.sh`.

  Add the README roadmap item "[x] CI: checks, tests, image, container check, publish, deployment handoff".
- [ ] T024 Push branch `002-ci-github-actions` and open a pull request against `main` **only after asking the user** (publishing to GitHub is outward-facing). Then check quickstart §3:
  - 5 green boxes, publish and deploy skipped, summary `skipped (pull request)`;
  - a deliberately failing test commit gives `FAILED (N tests, 1 failures, 0 errors)`, and is reverted afterwards;
  - a superseded run is cancelled.
- [ ] T025 With the user: before creating any setting, run the workflow manually on `main` and check that the gate fails within 1 minute naming all 6 items (quickstart §4). Then have the user create the 3 variables and 3 secrets (contracts/repository-configuration.md).
- [ ] T026 After the user merges, check quickstart §5–§6:
  - both tags have one digest, equal to the summary's;
  - a re-run reports "already published" and doesn't move `latest`;
  - `Deployment | requested`, and the deployEntrePatasETurnos run fails with "not a deployable component" until D-101.

  Record the results in the pull request.

---

## Dependencies & Execution Order

```text
Phase 1 ─► Phase 2 (script) ─► US1 (ci.yaml base) ─► US3 (gate config) ─► US2 (publish) ─► US4 (deploy) ─► US5 (summary blocks) ─► Polish
```

- Everything after Phase 2 edits `.github/workflows/ci.yaml`, so it runs strictly in order, even though US3 doesn't depend on US1's logic.
- **US3 is done before US2** because `publish` needs the credentials the configuration check guarantees.
- T023 (README) can be written any time after T005 ([P], different file).
- T024–T026 need GitHub and the user's go-ahead, so they come last.

### Parallel opportunities

- T002 and T003 edit the same script, so they run one after the other. T023 can run in parallel with any ci.yaml task.
- Inside the workflow, `checks` ∥ `test` run in parallel at **runtime** (by design, SC-002).

---

## Implementation Strategy

### MVP

Phases 1–2 + **US1**: every pull request is checked, and nothing is published. That's useful the moment it's merged, even before any secret exists.

### Incremental delivery

US1 (checks) → US3 (clear configuration errors) → US2 (publishing) → US4 (deployment handoff) → US5 (richer summary) → README and live verification.

### Notes

- Copy the API's `publish` and `deploy` jobs **verbatim** wherever the task says so. One contract, three producers.
- Never print a secret, never `set -x` in credential steps, never interpolate `${{ }}` into `run:` text.
- Pushing, opening the pull request, merging, and creating settings in GitHub are outward-facing: ask the user first.
