# Contract: Deployment Handoff

The authoritative contract is entrePatasETurnosAPI `specs/011-ci-trigger-cd/contracts/deployment-handoff-contract.md` §C2. This file states how this pipeline uses it. No change to the contract is made.

## Request

`POST https://api.github.com/repos/${DEPLOY_REPOSITORY}/actions/workflows/${DEPLOY_WORKFLOW}/dispatches`, authenticated with `DEPLOY_DISPATCH_TOKEN`.

```json
{
  "ref": "main",
  "inputs": {
    "image":    "entrepataseturnos/entrepataseturnos-mcp",
    "tag":      "sha-<40-hex commit>",
    "digest":   "sha256:<64 hex>",
    "revision": "<40-hex commit>",
    "run_url":  "https://github.com/<owner>/entrePatasETurnosMCP/actions/runs/<id>"
  }
}
```

All values are strings built with `jq --arg`, never by string concatenation.

## Before dispatching

`PUT …/actions/workflows/{cd.yaml,watchdog.yml}/enable` keeps the deployment's schedules alive. A failure is a `::warning::` only.

## Responses

| Status | Meaning | Action |
|---|---|---|
| 204 | accepted | `requested=true` |
| 000 / 429 / 5xx | transient | retry, at most 3 attempts total (waits 5 s, 15 s) |
| 401 | token invalid / revoked / expired | fail, message names `DEPLOY_DISPATCH_TOKEN` |
| 403 | token lacks Actions: write on the target | fail with that message |
| 404 | no such workflow / repository (or token can't see it) | fail with that message |
| 422 | target doesn't declare the five inputs | fail with that message |

The response body is never printed.

## After a 204

The deployment repository validates the image against its own component list. Until it has an `mcp` component (D-101), its run fails with "not a deployable component". This pipeline's run still reads "Deployment: requested", and the summary links to the deployment repository's runs.
