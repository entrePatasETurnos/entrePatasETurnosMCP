# Research: Continuous Integration and Image Publication

**Feature**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md) | **Date**: 2026-12-06

Reference pipeline: `entrePatasETurnosAPI/.github/workflows/ci.yml` (read 2026-12-06), plus its specs 010 (build/publish) and 011 (deployment handoff). Action pins were taken from that pipeline and from `entrePatasETurnosWEB/.github/workflows/ci.yaml`, so all three repositories run identical action versions.

---

## R1. Job layout

- **Decision**: Seven jobs, one box per stage, mirroring the API with the native stage replaced:

  ```text
  gate ─┬─ checks ─┐
        └─ test  ──┴─ image ── container-check ─┬─ publish ── deploy
                                                └──────────────────────── summary (always)
  ```

  | Job | Box name | Replaces in API |
  |---|---|---|
  | `gate` | Publication gate | same |
  | `checks` | Code checks | (new: lint, format, types) |
  | `test` | Tests | same |
  | `image` | Docker image | `native` + `image` |
  | `container-check` | Container check | (new: hardened smoke test) |
  | `publish` | Docker Hub | same |
  | `deploy` | Deployment handoff | same |
  | `summary` | Summary | same, two rows renamed |

- **Rationale**: Same mental model as the API (each stage gets its own pass/fail box). `checks` and `test` run in parallel because neither needs the other's output. That keeps pull-request feedback fast (SC-002). The native stage existed only because Quarkus compiles to a native executable. Here the Dockerfile's own multi-stage build installs from `uv.lock`, so the image job builds directly from source.
- **Alternatives considered**:
  - Checks and tests in one job: fewer boxes, but a lint failure would hide whether tests pass. Rejected.
  - Building the image inside `container-check` (the smoke script can build): then the checked image wouldn't be the image that is published (FR-006). Rejected; the script gets a "use this image, don't build" mode (R4).

## R2. Python toolchain on the runner

- **Decision**: Use `astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2` with `version: "0.13.0"` (the uv used to create `uv.lock`), `python-version: "3.13"`, `enable-cache: true` and `cache-dependency-glob: uv.lock`. Then `uv sync --locked` (it fails if `uv.lock` is out of date with `pyproject.toml`).
- **Rationale**: One action provides both uv and the interpreter, and the cache is keyed on the lockfile, the same idea as the API's `cache: maven`. `--locked` makes CI refuse a lockfile that doesn't match `pyproject.toml`, so what is tested is what the image installs (the Dockerfile uses `uv sync --frozen`).
- **Pin source**: `git ls-remote --tags https://github.com/astral-sh/setup-uv.git` on 2026-12-06 gives `refs/tags/v10.4.2 → 36300bab3f61b84e19f32b6bd26b7897f3c7e951`. Its inputs (`version`, `python-version`, `enable-cache`, `cache-dependency-glob`) were read from `action.yml` at that commit.
- **Alternatives considered**: `actions/setup-python` + `pip install uv`: two steps and a pip download that isn't pinned by hash. Rejected.

## R3. Test verdict

- **Decision**: `uv run pytest --junitxml=reports/junit.xml`. An `if: always()` step parses the XML (`<testsuites>/<testsuite tests failures errors skipped>`) with Python's stdlib and outputs `verdict=passed (N tests, F failures, E errors[, S skipped])`, `FAILED (…)` or `not reached`. That's the same wording as the API.
- **Rationale**: FR-004 requires counts taken from what the run produced, not from the step's exit code.

## R4. Build once, check that image, publish that image

- **Decision**:
  - `image` job: `docker/build-push-action` with `platforms: linux/amd64`, `push: false`, `tags: local/entrepataseturnos-mcp:${{ github.sha }}`, `outputs: type=docker,dest=/tmp/image.tar`. Then `sha256sum` is written as a job output, and the tarball is uploaded as artifact `container-image` with 1-day retention.
  - `container-check` job: checks out the source (for the script), downloads the tarball, **re-verifies the checksum**, runs `docker load`, then runs `scripts/container-smoke-test.sh` with `SKIP_BUILD=1 IMAGE=<loaded tag>`.
  - `publish` job: downloads the tarball, re-verifies the checksum, loads it, and tags and pushes as in the API.
- **Script change**: `scripts/container-smoke-test.sh` gets `SKIP_BUILD=1`. It then requires `IMAGE` to exist locally (`docker image inspect`) and skips `docker build`. The default behavior is unchanged for local use.
- **Rationale**: FR-006 and FR-007: the image that passed the hardened check is byte-for-byte the one published. Each hand-off between jobs is checksummed, because each job runs on a fresh machine.

## R5. Publication (unchanged from the API)

- **Decision**: Copy the API `publish` job: a `docker/login-action` login; `sha-${SHA}` and `latest`; if `docker manifest inspect sha-…` succeeds, don't push and don't move `latest`, and report the existing digest; otherwise tag, push both, and read the digest back from `RepoDigests`. Outputs: `digest`, `tags`, `image`, `revision_tag`.
- **Rationale**: FR-009, FR-010, SC-005. The API learned from a real incident (`sha-f354264`, 2026-10-05) that immutable tags matter to the deployment's downgrade guard. Our image *is* reproducible-ish (locked deps), but tags must stay immutable anyway: deployEntrePatasETurnos treats the newest published `sha-` tag as newest.

## R6. Deployment handoff (unchanged from the API, always on)

- **Decision**: Copy the API `deploy` job verbatim:
  - `permissions: {}`;
  - a `workflow_dispatch` to `${DEPLOY_REPOSITORY}/actions/workflows/${DEPLOY_WORKFLOW}` with the five inputs `image`, `tag`, `digest`, `revision`, `run_url`, built with `jq`;
  - re-enabling `cd.yaml` and `watchdog.yml` there (warn only);
  - up to 3 attempts on `000|429|5xx` with 5 s then 15 s waits;
  - one error message per cause for `401`, `403`, `404` and `422`.

  Only the image name differs, and it comes from the variable.
- **Known outcome until D-101 lands**: deployEntrePatasETurnos's `signal` job refuses an unknown image *after* accepting the dispatch. So GitHub returns **204** here, and the refusal shows up as a failed run **in the deploy repository**, not in this pipeline. This corrects the spec's guess (US4-AS5) that the handoff stage itself would fail. With `workflow_dispatch`, the target validates only that the inputs are *declared* (they are), and the component check runs inside the target workflow. The plan records this, and `spec.md` US4-AS5 is updated to match.
- **Rationale**: Decision Q1 = B (same as the API). Copying the job keeps one contract for three producers.

## R7. Configuration and the gate

- **Decision**: Repository variables `DOCKERHUB_IMAGE`, `DEPLOY_REPOSITORY`, `DEPLOY_WORKFLOW`, and repository secrets `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `DEPLOY_DISPATCH_TOKEN`, all checked for emptiness in `gate` only when publishing. No value is ever printed (FR-015).
- **Decision Q2 = B**: repository level, no GitHub environment, the same as the API and WEB.

## R8. Supply-chain hygiene

- **Decision**:
  - Every `uses:` is pinned to a 40-character commit SHA with a version comment (FR-020).
  - Workflow-level `permissions: contents: read`; `deploy` has `permissions: {}`.
  - Every untrusted value (`github.ref`, `github.event_name`, outputs) reaches scripts through `env:`, never through `${{ }}` inside `run:`.
  - Pull requests from forks get no secrets (GitHub default for `pull_request`); the gate never publishes on `pull_request`.
- **Rationale**: FR-002, FR-005, FR-011, SC-006.

## R9. Validating the workflow before merging

- **Decision**: Check the workflow locally with `actionlint` run from its container image (`docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:latest -color`), as a quickstart step, not a CI dependency. Then do a real pull request (no secrets needed) and a real push to `main`.
- **Alternatives considered**: `act` (runs workflows locally): heavy, and diverges from the hosted runners on Docker-in-Docker. Rejected.
