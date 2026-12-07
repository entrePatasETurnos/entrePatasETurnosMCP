# Feature Specification: Continuous Integration and Image Publication

**Feature Branch**: `002-ci-github-actions`

**Created**: 2026-12-06

**Status**: Draft

**Input**: User description: "Generate a ci.yaml for github actions. Very similar to entrePatasETurnosAPI. Show me the actions environment that I have to create."

> **Note on scope**: The user named GitHub Actions as the CI platform, and the sibling pipeline in entrePatasETurnosAPI (`.github/workflows/ci.yml`, specs 010 and 011 there) as the model. Those are constraints on the delivery, not implementation choices. This spec keeps that pipeline's stages, its "publish only from main" gate, its "build once, publish exactly that image" rule and its run summary. The API's native-compilation stage has no counterpart here: this server is interpreted and ships as a regular container image.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Every change is checked automatically (Priority: P1)

A developer opens a pull request against `main`, or pushes to it. Without doing anything else, they get a clear pass/fail verdict for each stage: code checks, tests, image build and the hardened-container check. On a pull request, nothing is published.

**Why this priority**: This is the safety net for everything else. A broken change must be visible before it is merged, and a pull request must never be able to publish or deploy.

**Independent Test**: Open a pull request with a deliberately failing test: the run is red, the test stage says how many tests failed, and publication reads "skipped (pull request)". Fix the test: the run turns green, and still nothing is published.

**Acceptance Scenarios**:

1. **Given** a pull request against `main`, **When** it is opened or updated, **Then** the pipeline runs the code checks, the full test suite, the image build and the hardened-container check, and reports each stage separately.
2. **Given** a pull request, **When** the pipeline finishes, **Then** nothing is published or deployed, and the summary says publication was skipped because it is a pull request.
3. **Given** a failing test, **When** the pipeline runs, **Then** the run fails, and the summary gives the number of tests run and failed, taken from the test results themselves.
4. **Given** a newer push to the same pull request, **When** an older run is still in progress, **Then** the older run is cancelled.
5. **Given** a pull request from a fork, **When** the pipeline runs, **Then** it has no access to any publishing or deployment credential.

---

### User Story 2 - Merges to main publish the exact image that was tested (Priority: P1)

A change lands on `main`. The pipeline builds the image once, checks it hardened, and publishes that same image to the container registry. It gets two names: an immutable one tied to the commit, and a moving "latest" one.

**Why this priority**: Deployment needs a trustworthy, traceable image. "The published image is the one that was tested" is the core promise of the pipeline.

**Independent Test**: Merge a change. The registry then shows `sha-<commit>` and `latest` pointing to the same image digest, and that digest matches the one in the run summary.

**Acceptance Scenarios**:

1. **Given** a push to `main` (or a manual run on `main`), **When** all checks pass, **Then** the image is published as `sha-<full commit sha>` and `latest`, both naming one digest.
2. **Given** the image was built in an earlier stage, **When** the publish stage receives it, **Then** the publish stage checks the image's checksum and refuses an image different from the one that was built and tested.
3. **Given** `sha-<commit>` is already published (for example, the run is re-run), **When** the publish stage runs, **Then** it does not overwrite that tag and does not move `latest`. It reports the existing digest instead.
4. **Given** a push to any branch other than `main`, **When** the pipeline runs, **Then** nothing is published.
5. **Given** two merges in quick succession, **When** both pipelines run, **Then** publications happen one at a time and `latest` ends on the newest commit.

---

### User Story 3 - Publishing configuration is clear and checked early (Priority: P1)

The repository owner sets up, once, the settings and credentials the pipeline needs. The pipeline tells them exactly which ones are missing, by name, before doing any expensive work, and never prints their values.

**Why this priority**: The user asked explicitly to be shown what has to be created. A pipeline that fails late or obscurely on a missing credential wastes time and invites guessing.

**Independent Test**: On a fresh repository with no settings, push to `main`. The first stage fails within a minute, listing every missing setting by name. Add them, re-run: the pipeline gets past that stage.

**Acceptance Scenarios**:

1. **Given** a run that would publish, **When** any required setting or credential is missing, **Then** the run fails in its first stage with one message naming every missing item, and no value is ever printed.
2. **Given** a pull request, **When** settings are missing, **Then** the run still checks and tests normally, because a pull request needs none of them.
3. **Given** the README or the feature docs, **When** the owner reads them, **Then** they find the complete list of settings and credentials, where to create each one, and the minimum permission each credential needs.

---

### User Story 4 - A published image is handed to the deployment (Priority: P2)

Once a new image is published, the pipeline asks the deployment repository (deployEntrePatasETurnos) to deploy it. It passes the image, the tag, the digest, the commit and a link to the run, using the same handoff contract the API and web pipelines use.

**Why this priority**: It completes the path from merge to running server. It depends on the deployment repository knowing how to deploy this image (see FR-016), which is outside this repository.

**Independent Test**: After a publish, the deployment repository shows a deployment run for the MCP image, and this run's summary reads "Deployment: requested" with a link there.

**Acceptance Scenarios**:

1. **Given** a successful publication, **When** the handoff stage runs, **Then** it requests a deployment in deployEntrePatasETurnos with the image, tag, digest, commit and run link.
2. **Given** the request is refused, **When** the handoff fails, **Then** the message says which cause it is, each with its own wording: expired or invalid credential, missing permission, unknown target workflow, or a target that does not accept the inputs.
3. **Given** a temporary failure (network, rate limit, server error), **When** the handoff runs, **Then** it retries a bounded number of times before failing.
4. **Given** no publication happened, **When** the pipeline ends, **Then** no deployment is requested.
5. **Given** deployEntrePatasETurnos does not yet deploy the MCP image, **When** the handoff runs, **Then** the request is accepted here ("Deployment: requested"), and the deployment repository's own run fails with "not a deployable component". The image stays published. (The target checks the image inside its workflow, after accepting the dispatch; see research R6.)

---

### User Story 5 - One summary for the whole run (Priority: P3)

Anyone who opens a run sees one table with the outcome of every stage: checks, tests, image, container check, publication and deployment. Published runs also show the image name, its tags and its digest.

**Why this priority**: Convenience and traceability. Everything is also visible stage by stage without it.

**Independent Test**: Open any run. The summary table lists every stage, and each one says "passed", "FAILED", "not reached", "skipped (reason)" or similar. A stage never claims success it did not reach.

**Acceptance Scenarios**:

1. **Given** any run, **When** it finishes, **Then** the summary shows every stage's outcome, and stages that never ran say "not reached".
2. **Given** a published run, **When** it finishes, **Then** the summary shows the registry repository, the tags and the digest.

---

### Edge Cases

- The run is re-run for a commit that is already published: the immutable tag is not pushed again and `latest` is not moved (US2-AS3).
- A pull request changes the pipeline file itself to try to publish: publication is decided only by the event and the branch, and pull-request runs have no credentials (FR-005, FR-007).
- A branch name or commit message contains shell metacharacters: these values are never used to decide anything, and are handled only as data.
- The registry is unreachable during publish: the publish stage fails, deployment is not requested, and the summary says so.
- The container check fails, for example because the image no longer starts on a read-only filesystem: nothing is published.
- The deployment repository does not yet know the MCP image: the handoff is accepted, and the deployment repository's run fails with "not a deployable component". The image remains published (see FR-016, D-101).
- A credential expires: the run fails with a message saying which credential to renew, without printing it.

## Requirements *(mandatory)*

### Functional Requirements

#### Triggers and gate

- **FR-001**: The pipeline MUST run on every pull request against `main`, on every push to `main`, and on manual request.
- **FR-002**: Publication and deployment MUST happen only for a push to `main` or a manual run on `main`. This decision MUST be made in one place, and MUST be based only on the event type and the branch, never on branch names, titles, commit messages or file contents.
- **FR-003**: Runs on `main` MUST be serialized, so that only one publishes at a time. Pull-request runs MUST cancel their own superseded runs.

#### Checks

- **FR-004**: Every run MUST check code style, static types and the full automated test suite, and MUST report the test counts (run, failed, errors) from the test results produced.
- **FR-005**: Code checks, tests, image build and the container check MUST run without any publishing or deployment credential.

#### Image

- **FR-006**: The container image MUST be built exactly once per run. Every later stage MUST use that same image, and MUST verify its checksum before using it.
- **FR-007**: Before publication, the built image MUST pass the hardened-container check that already exists in this repository (`scripts/container-smoke-test.sh`, feature 001). It covers: non-root user 10001, no secrets in layers, exit 2 on bad settings, read-only filesystem, no capabilities, `401` without a token (fail closed), healthy status, no tokens in logs, and a clean stop with exit 0.
- **FR-008**: The image MUST be built for the cluster's architecture (linux/amd64).

#### Publication

- **FR-009**: Publication MUST push the image under two tags: `sha-<full commit sha>` (immutable) and `latest`. Both MUST name the same digest, which MUST be read back from the registry, not predicted.
- **FR-010**: An already-published `sha-` tag MUST never be pushed again. In that case `latest` MUST NOT move, and the existing digest MUST be reported.
- **FR-011**: Only the publication stage MAY receive registry credentials.

#### Deployment handoff

- **FR-012**: After a successful publication, the pipeline MUST request a deployment from deployEntrePatasETurnos using the existing handoff contract. That means a workflow dispatch with exactly the inputs `image`, `tag`, `digest`, `revision` and `run_url`, the same contract the API pipeline uses.
- **FR-013**: The handoff MUST use a credential limited to starting workflows in the deployment repository, MUST have no other permission in this repository, MUST retry only transient failures (at most 3 attempts), and MUST report each refusal cause in its own words.
- **FR-014**: The handoff MUST also keep the deployment repository's scheduled workflows enabled, as the API pipeline does. A failure there MUST only be a warning.

#### Configuration and visibility

- **FR-015**: Before any build work, a run that will publish MUST check that every required setting and credential is present, and MUST fail with one message naming all missing items. Values MUST never be printed.
- **FR-016**: The deployment handoff MUST run on every publishing run, always on, exactly as in the API pipeline. Until deployEntrePatasETurnos can deploy the MCP image, every handoff is accepted here but fails in the deployment repository's run ("not a deployable component"). That is accepted (see Dependencies).
- **FR-017**: The pipeline settings and credentials MUST be stored at repository level, as in the API and web repositories: non-secret values as repository variables, and credentials as repository secrets. No GitHub environment is used.
- **FR-018**: Every run MUST end with one summary table of all stages, and published runs MUST list the image name, tags and digest. A stage MUST never be reported as successful unless it ran and succeeded.
- **FR-019**: The pipeline's required settings and credentials MUST be documented in this repository, with where to create each one and the minimum permission each credential needs.
- **FR-020**: Every third-party action the pipeline uses MUST be pinned to an exact version (commit), as in the API pipeline.

### Key Entities

- **Pipeline run**: one execution for one commit and one event; has a publication decision and the reason for it.
- **Built image**: the container image produced once per run, identified by its checksum, then later by its registry digest.
- **Published tags**: `sha-<commit>` (immutable, one per commit) and `latest` (moves to the newest published commit).
- **Repository settings**: non-secret values, such as the registry repository name, the deployment repository and the deployment workflow file.
- **Credentials**: the registry user and access token, and the deployment dispatch token.
- **Deployment handoff**: the request to deployEntrePatasETurnos carrying image, tag, digest, revision and run link.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of pull requests get a pass/fail verdict per stage without any manual action, and 0 pull-request runs publish or deploy.
- **SC-002**: A pipeline run on a pull request completes in under 10 minutes.
- **SC-003**: For every published commit, both tags resolve to the same digest, and that digest equals the one shown in the run summary.
- **SC-004**: A run with missing configuration fails within 1 minute, naming 100% of the missing items in a single message.
- **SC-005**: Re-running the pipeline for an already-published commit changes nothing in the registry: 0 tags are rewritten.
- **SC-006**: No pipeline log ever contains a credential value.
- **SC-007**: The owner can set up a new repository for publishing from the documentation alone, in under 15 minutes.

## Assumptions

- **Model pipeline**: entrePatasETurnosAPI `.github/workflows/ci.yml` (as of 2026-12-06), including its gate, artifact checksums, immutable `sha-` tags, deployment handoff and summary. Its native-compilation stage is dropped, because this project has no equivalent.
- **Registry**: Docker Hub. The image is published as `entrepataseturnos/entrepataseturnos-mcp`, following the naming of the api, web and site images (set through a repository setting, so it can change without editing the pipeline).
- **File name**: the user asked for `ci.yaml`. The workflow is `.github/workflows/ci.yaml` (the API uses `ci.yml`; both are equivalent to GitHub).
- **Runner**: GitHub-hosted Linux runners, which provide Docker, so the existing container check runs unchanged.
- **Branch model**: `main` is the only release branch.
- **Deployment contract**: the five-input handoff defined in entrePatasETurnosAPI `specs/011-ci-trigger-cd/contracts/deployment-handoff-contract.md §C2`, which deployEntrePatasETurnos validates.
- **Settings location**: repository-level variables and secrets, mirroring the API and web repositories (decided 2026-12-06).
- **Out of scope**: changes to deployEntrePatasETurnos (adding an MCP component, manifests, D-001 to D-006 from feature 001), image signing, vulnerability scanning, and multi-architecture images.

## Dependencies

- **D-101 Deploy component for MCP (deployEntrePatasETurnos)**: the deployment repository must add an `mcp` component (its profile, Deployment and image pin for `entrepataseturnos/entrepataseturnos-mcp`). It must also accept that image through its `workflow_dispatch` handoff. Until then, every handoff from this pipeline produces a failed run in deployEntrePatasETurnos, by decision (FR-016).
- **D-102 Docker Hub repository**: `entrepataseturnos/entrepataseturnos-mcp` exists, or the publishing account can create it on first push.

## Repository configuration to create

GitHub → this repository → **Settings → Secrets and variables → Actions**. Values are examples; the API repository holds the reference values.

| Kind | Name | Example value | Purpose |
|---|---|---|---|
| Variable | `DOCKERHUB_IMAGE` | `entrepataseturnos/entrepataseturnos-mcp` | Registry repository the image is published to |
| Variable | `DEPLOY_REPOSITORY` | `<owner>/deployEntrePatasETurnos` | Repository that deploys the image |
| Variable | `DEPLOY_WORKFLOW` | `cd.yaml` | Workflow file started in that repository |
| Secret | `DOCKERHUB_USERNAME` | Docker Hub account name | Registry login |
| Secret | `DOCKERHUB_TOKEN` | Docker Hub personal access token, scope **Read & Write** | Registry login (push) |
| Secret | `DEPLOY_DISPATCH_TOKEN` | Fine-grained GitHub token: **only** repository deployEntrePatasETurnos, permission **Actions: Read and write** (plus the default Metadata: Read) | Starts the deployment workflow |
