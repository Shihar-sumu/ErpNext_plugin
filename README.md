# SUMU E-Invoicing for ERPNext

Send Oman Fawtara e-invoices from ERPNext over Peppol, through [SUMU](https://joinsumu.com).

When you submit a Sales Invoice, the app sends it to SUMU. SUMU builds the Oman PINT invoice, delivers it
to the buyer over Peppol and reports it to the Oman Tax Authority. ERPNext shows the result on the invoice,
and supplier invoices sent to you arrive as draft Purchase Invoices.

**Works with ERPNext v15 and v16** (Frappe v15 and v16). You need a SUMU account and API key:
[joinsumu.com](https://joinsumu.com).

## Features

- Company onboarding as a SUMU taxpayer and Peppol registration, with a setup checklist on the Company
- Sales Invoices and credit notes sent on submit (or by hand, one by one or in bulk), with duplicate
  protection and automatic retries
- Checks before sending: missing VAT, HS codes, buyer address, wrong VAT category, totals that would differ
  from the books
- Fawtara status on every invoice (delivery and tax report), with SUMU's PDF, invoice XML and Tax Data
  Document attached
- Late B2B invoices kept as drafts at SUMU, with the reason shown and a clear way to fix them
- Signed webhooks plus a changes feed every 5 minutes, so statuses stay up to date
- Inbound Peppol documents turned into draft Purchase Invoices
- Oman HS code and service type lists synced from SUMU
- Peppol participant check on customers

## Install

```bash
cd /path/to/frappe-bench
bench get-app https://github.com/Shihar-sumu/ErpNext_plugin --branch version-16   # or version-15
bench --site yoursite install-app erpnext_sumu_einvoice
bench --site yoursite migrate
bench restart
```

Then open **Company → SUMU E-Invoicing**: enter the API key, tick *Allow sending data to SUMU*, save, and
follow the setup checklist. [INSTALL.md](./INSTALL.md) has the details, Docker setup and troubleshooting.

On Frappe Cloud, install it from the Marketplace.

## Development

Tests run with the standard Frappe test runner and create their own test company and data:

```bash
bench --site test_site set-config allow_tests true
bench --site test_site run-tests --app erpnext_sumu_einvoice
```

With `SUMU_API_KEY` and `SUMU_TAXPAYER_ID` set, the sandbox dry-run tests also run (SUMU validates the
invoices; nothing is issued). CI runs lint, Frappe's Semgrep rules and the tests on v15 and v16.

## Support

support@joinsumu.com · [joinsumu.com](https://joinsumu.com)

## License

MIT, see [LICENSE](./LICENSE).
