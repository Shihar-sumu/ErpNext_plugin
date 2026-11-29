# SUMU E-Invoicing for ERPNext

Oman Fawtara e-invoicing over Peppol through the [SUMU API](https://docs.joinsumu.com), for ERPNext.

Feature parity with the Odoo module `l10n_om_sumu_einvoice`:

- Company onboarding as a SUMU taxpayer and Peppol registration
- Send Sales Invoices and Credit Notes to SUMU (with idempotency and duplicate protection)
- Fawtara status tracking (delivery + tax report), XML/PDF downloads, QR from PDF
- Signed webhooks at `/api/method/erpnext_sumu_einvoice.api.webhook.receive` plus a changes feed every 5 minutes
- Inbound Peppol documents → draft Purchase Invoices
- Oman HS code and UNGM service type lists synced from SUMU (`HS_CODE`, `SERVICE_TYPE`)
- Peppol participant lookup on customers

## Install

See [INSTALL.md](./INSTALL.md) for bench and Docker setup, configuration, and the usual footguns.

Minimal version:

```bash
cd $PATH_TO_BENCH
bench get-app /path/to/erpnext_sumu_einvoice
./env/bin/pip install requests
bench --site yoursite install-app erpnext_sumu_einvoice
bench build --app erpnext_sumu_einvoice
bench restart
```

Then Company → SUMU E-Invoicing: API key, consent, Save, Test Connection, Onboard or Sync Taxpayer. See [INSTALL.md](./INSTALL.md).

## Version 1.3.0

Tested end to end against the SUMU sandbox on 24 Nov 2026 (see `../TICKETS.md`): B2B and B2C invoices,
line and invoice discounts, VAT-inclusive prices, freight, credit notes, late invoices (draft at SUMU),
status sync, documents, cancel lock, queue and retries, permissions, webhooks, inbound → Purchase Invoice.

After upgrade: `bench --site <site> migrate`, clear cache, restart workers, hard refresh Desk.
