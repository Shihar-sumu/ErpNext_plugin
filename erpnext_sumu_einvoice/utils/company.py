# -*- coding: utf-8 -*-
"""Company-level SUMU actions: connection, taxpayer, Peppol, webhook, code lists."""
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils.password import get_decrypted_password

from erpnext_sumu_einvoice.sumu import SumuApiError, SumuClient
from erpnext_sumu_einvoice.sumu.client import LIVE_BASE_URL, SANDBOX_BASE_URL
from erpnext_sumu_einvoice.sumu.mapping import DEFAULT_PEPPOL_CAPABILITIES, PEPPOL_CAPABILITIES
from erpnext_sumu_einvoice.utils.permissions import require_company_admin

WEBHOOK_EVENTS = [
    "transaction.delivered",
    "transaction.failed",
    "transaction.rejected",
    "tax_report.acknowledged",
    "tax_report.rejected",
    "tax_report.disregarded",
    "document.received",
]
WEBHOOK_PATH = "/api/method/erpnext_sumu_einvoice.api.webhook.receive"


def _company_address(company_doc):
    links = frappe.get_all(
        "Dynamic Link",
        filters={"link_doctype": "Company", "link_name": company_doc.name, "parenttype": "Address"},
        pluck="parent",
    )
    if not links:
        return {}
    rows = frappe.get_all(
        "Address",
        filters={"name": ["in", links], "disabled": 0},
        fields=["name"],
        order_by="is_primary_address desc, is_your_company_address desc, modified desc",
        limit=1,
    )
    return frappe.get_doc("Address", rows[0].name).as_dict() if rows else {}


def get_sumu_client(company_name, timeout=None):
    company = frappe.get_doc("Company", company_name)
    if not company.get("sumu_data_consent"):
        frappe.throw(_("Tick 'Allow sending data to SUMU' on company {0} first.").format(company.name))
    api_key = get_decrypted_password("Company", company.name, "sumu_api_key", raise_exception=False)
    if not api_key:
        frappe.throw(_("Enter the SUMU API Key on company {0} and save.").format(company.name))
    env = company.get("sumu_environment") or "test"
    if env == "live":
        base_url = company.get("sumu_live_base_url") or LIVE_BASE_URL
    else:
        base_url = company.get("sumu_test_base_url") or SANDBOX_BASE_URL
    kwargs = {"timeout": timeout} if timeout else {}
    return SumuClient(api_key=api_key.strip(), base_url=base_url, environment=env, **kwargs)


def capability_keys_from_taxpayer(taxpayer):
    live = {c.get("key") for c in (taxpayer or {}).get("capabilities") or [] if c.get("key")}
    return [key for key, _label in PEPPOL_CAPABILITIES if key in live]


def _api_error(prefix, exc):
    frappe.throw(prefix + "\n" + exc.user_message(), title=_("SUMU"))


@frappe.whitelist(methods=["POST"])
def sumu_test_connection(company: str):
    require_company_admin(company)
    from erpnext_sumu_einvoice.utils.alerts import clear_problem, record_problem

    client = get_sumu_client(company)
    try:
        client.verify_key()
    except SumuApiError as exc:
        if exc.status_code in (0, 401):
            record_problem(company, exc.user_message(), notify=False)
            frappe.db.commit()  # nosemgrep
        _api_error(_("Connection test failed."), exc)
    clear_problem(company)
    lines = [_("API key accepted by SUMU ({0}).").format(client.base_url)]
    taxpayer_id = frappe.db.get_value("Company", company, "sumu_taxpayer_id")
    if taxpayer_id:
        try:
            tp = client.get_taxpayer(taxpayer_id) or {}
            lines.append(
                _("Taxpayer: {0} ({1}), Peppol: {2}.").format(
                    tp.get("name") or "-", tp.get("vat_id") or "-", tp.get("peppol_status") or "-"
                )
            )
        except SumuApiError as exc:
            lines.append(_("The company's taxpayer was not found with this key: {0}").format(exc.user_message()))
    else:
        lines.append(_("Next: Onboard SUMU Taxpayer, or Sync Taxpayer if it already exists in SUMU."))
    problems = setup_problems(company)
    if problems:
        lines.append("<b>" + _("Still to set up:") + "</b>")
        lines += ["• " + p for p in problems]
    frappe.msgprint("<br>".join(lines), indicator="orange" if problems else "green", title=_("SUMU connection OK"))
    return lines


def onboarding_problems(doc, addr):
    checks = [
        (doc.tax_id, _("Tax ID (Oman VAT number) on the company")),
        (doc.get("sumu_cr_number"), _("Commercial Registration Number (SUMU E-Invoicing tab)")),
        (addr.get("address_line1"), _("a company Address with Address Line 1 (street)")),
        (doc.get("sumu_address_line_2") or addr.get("sumu_address_line_2") or addr.get("address_line2"), _("Address Line 2 (Area/District)")),
        (addr.get("city"), _("City on the company address")),
        (addr.get("pincode"), _("Postal Code on the company address")),
        (doc.phone_no or addr.get("phone"), _("a phone number (company or address)")),
    ]
    return [label for value, label in checks if not value]


@frappe.whitelist(methods=["POST"])
def sumu_onboard_taxpayer(company: str):
    require_company_admin(company)
    doc = frappe.get_doc("Company", company)
    if doc.get("sumu_taxpayer_id"):
        frappe.throw(_("Company is already linked to SUMU taxpayer {0}. Use Sync Taxpayer to refresh it.").format(doc.sumu_taxpayer_id))
    addr = _company_address(doc)
    missing = onboarding_problems(doc, addr)
    if missing:
        frappe.throw(
            _("Fill these before onboarding:") + "<br>" + "<br>".join("• " + m for m in missing),
            title=_("Onboarding: missing details"),
        )
    client = get_sumu_client(company)
    payload = {
        "name": doc.company_name,
        "vat_id": doc.tax_id.strip().upper(),
        "tax_id": doc.tax_id.strip().upper(),
        "electronic_address": doc.tax_id.strip().upper(),
        "cr_number": doc.get("sumu_cr_number"),
        "country_code": "OM",
        "address_line_1": addr.get("address_line1"),
        "address_line_2": doc.get("sumu_address_line_2") or addr.get("sumu_address_line_2") or addr.get("address_line2"),
        "address_line_3": doc.get("sumu_address_line_3") or addr.get("sumu_address_line_3"),
        "city": addr.get("city"),
        "post_code": addr.get("pincode"),
        "country_subdivision": doc.get("sumu_country_subdivision"),
        "phone": doc.phone_no or addr.get("phone"),
        "email": doc.email or addr.get("email_id"),
        "currency": "OMR",
    }
    payload = {k: v for k, v in payload.items() if v}
    try:
        data = client.create_taxpayer(payload)
    except SumuApiError as exc:
        if exc.status_code == 409:
            return sumu_sync_taxpayer(company)
        _api_error(_("SUMU taxpayer onboarding failed."), exc)
    frappe.db.set_value(
        "Company",
        company,
        {
            "sumu_taxpayer_id": data.get("taxpayer_id"),
            "sumu_peppol_id": data.get("peppol_id"),
            "sumu_peppol_status": data.get("peppol_status") or "not_registered",
        },
    )
    frappe.msgprint(
        _("Taxpayer created in SUMU: {0}. Next: Register on Peppol.").format(data.get("taxpayer_id")),
        indicator="green",
        title=_("SUMU"),
    )


@frappe.whitelist(methods=["POST"])
def sumu_sync_taxpayer(company: str):
    require_company_admin(company)
    doc = frappe.get_doc("Company", company)
    vat = (doc.tax_id or "").strip().upper()
    if not vat:
        frappe.throw(_("Set the company Tax ID (Oman VAT number) first."))
    client = get_sumu_client(company)
    try:
        data = client.list_taxpayers(params={"search": vat, "limit": 100})
    except SumuApiError as exc:
        _api_error(_("Taxpayer sync failed."), exc)
    matched = next((d for d in (data or {}).get("docs", []) if (d.get("vat_id") or "").upper() == vat), None)
    if not matched:
        frappe.throw(
            _("No taxpayer with VAT {0} in this SUMU account ({1}). Onboard it, or check the API key and environment.").format(
                vat, client.base_url
            )
        )
    status = matched.get("peppol_status") or "not_registered"
    frappe.db.set_value(
        "Company",
        company,
        {
            "sumu_taxpayer_id": matched.get("taxpayer_id"),
            "sumu_peppol_id": matched.get("peppol_id"),
            "sumu_peppol_status": status if status in ("not_registered", "registered", "failed", "removed") else "not_registered",
            "sumu_peppol_capabilities": ",".join(capability_keys_from_taxpayer(matched)),
        },
    )
    frappe.msgprint(
        _("Linked to SUMU taxpayer {0} ({1}). Peppol: {2}.").format(matched.get("name"), matched.get("taxpayer_id"), status),
        indicator="green",
        title=_("SUMU"),
    )


@frappe.whitelist(methods=["POST"])
def sumu_register_peppol(company: str, capabilities: str | list | None = None):
    require_company_admin(company)
    doc = frappe.get_doc("Company", company)
    if not doc.get("sumu_taxpayer_id"):
        frappe.throw(_("Onboard or sync the SUMU taxpayer first."))
    caps = frappe.parse_json(capabilities) if capabilities else DEFAULT_PEPPOL_CAPABILITIES
    caps = [c for c in caps if c in dict(PEPPOL_CAPABILITIES)]
    if not caps:
        frappe.throw(_("Choose at least one document type."))
    client = get_sumu_client(company)
    try:
        client.register_peppol(doc.sumu_taxpayer_id, caps)
    except SumuApiError as exc:
        _api_error(_("Peppol registration failed."), exc)
    frappe.db.set_value("Company", company, {"sumu_peppol_status": "registered", "sumu_peppol_capabilities": ",".join(caps)})
    frappe.msgprint(_("Registered on Peppol: {0}.").format(", ".join(caps)), indicator="green", title=_("SUMU"))


@frappe.whitelist(methods=["POST"])
def sumu_offboard_peppol(company: str):
    require_company_admin(company)
    doc = frappe.get_doc("Company", company)
    if not doc.get("sumu_taxpayer_id"):
        frappe.throw(_("Onboard or sync the SUMU taxpayer first."))
    client = get_sumu_client(company)
    try:
        client.offboard_peppol(doc.sumu_taxpayer_id)
    except SumuApiError as exc:
        _api_error(_("Peppol offboarding failed."), exc)
    frappe.db.set_value("Company", company, {"sumu_peppol_status": "removed", "sumu_peppol_capabilities": None})
    frappe.msgprint(_("Removed from Peppol. The company no longer receives e-invoices."), indicator="orange", title=_("SUMU"))


@frappe.whitelist(methods=["POST"])
def sumu_poll_changes(company: str):
    require_company_admin(company)
    from erpnext_sumu_einvoice.tasks import poll_changes_for_company

    try:
        seen = poll_changes_for_company(company, max_pages=5, raise_errors=True)
    except SumuApiError as exc:
        _api_error(_("Reading changes from SUMU failed."), exc)
    frappe.msgprint(_("{0} change(s) read from SUMU.").format(seen), indicator="green", title=_("SUMU"))


@frappe.whitelist(methods=["POST"])
def sumu_sync_hs_codes(company: str):
    require_company_admin(company)
    get_sumu_client(company)  # fail fast on missing key / consent
    frappe.enqueue(
        "erpnext_sumu_einvoice.utils.codelist_sync.sync_hs_codes_job",
        queue="long",
        timeout=1800,
        job_id="sumu-sync-hs-codes",
        deduplicate=True,
        user=frappe.session.user,
    )
    frappe.msgprint(
        _("Downloading about 14,000 Oman HS codes in the background. You'll get a message when it's done (1-2 minutes)."),
        indicator="blue",
        title=_("SUMU"),
    )


@frappe.whitelist(methods=["POST"])
def sumu_sync_service_types(company: str):
    require_company_admin(company)
    from erpnext_sumu_einvoice.utils.codelist_sync import link_item_legacy_service_types, sync_service_types_from_sumu

    try:
        n = sync_service_types_from_sumu(raise_errors=True)
    except SumuApiError as exc:
        _api_error(_("Service type sync failed."), exc)
    link_item_legacy_service_types()
    frappe.msgprint(_("Service types synced from SUMU: {0} codes.").format(n), indicator="green", title=_("SUMU"))


def webhook_url():
    return frappe.utils.get_url().rstrip("/") + WEBHOOK_PATH


def webhook_secret():
    secret = frappe.db.get_default("sumu_webhook_secret")
    if not secret:
        secret = "whsec_" + frappe.generate_hash(length=32)
        frappe.db.set_default("sumu_webhook_secret", secret)
    return secret


@frappe.whitelist(methods=["POST"])
def sumu_register_webhook(company: str):
    require_company_admin(company)
    url = webhook_url()
    host = (urlparse(url).hostname or "").lower()
    if not url.startswith("https://") or host in ("localhost", "127.0.0.1") or host.endswith(".local"):
        frappe.throw(
            _("SUMU can only call a public HTTPS address. This site is {0}. Set the site's public URL "
              "(host_name in site_config) and try again. Until then, changes are read every 5 minutes.").format(url),
            title=_("Webhook not registered"),
        )
    client = get_sumu_client(company)
    secret = webhook_secret()
    # one webhook per SUMU account: remember its id per API key (companies on other accounts get their own)
    import hashlib

    id_key = "sumu_webhook_id:" + hashlib.sha256(client.api_key.encode()).hexdigest()[:16]
    existing = frappe.db.get_default(id_key) or frappe.db.get_default("sumu_webhook_id")
    try:
        if existing:
            try:
                client.update_webhook(existing, url=url, events=WEBHOOK_EVENTS, active=True)
                action = _("updated")
            except SumuApiError as exc:
                if exc.status_code != 404:
                    raise
                existing = None
        if not existing:
            try:
                data = client.register_webhook(url, WEBHOOK_EVENTS, secret)
            except SumuApiError as exc:
                if exc.status_code != 400:
                    raise
                data = client.register_webhook(url, [e for e in WEBHOOK_EVENTS if e != "tax_report.disregarded"], secret)
            frappe.db.set_default(id_key, (data or {}).get("webhook_id") or (data or {}).get("id"))
            action = _("registered")
    except SumuApiError as exc:
        _api_error(_("Webhook registration failed."), exc)
    frappe.msgprint(_("Webhook {0}: {1}").format(action, url), indicator="green", title=_("SUMU"))


@frappe.whitelist(methods=["POST"])
def sumu_configure_api_key(company: str, api_key: str, environment: str = "test"):
    require_company_admin(company)
    doc = frappe.get_doc("Company", company)
    doc.sumu_environment = environment if environment in ("test", "live") else "test"
    doc.sumu_api_key = api_key
    doc.save()
    frappe.msgprint(_("SUMU API key saved."), indicator="green", title=_("SUMU"))


# --------------------------------------------------------------------------- VAT setup


def _vat_accounts(company):
    return frappe.get_all(
        "Account",
        filters={"company": company, "account_type": "Tax", "is_group": 0, "disabled": 0},
        fields=["name", "tax_rate", "sumu_tax_category_code", "sumu_tax_exemption_reason_code"],
    )


def setup_problems(company):
    """What would stop invoices of this company from being e-invoiced (shown on the Company form)."""
    problems = []
    doc = frappe.get_doc("Company", company)
    if not doc.get("sumu_data_consent") or not doc.get("sumu_taxpayer_id"):
        return problems
    if not frappe.db.exists("Sales Taxes and Charges Template", {"company": company, "is_default": 1, "disabled": 0}):
        problems.append(
            _("No default Sales Taxes and Charges Template: new invoices get no VAT. Use SUMU → Create Oman VAT Templates.")
        )
    for acc in _vat_accounts(company):
        cat, rate = acc.sumu_tax_category_code, frappe.utils.flt(acc.tax_rate)
        if rate and cat in ("Z", "E", "O"):
            problems.append(_("VAT account {0} charges {1}% but its SUMU Tax Category is {2}: set it to S.").format(acc.name, rate, cat))
        elif rate == 5 and not cat:
            problems.append(_("VAT account {0}: set SUMU Tax Category S.").format(acc.name))
        elif cat in ("Z", "E") and not acc.sumu_tax_exemption_reason_code:
            problems.append(_("VAT account {0} (category {1}) needs a SUMU Exemption / Zero-rating Reason.").format(acc.name, cat))
    return problems


@frappe.whitelist()
def sumu_setup_status(company: str):
    require_company_admin(company)
    return setup_problems(company)


def _ensure_vat_account(company, parent, label, rate, category):
    abbr = frappe.get_cached_value("Company", company, "abbr")
    name = f"{label} - {abbr}"
    if not frappe.db.exists("Account", name):
        frappe.get_doc(
            {
                "doctype": "Account",
                "account_name": label,
                "company": company,
                "parent_account": parent,
                "account_type": "Tax",
                "tax_rate": rate,
                "sumu_tax_category_code": category,
            }
        ).insert(ignore_permissions=True)
    return name


def _ensure_template(company, title, account, rate, is_default):
    existing = frappe.db.get_value("Sales Taxes and Charges Template", {"company": company, "title": title}, "name")
    if existing:
        if is_default:
            frappe.db.set_value("Sales Taxes and Charges Template", existing, "is_default", 1)
        return existing, False
    tpl = frappe.get_doc(
        {
            "doctype": "Sales Taxes and Charges Template",
            "title": title,
            "company": company,
            "is_default": 1 if is_default else 0,
            "taxes": [
                {"charge_type": "On Net Total", "account_head": account, "description": title, "rate": rate}
            ],
        }
    ).insert(ignore_permissions=True)
    return tpl.name, True


@frappe.whitelist(methods=["POST"])
def sumu_create_vat_templates(company: str):
    """Create the Oman VAT accounts and templates: 5% (default), zero-rated, exempt."""
    require_company_admin(company)
    accounts = _vat_accounts(company)
    standard = next((a for a in accounts if frappe.utils.flt(a.tax_rate) == 5), None)
    if standard:
        parent = frappe.db.get_value("Account", standard.name, "parent_account")
        if standard.sumu_tax_category_code != "S":
            frappe.db.set_value("Account", standard.name, {"sumu_tax_category_code": "S", "sumu_tax_exemption_reason_code": None})
        standard_name = standard.name
    else:
        parent = frappe.db.get_value(
            "Account", {"company": company, "is_group": 1, "account_name": ["like", "%Duties and Taxes%"]}, "name"
        ) or frappe.db.get_value("Account", {"company": company, "is_group": 1, "root_type": "Liability"}, "name")
        standard_name = _ensure_vat_account(company, parent, "VAT 5%", 5, "S")
    zero = _ensure_vat_account(company, parent, "VAT 0% Zero-rated", 0, "Z")
    exempt = _ensure_vat_account(company, parent, "VAT Exempt", 0, "E")
    created = []
    for title, account, rate, default in (
        ("Oman VAT 5%", standard_name, 5, True),
        ("Oman VAT 0% Zero-rated", zero, 0, False),
        ("Oman VAT Exempt", exempt, 0, False),
    ):
        name, new = _ensure_template(company, title, account, rate, default)
        created.append(f"{name}{'' if new else ' (already there)'}")
    msg = _("Ready: {0}. New invoices get 5% VAT automatically.").format(", ".join(created))
    msg += "<br>" + _(
        "Before using the zero-rated or exempt template, open accounts {0} and {1} and choose their SUMU reason code."
    ).format(zero, exempt)
    frappe.msgprint(msg, indicator="green", title=_("Oman VAT templates"))
    return created
