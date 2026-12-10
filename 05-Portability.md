# Portability – moving the Lam demo to another org

Everything is built so the demo can be moved from **lamdemo.crm3** (build org) to any target org with the same apps installed: D365 Sales Premium, Customer Service, Field Service, Power Pages, and Copilot Studio. There is no ISV dependency, because CPQ is native D365 Sales.

## Rules we follow
1. **Every component lives in a solution.** Nothing is created in the Default solution. The schema script sends `MSCRM.SolutionUniqueName: LamCore` on every call, so tables *and* the Lam columns added to standard tables (Account, Opportunity, Quote, Case, Work Order, and so on) are recorded in `LamCore`.
2. **One publisher:** `lamresearchdemo`, prefix `lam`, option prefix `52000`.
3. **Layered solutions,** exported in dependency order:
   `LamCore` (schema) → `LamSales` → `LamService` → `LamFieldService` → `LamIntegration` (flows, custom APIs) → `LamAgents` (Copilot Studio) → `LamPortal` (Power Pages)
4. **No hard-coded org values.** URLs, mock API base, APIM keys, and mailbox addresses are **environment variables**. Connectors use **connection references**. Key Vault holds the secrets.
5. **No GUIDs in logic.** Flows and plug-ins look records up by **alternate keys** (for example `lam_code` on Fab, `lam_mdmid` on Account, `lam_partnumber` on Part).
6. **Config data is data, not customization.** Stage gates, approval rules, status rules, and default entitlements are records moved with the data script or the Configuration Migration tool.
7. **Azure side is IaC.** The integration service (Lam system mocks + orchestrator on Azure Container Apps, code embedded by Bicep, no registry or storage) is deployed with `infra/deploy.ps1` / `infra/main.bicep`, parameterized per target. Event Hub and MCP servers will follow the same pattern.
8. **Source control.** Each solution is unpacked with `pac solution unpack` into `solutions/` so changes are diffable.

## Move steps
```powershell
# 1. Export from build org (unmanaged for further dev, managed for demo-only targets)
./provision/transfer.ps1 -Action export -Org https://lamdemo.crm3.dynamics.com
# 2. Import into target (dependency order) and set env variables / connection refs
./provision/transfer.ps1 -Action import -Org https://<target>.crmX.dynamics.com -Managed
# 3. Load config + seed data
python provision/provision_schema.py --org https://<target>...   # safety net, idempotent
python provision/load_seed.py --org https://<target>...           # config rules + seed data, upsert by business keys
# 4. Deploy the Azure integration service, then re-point the webhook at it
./infra/deploy.ps1 -DataverseUrl https://<target>.crmX.dynamics.com
python provision/provision_integration.py --org https://<target>...
python provision/provision_approvals.py --org https://<target>...  # binds the Approvals connection, re-activates the flow, sets lam_ApprovalFlowUrl
```

### Option B – rebuild from scripts (no solution packages needed)
Every script is idempotent and safe to re-run. Run them in this order against the target org:
```powershell
cd provision
python provision_schema.py   --org https://<target>...   # LamCore: columns on OOB tables, custom tables, keys
python provision_processes.py --org https://<target>...  # LamSales: Strategic / Transactional / Deal BPFs with gates
python provision_ui.py        --org https://<target>...  # LamSales: web resources + Lam / Integrations tabs on the OOB Opportunity, Quote and Quote Line forms
python provision_forms.py     --org https://<target>...  # LamCore: main forms + Active/Associated views for the 12 custom tables
python provision_story.py     --org https://<target>...  # Story/Overview first tab on account, asset, agreement, lead, case (parts) and the lam_ tables. provision_ui.py and provision_forms.py keep these tabs when they rebuild a form
python provision_app.py       --org https://<target>...  # LamApp: "Lam Demo" model-driven app + sitemap
python provision_icons.py     --org https://<target>...  # Navigation icons for the 12 lam_ tables (replaces the default puzzle-piece icon)
python provision_ribbon.py    --org https://<target>...  # (after provision_app: modern commands need the lam_demo app) LamSales: Create Transactions, Request Slot, Get Cost, Submit for Approval, Submit to Kinaxis; Quote: Validate Config, New Version, Set as Primary; Bookings: Run PO Intake Agent (form + grid)
cd ..
.\infra\deploy.ps1 -DataverseUrl https://<target>...      # Azure: Container Apps integration service (mocks + orchestrator)
cd provision
python provision_integration.py --org https://<target>... # LamIntegration: app user for the managed identity, webhook, async steps
python provision_approvals.py --org https://<target>...  # LamIntegration: Approvals connection + ref, "Lam Deal Approval" flow, lam_ApprovalFlowUrl
python load_seed.py           --org https://<target>...  # seed data + attaches every opportunity to its BPF
```
`deploy.ps1` writes `infra/deploy-output.json` (service URL, managed identity); `provision_integration.py` reads it, so the
webhook URL and key are never hard-coded. Solution order: `LamCore` → `LamSales` → `LamIntegration` → `LamApp`.

### Notes on LamSales components
- **BPF IDs are deterministic** (uuid5 of the unique name), so they are the same in every org. `webresources/lam_/scripts/opportunity.js` refers to them directly.
- **Opportunity form:** we patch the **OOB** main form (`a837e4a7-…`, the same ID in every org) instead of copying it. The patch adds one library, one onload handler and a `Lam` tab, and re-running it replaces the previous patch. The unpatched form XML is kept in the session files as `oppform.original.xml`.
  The shared Opportunity onload handler hides the standard business process bar with `formContext.ui.process.setVisible(false)`.
  The underlying processes stay active: Lam's Overview stage controls, required-field gates and gate approvals are unchanged.
- **Software/Services opportunity paths:** `provision_opportunity_paths.py` additively provisions the five-stage Strategic
  and Transactional processes, adds them to Lam Demo/Sales Hub, and migrates eligible open opportunities without a reset.
  Research → Sizing → Qualification → Commercial / Negotiate → Ramp omits Resourcing, DTOR and PTOR and their stage-only checks.
  Retained gates reuse the existing Strategic/Transactional approval configuration; an approval for Qualification → DTOR
  does not approve Qualification → Commercial / Negotiate. Deal, quote, booking and financial approval rules are unchanged.
  Migration preserves the current native stage, mapping Resourcing to Qualification and DTOR/PTOR to Commercial / Negotiate.
  Closed opportunities are not migrated. `load_seed.py` and the services strategic seed preserve these paths on future resets.
- **Quote forms:** `provision_ui.py` also patches every active OOB main form of `quote` (tabs "Lam Version & Pricing" and "Integrations") and `quotedetail` (tab "Lam Pricing"). It finds the forms by entity, not by ID, so it works in any org.
- **Ribbon:** the Opportunity entity is in LamSales with metadata only (no subcomponents), so only the ribbon diff and the patched form travel with it. `provision_ribbon.py` exports LamSales, injects the `RibbonDiffXml` and re-imports it. A button tuple whose 8th element is `"grid"` goes on the home grid and gets the selected record IDs.

### PO intake (Scene 1.5) data
- `data/generate_seed.py` writes the 10 POs to `data/seed/po_documents.json` (the extracted data the agent reads).
- `python data/po/make_po_pdfs.py` renders them to `data/po/PO-<n>.pdf`. It needs `pip install reportlab`, and a CJK font for the Traditional Chinese PO: it uses Windows `msjh.ttc` and falls back to a built-in CID font.
- `load_seed.py --only bookings` is both the loader and the **demo reset**. It deletes agent output (bookings, tasks, agent actions, logs, agent-created sales orders) and recreates the 10 bookings as Received with the PDF attached. It also resets booked values, VPA volume and warranty entitlements. Run it before every rehearsal.
- Every product gets a price list item (amount 0 for negotiated products); otherwise D365 prices agent-created order lines at 0 even when the price is overridden.

### AI agents
- The blueprints for every AI agent, and how to rebuild them with GitHub Copilot, are in [agents/README.md](agents/README.md).
- After the steps above, run `/build-agent <ID> <org> <rg>` (`.github/prompts/build-agent.prompt.md`) for each agent.
- The agents' manual steps are added to the checklist below.

## Target org checklist
- [ ] Same app versions (Field Service, Customer Service, Sales Premium)
- [ ] Product families/properties come over with seed data (`load_seed.py`)
- [ ] Security roles assigned to demo personas
- [ ] Environment variable values set
- [ ] Mailbox / server-side sync configured for spares email intake
- [ ] Connected Field Service linked to that org's Event Hub / IoT
- [ ] Azure OpenAI model quota (`gpt-5.4-mini` or the `chatModel` you set, GlobalStandard) in the target subscription (agents)
- [ ] Copilot enabled in the Sales, Customer Service and Field Service admin settings; Customer Knowledge Management Agent enabled (A13)
- [ ] Copilot Studio licence; `LamAgents` connections created; Lam Troubleshooter published, with its Teams channel (A12)
