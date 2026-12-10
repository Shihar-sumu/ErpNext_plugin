# Changelog

## 1.4.3 (2026-12-10)

Received documents.

- SUMU Inbound Documents can no longer be created by hand (they only come from SUMU). The list has a
  **Sync from SUMU** button instead: it reads SUMU's changes for the companies you can see and shows how
  many new documents arrived. Anyone who can see the list can use it; it only reads.
- **SUMU Inbound Documents** is added to ERPNext's Buying sidebar, right after Purchase Invoice, on
  ERPNext v16 (16.5 and 16.60 tested). It is added the way a site admin would add it, so ERPNext's files
  aren't touched and an admin's own sidebar changes are kept; an admin can remove it. Uninstalling the
  app removes it. ERPNext v15 has no such sidebar, so nothing changes there.
- Test fix for ERPNext v15 (a test customer needs a customer group that isn't a group).

## 1.4.2 (2026-11-29)

User-flow review fixes.

- Changing a customer's VAT number now updates its Peppol ID (unless the Peppol ID was typed by hand)
  and clears the old Peppol check.
- Late invoices: submit is blocked when the posting date and time are already past SUMU's limit
  (1 hour B2B, 24 hours B2C), with a "Use the current time" button. An invoice SUMU kept as a draft for
  being late shows a short explanation and a "Cancel & amend" button; the amended copy gets the current
  date and time and starts with a clean SUMU state.
- The invoice card re-reads the status by itself for a while, so it no longer stays on "Sending…"
  when the realtime connection is down.
- While SUMU can't be reached the card says so, with the next try time and the attempt count. Network
  errors are described in plain words. Retries come after 2, 5, 10, 20 and 30 minutes; the send queue
  runs every minute.
- HS codes are checked against Oman's published list on the item (pill and save warning) and before
  sending; a valid code typed in the old text field is linked to the list.
- Fawtara QR on ERPNext prints: new print format "SUMU Tax Invoice" (English/Arabic), and
  `{{ sumu_fawtara_qr(doc) }}` for your own formats. Emailing an issued invoice attaches the SUMU PDF
  instead of ERPNext's print; new "Print e-invoice (SUMU PDF)" button.
- The Fawtara tab is visible on drafts again on sites upgraded from older versions.
- A company customer without a VAT number is flagged before submit (it would go as B2C).
- A rejected API key or repeated send failures are shown on the company's setup checklist and sent
  to the SUMU/Accounts Managers as a notification (at most every 6 hours).
- Fix buttons for SUMU's answers (unknown HS code, customer data, API key) and "Add address" /
  "Open address" for missing billing addresses; fix buttons open the right field.
- Arabic translations for the app's messages and buttons.
- Users without SUMU admin roles no longer get an error popup on the Company page.
- Supplier e-invoices: lines are matched to your items (supplier part number, then exact name), and a
  new company setting picks the input VAT account.
- Workspace shortcuts: "Invoices needing attention" and "Supplier e-invoices to review".
- Smaller fixes: cancel message wording, step order (Sent, Files, Delivered, Reported), no Peppol
  technical jargon in the customer check, webhook id kept per SUMU account.

## 1.4.1 (2026-11-29)

- Supplier e-invoices received by webhook (`document.received`) now show their total straight away:
  the event has only the net amount and the VAT, so the total is net + VAT (it showed 0.000 until
  "Fetch from SUMU").
- The supplier's name is filled from the invoice XML when SUMU only sent a VAT number and Peppol ID.
- Amounts are no longer overwritten with zeros when an update carries no amounts.
- Tested live on the SUMU sandbox: inbound through the changes feed and through the webhook, both
  turned into Purchase Invoices.

## 1.4.0 (2026-11-29)

- Supports ERPNext / Frappe v15 and v16. Tested end to end on both against the SUMU sandbox.
- On Frappe v16 the SUMU actions extend ERPNext's Sales Invoice (`extend_doctype_class`) instead of
  replacing its class, so other apps that change Sales Invoice keep working. v15 keeps the class override.
- Actions that change data only accept POST requests.
- Stage labels are translated per request, so each site on a bench gets its own language.
- Tests moved into the app and run with `bench run-tests`; they create their own test data, so they work
  on a fresh site. GitHub Actions CI: lint, Frappe Semgrep rules, tests on v15 and v16.
- Developer tools moved to `erpnext_sumu_einvoice/devtools`.
- Full MIT license text; supported Frappe and ERPNext versions declared in `pyproject.toml`.

## 1.3.0 (2026-11-24)

- Send flow rewritten: one place sends, records the result and decides on retries; SUMU drafts (late
  invoices) shown as "Draft at SUMU" with the reason; per-attempt idempotency keys; per-invoice lock.
- Amounts match the books for line discounts, invoice discounts, VAT-inclusive prices and freight.
- Credit notes accepted by SUMU (positive quantities, reason codes, original invoice reference).
- B2C invoices detected and sent; issue time equals the posting time in Oman time.
- Webhook endpoint with signature check and duplicate protection; inbound documents to Purchase Invoices.
- Role checks on every action; cancel refused for issued invoices; queue with back-off.
- New invoice card, Fawtara panel, Company setup checklist and inbound screens.
- Pre-submit VAT check and a button to create the Oman VAT templates.
