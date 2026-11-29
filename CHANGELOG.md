# Changelog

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
