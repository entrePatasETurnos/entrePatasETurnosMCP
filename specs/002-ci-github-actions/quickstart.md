# Quickstart: Validate the CI Pipeline

Expected behavior is in [contracts/ci-pipeline.md](./contracts/ci-pipeline.md). This guide only says how to check it.

## 1. Lint the workflow locally (no GitHub needed)

```sh
docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:latest -color
```

Expected: no findings for `.github/workflows/ci.yaml`.

Also check that every action is pinned to a commit:

```sh
grep -nE '^\s*uses:' .github/workflows/ci.yaml | grep -vE '@[0-9a-f]{40} # v' && echo "UNPINNED" || echo "all pinned"
```

## 2. Smoke script in "use this image" mode (as CI runs it)

```sh
docker build -t local/entrepataseturnos-mcp:test .
SKIP_BUILD=1 IMAGE=local/entrepataseturnos-mcp:test scripts/container-smoke-test.sh
```

Expected: `ALL CHECKS PASSED`, and no "build" step in the output. With `IMAGE` pointing to a missing tag, the script stops with an error.

## 3. Pull request run (no settings needed)

1. Push a branch and open a pull request against `main`.
2. Expected boxes:
   - Publication gate ✓, Code checks ✓, Tests ✓, Docker image ✓, Container check ✓;
   - Docker Hub and Deployment handoff **skipped**.
3. Summary: `Publication | skipped (pull request)` and `Deployment | not requested (pull request)`.
4. Push a commit with a failing test: Tests ✗ with `FAILED (N tests, 1 failures, 0 errors)`, and Docker image "not reached".
5. Push twice quickly: the first run is cancelled.

## 4. Missing configuration

Before creating any setting, run the workflow manually on `main` (Actions → CI → Run workflow).

Expected: **Publication gate** fails within 1 minute with one line naming all 6 missing items. No other box runs past it, and no value is printed.

## 5. Configure, then publish

1. Create the 3 variables and 3 secrets from [contracts/repository-configuration.md](./contracts/repository-configuration.md).
2. Merge the pull request (push to `main`).
3. Expected:
   - every box ✓;
   - the summary shows `Publication | published`, the repository, tags `sha-<sha>, latest` and a digest;
   - `docker buildx imagetools inspect entrepataseturnos/entrepataseturnos-mcp:sha-<sha>` and `…:latest` show that **same** digest.
4. Re-run the same workflow run: `Docker Hub` notes "already published", pushes nothing, and `latest` is unchanged.

## 6. Deployment handoff

- Expected here: `Deployment | requested`, with a link to deployEntrePatasETurnos runs.
- Expected there, until D-101 is done: a `cd` run that fails with "refusing a handoff for 'entrepataseturnos/entrepataseturnos-mcp' — not a deployable component".
- Expected there after D-101: a green deployment of the new pin.
