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
| `provision/provision_opportunity_paths.py` or `provision/provision_processes.py` | Additive Software/Services opportunity paths are provisioned and eligible open records migrated before dependent web resources and reset pack are published; no demo reset |

A drift check runs after every deploy and every weekday at 06:00 ET. It compares every web resource and the running
service's code with `main`, and fails (GitHub emails the owner) if they disagree. Run it yourself with
`python provision\check_drift.py --org https://forge-lam.crm.dynamics.com`. **Actions → Sync forge-lam → Run workflow**
can also force a full republish, a redeploy or a reset-pack rebuild. To force a redeploy of the integration service from a
push instead, put `[deploy integration]` in the commit message.

The workflow signs in as the managed identity `id-lamdemo-github-deploy` (rg-lamdemo-integration; Dataverse application
user with System Customizer). It trusts only this repository's `main` branch, so branches and pull requests never deploy.

### Presenter, Tell and Evidence release safety

Forge publishers reject stale checkouts and uncommitted release files: commit and push the intended changes, then
publish from a clean checkout of current `origin/main`. Older workflow snapshots also fail before deployment.
Presenter, Tell shell and Tell content publish as one bundle; Evidence and `proposal_evidence.js` publish together.
The targeted publisher refuses conflicting unpublished edits, uses conditional updates, and verifies published bytes.
Both publishing entry points run the Presenter/Tell and Evidence dependency/rendering tests before changing these bundles.

The approved Scenario 1, 2, 3 and 5 storylines are fingerprinted in `tests/fixtures/presenter-approved.json`;
intentional narrative changes must update that baseline after review. Keep the corresponding solution copies identical.
The Presenter sitemap URLs and Tell content use release-specific cache keys. Bump these together for a new screen
release; `python provision\provision_app.py --org https://forge-lam.crm.dynamics.com --presenter-only` refreshes only
the existing Presenter navigation links, without rebuilding the app or changing demo data. The current Presenter
footer shows **Release 2026-12-15.2**. A failed drift check reports differences; it never restores older pages.

### Opportunity Quick Find

**Lam Opportunity ID** (`lam_oppid`) must remain both a search field and a displayed result column in
**Quick Find Open Opportunities**. The saved view is captured in `solution/LamSales/Entities/Opportunity/SavedQueries/`.
The guard checks the Quick Find search condition and the displayed layout column separately. A display-only repair
does not rewrite the managed view's FetchXML merely to duplicate its layout columns.
Every deployment's drift check and the weekday check report missing settings as failures; they do **not** silently repair them.
Only a push changing that saved Quick Find definition or `provision/quick_find.py` applies the additive repair through
GitHub Actions. Existing columns, search fields, filters and sorting are preserved.

Read-only check: `python provision\quick_find.py --org https://forge-lam.crm.dynamics.com`.
For an approved repair, ship the Quick Find source change through `main`; no broad UI rebuild or data reset is needed.
Other administrators and solution imports can still change a view; the alert detects removal rather than locking the view.

## Morning readout of changes made directly in forge

Forms, views, flows, the app menu and other solution components are not deployed by the pipeline, so an edit made in the
maker portal or app designer would otherwise go unnoticed. **Actions → Forge morning readout** runs every weekday at 05:30 ET
(or on demand). It exports the Lam solutions (LamCore, LamSales, LamApp, LamIntegration, LamAgents, Scenario01–05) into
`solution/` and, when anything differs from `main`, opens one pull request titled **Forge changes for review**. Its description
is the readout: who changed what in forge since the last accepted readout, and every component that differs.

- **Merge** it to accept forge's changes into `main`. Nothing is deployed; forge already has them.
- **Close** it to reject them, then undo the change in forge or have it made through the repository.
- An unmerged pull request is refreshed each morning with everything since the last merge.
- If a change should also survive a rebuild, add it to the provisioning script that creates that component
  (for example the app menu lives in `provision/provision_app.py`).

Run it yourself with `python provision\snapshot_solutions.py --org https://forge-lam.crm.dynamics.com` (needs `pac`).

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
