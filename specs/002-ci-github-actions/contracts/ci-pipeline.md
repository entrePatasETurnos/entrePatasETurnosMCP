# Contract: CI Pipeline (`.github/workflows/ci.yaml`)

## Triggers

| Event | Branches | Effect |
|---|---|---|
| `pull_request` | target `main` | check, test, build, container check; **never** publish |
| `push` | `main` | everything, including publish and deploy |
| `workflow_dispatch` | any (publishes only on `main`) | as `push` when on `main` |

## Global settings

- `permissions: contents: read` (workflow level); `deploy` overrides with `permissions: {}`.
- `concurrency: group: ${{ github.workflow }}-${{ github.ref }}`, `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`.
- Every `uses:` is pinned to a full commit SHA with a `# vX.Y.Z` comment.

## Jobs

| Job id | Name (UI box) | needs | runs when | timeout | credentials |
|---|---|---|---|---|---|
| `gate` | Publication gate | — | always | 5 min | reads presence only (never values) |
| `checks` | Code checks | gate | always | 10 min | none |
| `test` | Tests | gate | always | 15 min | none |
| `image` | Docker image | checks, test | after both pass | 20 min | none |
| `container-check` | Container check | image | after image | 15 min | none |
| `publish` | Docker Hub | gate, image, container-check | `needs.gate.outputs.publish == 'true'` | 20 min | Docker Hub |
| `deploy` | Deployment handoff | gate, publish | `needs.gate.outputs.publish == 'true'` | 10 min | dispatch token only |
| `summary` | Summary | all | `always()` | 5 min | none |

## Job behavior

- **gate**: decides `publish`/`reason` (data-model §1). When publishing, it fails if any of the 6 settings is empty, with `::error::this run publishes but is missing: <names>`.
- **checks**: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`.
- **test**: `uv sync --locked`, `uv run pytest --junitxml=reports/junit.xml`; `if: always()` verdict step.
- **image**: Buildx build of `Dockerfile` for `linux/amd64` → `/tmp/image.tar`; output `sha256`; upload artifact `container-image`.
- **container-check**: checkout, download, verify sha256, `docker load`, `SKIP_BUILD=1 IMAGE=local/entrepataseturnos-mcp:<sha> scripts/container-smoke-test.sh`.
- **publish**: download, verify sha256, login, then tag and push `sha-<sha>` + `latest` unless `sha-<sha>` already exists (then report the existing digest, push nothing).
- **deploy**: `workflow_dispatch` to the deployment repository per [deployment-handoff.md](./deployment-handoff.md).
- **summary**: writes the table from data-model §8 to the job summary.

## Guarantees

| # | Guarantee | Spec |
|---|---|---|
| G1 | A `pull_request` run never runs `publish` or `deploy` | FR-002, SC-001 |
| G2 | The published image's tarball checksum equals the one built and checked in the same run | FR-006, SC-003 |
| G3 | `sha-<commit>` is pushed at most once, ever | FR-010, SC-005 |
| G4 | No credential value is printed; nothing runs `set -x` with a credential in the environment | FR-015, SC-006 |
| G5 | Missing configuration fails `gate` (first box) on publishing runs | FR-015, SC-004 |
| G6 | Summary rows claim success only for jobs whose result is `success` | FR-018 |
