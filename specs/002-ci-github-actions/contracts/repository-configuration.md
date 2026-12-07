# Contract: Repository Configuration (what you create in GitHub)

Where: this repository → **Settings → Secrets and variables → Actions**. Everything is **repository level** (decision Q2 = B, same as entrePatasETurnosAPI and entrePatasETurnosWEB). There's no GitHub environment.

None of these are needed for pull requests. The `gate` job requires all six only on runs that publish (push or manual run on `main`).

## Variables (tab "Variables" → "New repository variable")

| Name | Value | Used by |
|---|---|---|
| `DOCKERHUB_IMAGE` | `entrepataseturnos/entrepataseturnos-mcp` | gate, publish, deploy, summary |
| `DEPLOY_REPOSITORY` | `entrePatasETurnos/deployEntrePatasETurnos` | gate, deploy, summary |
| `DEPLOY_WORKFLOW` | `cd.yaml` | gate, deploy, summary |

## Secrets (tab "Secrets" → "New repository secret")

| Name | Value | Minimum permission | Used by |
|---|---|---|---|
| `DOCKERHUB_USERNAME` | Docker Hub account that owns `entrepataseturnos/*` | — | publish |
| `DOCKERHUB_TOKEN` | Docker Hub → Account settings → Personal access tokens → New | **Read & Write** (Delete not needed) | publish |
| `DEPLOY_DISPATCH_TOKEN` | GitHub → Settings → Developer settings → Fine-grained tokens → New | Repository access: **only** `deployEntrePatasETurnos`. Repository permissions: **Actions: Read and write** (Metadata: Read is added automatically). Nothing else. | deploy |

Notes:
- You can reuse the API repository's Docker Hub token and dispatch token values (copy them; GitHub never shares repository secrets across repositories). If you prefer one token per producer, create a second fine-grained token with the same single permission.
- A fine-grained token expires. When it does, the `deploy` job fails with "credential … is invalid, revoked, or EXPIRED". Renew it and update the secret; nothing in the code changes.
- `Actions: Read and write` on the deployment repository can only start and enable workflows. It can't change that repository's code, which is why `workflow_dispatch` is used rather than `repository_dispatch` (research R6).

## Outside GitHub settings

| Item | Where | Why |
|---|---|---|
| Docker Hub repository `entrepataseturnos/entrepataseturnos-mcp` | Docker Hub (create it, or let the first push create it if the account allows) | D-102 |
| An `mcp` component in deployEntrePatasETurnos `cd.yaml` + manifests | deployEntrePatasETurnos | D-101; until then deployments of this image fail in that repository |
