# Lam Research POC demo build

Master source for the Lam demo: the Dataverse build on forge-lam (https://forge-lam.crm.dynamics.com),
the Azure integration service, the seed and reset pack, the MyLam portal, the runbook and the decks.

| Folder | What it holds |
|---|---|
| `integration/` | Integration service (Azure Container Apps): SAP / Kinaxis / Workday simulations, agents, demo reset |
| `webresources/lam_/` | Web resources (record pages, ribbon pop-ups, Scenario consoles) |
| `provision/` | Schema, seed data, reset-pack builder, web resource publisher |
| `infra/` | Container app deployment (`deploy.ps1`) |
| `agents/`, `functions/`, `data/` | Agent definitions and evals, functions, seed source data |
| `0*-*.md` | Storyline, architecture, build plan, data model, runbook (`07-Demo-Runbook.md`) |
| `*.pptx` | Decks, stored with Git LFS |

## Deploying to forge: push to `main`

GitHub Actions ([.github/workflows/forge-sync.yml](.github/workflows/forge-sync.yml)) keeps forge in line with `main`.
Every push to `main` deploys what changed:

| You changed | What runs |
|---|---|
| `webresources/**` | The changed web resources are uploaded and published |
| `integration/**`, `agents/**`, `infra/main.bicep`, `infra/deploy.ps1`, `infra/pack_code.py` | The integration service is redeployed (`infra/deploy.ps1`), then `/health` is checked |
| Seed sources (`provision/load_seed.py`, `provision_schema.py`, `provision_processes.py`, `provision/seed_ext/`, `data/seed*/`, `data/po/`, `data/notices/`) | The reset pack is rebuilt |

A drift check runs after every deploy and every weekday at 06:00 ET. It compares every web resource and the running
service's code with `main`, and fails (GitHub emails the owner) if they disagree. Run it yourself with
`python provision\check_drift.py --org https://forge-lam.crm.dynamics.com`. **Actions → Sync forge-lam → Run workflow**
can also force a full republish, a redeploy or a reset-pack rebuild. To force a redeploy of the integration service from a
push instead, put `[deploy integration]` in the commit message.

The workflow signs in as the managed identity `id-lamdemo-github-deploy` (rg-lamdemo-integration; Dataverse application
user with System Customizer). It trusts only this repository's `main` branch, so branches and pull requests never deploy.

## Working rules (several builders share one org and one container app)

forge-lam and the integration service are shared. Whatever is published or deployed last is what everyone runs,
so `main` must be the only source for anything that goes to forge.

1. `git pull` before you start.
2. To ship a change, commit and push to `main` (message with the scenario and step, for example
   `S5 UC5.3 P7: MyLam authorize`). Don't publish or deploy from your laptop. If you must test something live first,
   push it straight afterwards, or the next drift check flags it and the next push of that file overwrites it.
3. Deploys queue one at a time on GitHub, so two builders pushing together can't collide.
4. A data reset affects everyone in forge. Check nobody is mid-run first.
5. Decks are binary and can't be merged. Pull before you edit one, and tell the team you have it open.

## Common commands

```powershell
# check forge against your copy
python provision\check_drift.py --org https://forge-lam.crm.dynamics.com

# manual fallbacks (only when GitHub Actions is unavailable; push afterwards)
cd provision; python upload_wr.py --org https://forge-lam.crm.dynamics.com lam_/html/<file>
.\infra\deploy.ps1 -DataverseUrl https://forge-lam.crm.dynamics.com -Location eastus2 -OutputFile deploy-output.forge.json
python provision\build_reset_pack.py --org https://forge-lam.crm.dynamics.com
```

Requires Git LFS (`git lfs install` once per machine) to get the decks.
