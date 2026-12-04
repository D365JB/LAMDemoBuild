# X01 Knowledge in the flow: out-of-the-box configuration (as built on forge)

There is no custom agent here. It uses standard D365 knowledge management, and everything is provisioned by `provision\provision_knowledge.py` (it's safe to rerun):

```
python -W ignore provision_knowledge.py --org https://forge-lam.crm.dynamics.com
```

## What the script does

| Item | Configuration |
|---|---|
| Articles | KB-2001..KB-2005 (synthetic Lam content) are published. Articles that are already published are skipped. |
| Incident types | Articles are linked through `msdyn_msdyn_incidenttype_knowledgearticle`, so Field Service copies them to new WOs when that incident type is added. |
| Products | Articles are linked through `msdyn_product_knowledgearticle`. |
| WO 34536 | KB-2001 (install procedure rev 7) and KB-2003 (confined-space) are linked directly through `msdyn_msdyn_workorder_knowledgearticle`, so they show on the WO **Reference** tab. |
| Case form | The section `lam_csec_knowledge`, *Suggested knowledge* (KB search control `lam_kbsearch`), is the first section of the existing **Associated Knowledge Records** tab. A tab whose only control is the KB search control is not rendered by UCI, which is why the script uses a section. Form backup: `provision\formbackup\incident_*_preknowledge.xml`. |
| Reset | The script deletes case-article links (`knowledgearticleincidents`) to Lam articles that were made during a demo. |

## Demo clicks

- **Scene 5.1, step 12:** WO 34536 → **Reference** tab.
- **Scene 5.2, step 16:** case → **Associated Knowledge Records** → type **turbo pump** → KB-2002 → **Link**.

## Honest limits

- Dataverse full-text search is off in this org (`isfulltextsearchenabled = false`), so auto-suggest from the case title gives weak results. Type the search words instead. The org setting has not been changed.
- Export control is enforced by the Lam knowledge service (MCP) that the agents and the Troubleshooter use. It is not enforced by Dataverse: the demo org has one admin user, so KB-2001 shows in standard search with an *External* tag. In production you would add Dataverse security (business units / access teams, or internal-only articles).
- The org also has standard sample articles (KA-01058..68) published.
