# Changelog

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
