# Data Model: Continuous Integration and Image Publication

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-06

A pipeline has no database. Its "data" is what one job hands to the next: job outputs, artifacts and the settings it reads.

---

## 1. Publication decision (`gate` outputs)

| Field | Values | Rule (FR-002) |
|---|---|---|
| `publish` | `true` / `false` | `true` only when `ref == refs/heads/main` AND event ∈ {`push`, `workflow_dispatch`} |
| `reason` | `published` / `skipped (pull request)` / `skipped (ref is not main)` | Explains `publish` in the summary |

Truth table:

| Event | Ref | publish | reason |
|---|---|---|---|
| `pull_request` | any | false | skipped (pull request) |
| `push` | `refs/heads/main` | true | published |
| `workflow_dispatch` | `refs/heads/main` | true | published |
| `workflow_dispatch` | other branch | false | skipped (ref is not main) |

Inputs: `github.event_name` and `github.ref` only, passed through `env`.

## 2. Test verdict (`test` outputs)

| Field | Format |
|---|---|
| `verdict` | `passed (N tests, F failures, E errors[, S skipped])`, `FAILED (…)`, or `not reached` (no report file) |

Source: `reports/junit.xml` written by pytest.

## 3. Built image (`image` outputs + artifact)

| Field | Value |
|---|---|
| artifact name | `container-image` (retention 1 day) |
| file | `image.tar` (docker-format tarball, one image, tag `local/entrepataseturnos-mcp:<sha>`) |
| `sha256` | SHA-256 of `image.tar` |
| `local_tag` | `local/entrepataseturnos-mcp:<sha>` |

**Rule (FR-006)**: every consumer (`container-check`, `publish`) recomputes the SHA-256 after download and stops on a mismatch.

## 4. Container check (`container-check` outputs)

| Field | Value |
|---|---|
| `checks` | count of passed checks from the smoke script, e.g. `18 checks passed` |

## 5. Published image (`publish` outputs)

| Field | Example | Notes |
|---|---|---|
| `image` | `entrepataseturnos/entrepataseturnos-mcp` | from variable `DOCKERHUB_IMAGE` |
| `revision_tag` | `sha-<40 hex>` | immutable |
| `digest` | `sha256:<64 hex>` | read back from the registry |
| `tags` | `sha-…, latest` or `sha-… (already published)` | display only, never parsed |

State transitions of `sha-<commit>`:

```text
absent ──push──► published (latest moves with it)
published ──re-run──► published (unchanged; latest NOT moved; existing digest reported)
```

## 6. Deployment handoff (`deploy` outputs)

| Field | Value |
|---|---|
| `requested` | `true` only after HTTP 204 |
| `target` | `<DEPLOY_REPOSITORY> / <DEPLOY_WORKFLOW>` |
| `handed_off` | `<image>:<revision_tag>` |

Payload: see [contracts/deployment-handoff.md](./contracts/deployment-handoff.md).

## 7. Repository configuration

See [contracts/repository-configuration.md](./contracts/repository-configuration.md). 3 variables and 3 secrets, all required only on publishing runs.

## 8. Summary rows

| Row | Source | Possible values |
|---|---|---|
| Code checks | `checks.result` | passed / FAILED / cancelled / not reached |
| Tests | `test.outputs.verdict`, else `test.result` | as in §2 |
| Docker image | `image.result` | built / FAILED / … |
| Container check | `container-check.outputs.checks`, else result | `N checks passed` / FAILED / … |
| Publication | `publish.result`, `gate.*` | published / FAILED / FAILED (publishing configuration) / skipped (…) / not reached |
| Deployment | `deploy.result`, `gate.*` | requested / FAILED / cancelled / not requested (…) / not reached |

**Rule (FR-018)**: a row says "passed", "built", "published" or "requested" only if that job's result is `success`.
