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

## Working rules (several builders share one org and one container app)

forge-lam and the integration service are shared. Whatever is published or deployed last is what everyone runs,
so the repository must be the only source for anything that goes to forge.

1. `git pull` before you start, and again right before you publish or deploy.
2. Publish or deploy only from a copy that has everyone's latest commits. Deploying an older copy silently
   removes other people's fixes from forge.
3. Commit and push straight after a publish or deploy, with the scenario and step in the message
   (for example `S5 UC5.3 P7: MyLam authorize`).
4. One integration deploy at a time. `infra/deploy.ps1` only locks on the local machine, so say in the team
   chat before you deploy.
5. A data reset affects everyone in forge. Check nobody is mid-run first.
6. Decks are binary and can't be merged. Pull before you edit one, and tell the team you have it open.

## Common commands

```powershell
# publish web resources
cd provision
python upload_wr.py --org https://forge-lam.crm.dynamics.com lam_/html/<file>

# deploy the integration service
.\infra\deploy.ps1 -DataverseUrl https://forge-lam.crm.dynamics.com -OutputFile deploy-output.forge.json

# rebuild the reset pack after seed changes
python provision\build_reset_pack.py --org https://forge-lam.crm.dynamics.com
```

Requires Git LFS (`git lfs install` once per machine) to get the decks.
