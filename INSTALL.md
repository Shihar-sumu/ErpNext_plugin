# Installing SUMU E-Invoicing on ERPNext

This app is `erpnext_sumu_einvoice`. It supports **ERPNext v15 and v16** (branches `version-15` and `version-16`; `develop` follows v16). You need ERPNext on a normal Frappe bench (or the Docker setup below). SUMU’s own API docs live at [docs.joinsumu.com](https://docs.joinsumu.com).

You’ll also want a SUMU account (sandbox or live), Oman company details filled in reasonably well (VAT, CR, address, OMR), and the bench scheduler actually running—most of the integration is background jobs, not just buttons in Desk. For real webhooks in production, SUMU has to reach your site over HTTPS; on localhost you’ll use polling or a tunnel.

## Bench install

From the bench root:

```bash
cd /path/to/frappe-bench
bench get-app https://github.com/Shihar-sumu/ErpNext_plugin --branch version-16   # or version-15
bench --site yoursite.com install-app erpnext_sumu_einvoice
bench --site yoursite.com migrate
bench restart
```

When you log in, look for the **SUMU E-Invoicing** workspace or search for “SUMU” in the awesome bar. On
ERPNext v16, received e-invoices are also under **Buying → SUMU Inbound Documents** (after Purchase
Invoice); the list's **Sync from SUMU** button checks SUMU for new ones right away.

## Docker (frappe_docker)

We use a small compose override so the app folder on your machine is mounted into the containers. In `frappe_docker/docker-compose.sumu.yml` the volume line should point at your checkout, for example:

```yaml
- /path/to/erpnext_sumu_einvoice:/home/frappe/frappe-bench/apps/erpnext_sumu_einvoice
```

Mount that on `backend`, `frontend`, `scheduler`, and both queue workers, then bring the stack up:

```bash
cd /path/to/frappe_docker
docker compose -f pwd.yml -f docker-compose.sumu.yml up -d
```

The pwd stack usually serves **http://localhost:8080** with site name **frontend**.

To install from inside the container you can run:

```bash
/path/to/erpnext_sumu_einvoice/scripts/install_in_docker.sh
```

(`COMPOSE_DIR` can point at your `frappe_docker` folder if it isn’t next to this repo.) Or do the same steps by hand:

```bash
docker compose -f pwd.yml -f docker-compose.sumu.yml exec backend bash -c '
  cd /home/frappe/frappe-bench
  ./env/bin/pip install -q -e apps/erpnext_sumu_einvoice requests
  grep -q erpnext_sumu_einvoice sites/apps.txt || echo erpnext_sumu_einvoice >> sites/apps.txt
  bench --site frontend install-app erpnext_sumu_einvoice
  bench --site frontend migrate
  bench build --app erpnext_sumu_einvoice
  bench --site frontend clear-cache
  bench restart
'
```

## After you pull an update

```bash
bench --site yoursite.com migrate
bench build --app erpnext_sumu_einvoice
bench --site yoursite.com clear-cache
bench restart
```

Hard-refresh the browser so Desk picks up JS changes.

If the Company form lost the **SUMU E-Invoicing** tab (it happens after some migrations), run:

```bash
bench --site yoursite.com execute erpnext_sumu_einvoice.setup.repair_company_tab.run
```

## Configuration

Open **Company → SUMU E-Invoicing**:

1. **SUMU Environment** `test` (sandbox) or `live`, **SUMU API Key**, tick **Allow sending data to SUMU**.
   Sandbox accounts (test.joinsumu.com) use `https://sandbox.api.joinsumu.com/v1/api` (the default).
2. Fill the company **Tax ID** (Oman VAT), a company **Address** (street, city, postal code, phone), and on the
   SUMU tab the **CR number**, **Address Line 2 (Area/District)**, **Address Line 3 (Wilayat)**, **Governorate**.
3. **Save.** The SUMU buttons always use the saved values.
4. **SUMU → Test Connection** (checks the key for real), then **Onboard SUMU Taxpayer** (new) or **Sync Taxpayer**
   (already created in the SUMU dashboard), then **Register on Peppol**.
5. **Sync HS Codes** (≈14,000 codes, runs in the background) and **Sync Service Types**.
6. Options: **Send freight and other charges as** (*Item line* by default), **Send to SUMU automatically on
   submit** (on by default; B2B invoices must reach SUMU within 1 hour).

Masters:

- **VAT accounts** (Chart of Accounts, type Tax): **SUMU Tax Category** S / Z / E / O (+ exemption reason).
- **Items → SUMU E-Invoicing tab**: Item Type GS (goods, 12-digit Oman HS code) or SV (services, Oman service type).
- **Customers → SUMU E-Invoicing tab**: B2B customers need the VAT number (Tax ID; the Peppol ID is filled from it)
  and a full billing Address: street, Address Line 2 (Area/District), Address Line 3 (Wilayat), city, postal code.
  Individuals without VAT are sent as B2C automatically.

Sales Invoice: submit → it is sent in the background → the **Fawtara** tab and the coloured banner show the
result. The **SUMU** menu has *Send to SUMU*, *Check with SUMU (no send)*, *Refresh SUMU Status*, the PDF / XML /
Tax Data Document downloads, *View SUMU Record*, *Submission Log* and *Check Buyer on Peppol*. Credit notes:
Create → Return / Credit Note, pick the **Reason for Issuance** (CAN/QTY/VAL/VAT/OTH), submit.

An invoice issued at SUMU can't be cancelled in ERPNext (issue a credit note). Cancelling an invoice SUMU only
kept as a draft deletes that draft at SUMU.

## Permissions

Company actions (key, onboarding, Peppol, webhook, code lists): **System Manager**, **Accounts Manager** or the
**SUMU Manager** role (created at install). Invoice actions need permission on that invoice. Website / portal
users can't call any SUMU method.

## Webhooks

SUMU posts events to:

```
https://your-domain/api/method/erpnext_sumu_einvoice.api.webhook.receive
```

Use **Register Webhook** on the Company form (it updates the existing webhook instead of adding a second one).
The site must have a public HTTPS URL (`host_name` in `site_config.json`); on localhost the button explains
why it can't register, and the 5-minute changes feed keeps everything up to date. Every event is signed
(`X-Sumu-Signature`); unsigned or old events get 401, duplicates are ignored.

## Scheduler

Every 5 minutes: send due queued invoices, read the SUMU changes feed. Every 15 minutes: refresh invoices that
are not final, download PDF / XML / Tax Data Document. Weekly: HS codes and service types. Transient SUMU
errors (network, 5xx, 429) are retried after 2, 5, 10, 20 and 30 minutes (the queue runs every minute, so a retry still fits SUMU's 1-hour B2B window) with the same Idempotency-Key and body, and stop
after 5 failures; 4xx answers are never retried automatically.

## Developer tools (sandbox only)

These live in `erpnext_sumu_einvoice/devtools` and are not needed in production. Ten demo invoices tagged `SUMU-SAMPLE` in remarks:

```bash
bench --site yoursite.com execute erpnext_sumu_einvoice.devtools.sample_invoices.create --kwargs '{"skip_existing": true}'
```

Quick dry-run on the newest sample:

```bash
bench --site yoursite.com execute erpnext_sumu_einvoice.devtools.verify_dry_run.run
```

Broader smoke test (UBL → purchase invoice, stages, etc.):

```bash
bench --site yoursite.com execute erpnext_sumu_einvoice.devtools.verify_v12.run
```

## When something’s wrong

**"Module Sumu Einvoice not found"** — the app is missing from `sites/apps.txt` (it happens when the app is
copied in instead of `bench get-app`). Add the line `erpnext_sumu_einvoice`, clear cache, restart.

**Sync Taxpayer: "No taxpayer with VAT …"** — the form wasn't saved, or the key belongs to another SUMU
account or environment. Save, then Test Connection (it shows which taxpayer the key sees).

**Invoice "Not sent to SUMU: needs attention"** — the banner lists every problem (missing customer address,
HS code, VAT on a charge, reason for issuance…). Fix them and use *Send to SUMU*.

**"Draft at SUMU"** — SUMU kept it without sending: usually the B2B 1-hour window passed. Cancel and amend the
invoice (the SUMU draft is deleted) so it gets the current date and time.

**SUMU temporarily unavailable** — nothing is lost; the invoice is retried automatically. After 5 failures it
stops and shows the SUMU request id for support.

**Tests**: `cd sites && SUMU_SITE=<site> ../env/bin/python ../apps/erpnext_sumu_einvoice/tests/run_tests.py`
(add `SUMU_LIVE=1` to also dry-run the scenarios at SUMU; nothing is issued).

## Uninstall

```bash
bench --site yoursite.com uninstall-app erpnext_sumu_einvoice
```

Back up first. Custom fields may be removed depending on how you uninstall.

---

More context on features and Odoo comparison: [README.md](./README.md).