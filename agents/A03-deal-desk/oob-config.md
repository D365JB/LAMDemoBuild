# A03 Deal Desk: built-in Copilot Q&A configuration (manual, lamdemo)

The status Q&A uses Copilot in Dynamics 365 Sales. Nothing is custom-built. Source:
[Configure fields for generating summaries and recent changes](https://learn.microsoft.com/dynamics365/sales/copilot-configure-summary-fields).

Prerequisites: a System Administrator account, and Copilot turned on for the environment
([Turn on and set up Copilot in Dynamics 365 Sales](https://learn.microsoft.com/dynamics365/sales/enable-setup-copilot)).

## 1. Opportunity summary fields

1. In **Sales Hub**, go to **Change area** (lower left) → **App Settings** → **General Settings** → **Copilot** → **Opportunities**.
2. On the **Summary** tab, select **Add fields** and pick these fields. The minimum is 4 and the maximum is 15.

   | Field | Answers |
   |---|---|
   | Deal Status (`lam_dealstatus`) | Is it approved? |
   | Approval Route (`lam_approvalroute`) | Who has to approve? |
   | Gate Status (`lam_gatestatus`) | What is blocking approval? |
   | Deal Desk Summary (`lam_dealdesksummary`) | Risks, coverage overlaps and warranty hand-offs, next step |
   | Est. Revenue (`estimatedvalue`) | What is the deal worth? |
   | Margin % (`lam_margin`) | Is the margin above the floor? |
   | Contract Start (`lam_contractstart`) / Contract Months (`lam_contractmonths`) | What term? |
   | Payment Terms (`lam_paymentterms`) | Which payment terms? |
   | Non-standard Clauses (`lam_nonstandardclauses`) | Any legal deviations? |
   | Est. Close Date (`estimatedclosedate`) | When does it close? |

3. Select **Customize related info**, keep **Product insights** and **Quote insights** turned on, and save.
4. Select **Show opportunity summary as a widget in the form**, then save.
5. **Recent changes** tab: add `lam_dealstatus`, `lam_gatestatus`, `estimatedvalue` and `lam_margin`. If prompted, select **Turn audit on**.
6. The Lam opportunity forms are custom. In make.powerapps.com, open each form, add a 1-column section, then
   **Component → Display → Record summary**. Save and publish.

## 2. Side pane

The Copilot side pane ("Ask a question") is on by default in Sales Hub. For the custom Lam app, open the app in the app designer
and confirm that **Copilot** is enabled under app settings.

## 3. Test: the 8 seeded status questions (bar: 7 or more correct)

Ask the questions on the services deal after Act III configure + submit. Record each result here.

| # | Question | Expected source | Result |
|---|---|---|---|
| 1 | What is blocking approval of this deal? | `lam_gatestatus`, `lam_dealdesksummary` | ✅ Margin 0.0% below 35% floor; route Services Finance → BD Exec |
| 2 | Who still has to approve it? | `lam_approvalroute` | ✅ Services Finance, then Services BD Executive |
| 3 | Which tools are not covered or start late? | `lam_dealdesksummary` (overlap / warranty lines) | ⚠️ Generic wording found no product lines. Use the reworded question below ✅ |
| 4 | What is the deal value and margin? | `estimatedvalue`, `lam_margin` | ✅ Matches the record |
| 5 | What term and payment terms are we offering? | `lam_contractstart`, `lam_contractmonths`, `lam_paymentterms` | ✅ Net 30; it correctly says the term is not recorded yet (filled by Get Cost / configure) |
| 6 | What data is missing before we can submit? | Gate status / summary | ✅ Lists the empty gate, route, scope and proposal fields |
| 7 | Is there an existing contract this renews or co-terms with? | `lam_dealdesksummary` (co-terminus line) | ⚠️ Generic wording missed it. Use the reworded question below ✅ |
| 8 | What is the next step? | `lam_dealdesksummary` ("Next:") | ⚠️ Generic wording said "progress qualification". Use the reworded question below ✅ |

Tested on forge on Deal 70004. **Use these wordings in the demo.** Copilot Q&A reads the long-text Deal Desk Summary only when you name it:

- "Based on the Deal Desk Summary field, which tools are covered and when do they start?" → 23435, 64567 and 567658 start 2028-01-02, the day after contract 456800 ends ✅
- "Based on the Deal Desk Summary field, which existing contract does this co-term with, and what is the next step?" → contract 456800; submit through Services Finance → BD Exec ✅

Result: 8/8 with the reworded questions, so no Copilot Studio fallback is needed. The summary widget, which shows the Lam fields, also appears on the Sales Hub opportunity form.

If fewer than 7 are correct, build the Copilot Studio fallback (`LamDealDesk`) described in `BLUEPRINT.md` §2.

## 4. Proposal

The proposal is custom (see BLUEPRINT §7 As built). It needs no manual setup beyond the provision scripts.
