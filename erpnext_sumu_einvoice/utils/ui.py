# -*- coding: utf-8 -*-
"""Data for the SUMU card on the Sales Invoice and the setup checklist on the Company."""
import re

import frappe
from frappe import _
from frappe.utils import cint

from erpnext_sumu_einvoice.utils.permissions import require_company_admin, require_invoice_access


# --------------------------------------------------------------------------- invoice card


def _fix_for(problem):
    """Turn a problem message into a 'fix it' action for the card."""
    m = re.search(r"Customer (.+?) needs a full billing address", problem)
    if m:
        from erpnext_sumu_einvoice.utils.payload import customer_address_doc

        addr = customer_address_doc(frappe._dict(customer=m.group(1), customer_address=None))
        if addr:
            return {"label": _("Open address"), "route": ["Form", "Address", addr.name]}
        return {"label": _("Add address"), "action": "new_address", "customer": m.group(1)}
    m = re.search(r"Customer (.+?) (?:has|needs|is a company)", problem)
    if m:
        return {"label": _("Open customer"), "route": ["Form", "Customer", m.group(1)], "field": "tax_id"}
    m = re.search(r"Item (.+?): ", problem)
    if m:
        return {"label": _("Open item"), "route": ["Form", "Item", m.group(1)], "field": "sumu_item_type"}
    if "posting date and time are" in problem:
        return {"label": _("Use the current time"), "action": "now_time"}
    m = re.search(r"VAT account (.+?) (?:charges|\(category|needs)", problem)
    if m:
        return {"label": _("Open account"), "route": ["Form", "Account", m.group(1)]}
    if "has no VAT" in problem and "Line" in problem:
        return {"label": _("Choose VAT template"), "field": "taxes_and_charges"}
    if "Reason for Issuance" in problem:
        return {"label": _("Choose reason"), "field": "sumu_reason_for_issuance"}
    if "Transaction Type" in problem or "B2C" in problem:
        return {"label": _("Set to B2C"), "field": "sumu_transaction_type"}
    if "Allow sending data" in problem or "not linked to a SUMU taxpayer" in problem:
        return {"label": _("Open company setup"), "route": ["Form", "Company", None], "field": "sumu_api_key"}
    return None


def _fix_for_error(doc, error):
    """A 'fix it' action for an answer from SUMU (the card's error), when one is obvious."""
    if not error:
        return None
    m = re.search(r"Unknown item classification code\(s\): ([\d, ]+)", error)
    if m:
        codes = {c.strip() for c in m.group(1).split(",") if c.strip()}
        for row in doc.items:
            if not row.item_code:
                continue
            item_hs = frappe.db.get_value("Item", row.item_code, ["sumu_hs_code", "sumu_item_classification_code"])
            if codes & {c for c in (item_hs or ()) if c}:
                return {"label": _("Open item"), "route": ["Form", "Item", row.item_code], "field": "sumu_hs_code"}
    if "rejected the API key" in error or "No such taxpayer" in error:
        return {"label": _("Open company setup"), "route": ["Form", "Company", None], "field": "sumu_api_key"}
    if re.search(r"(?i)buyer|customer|peppol id|vat number", error):
        return {"label": _("Open customer"), "route": ["Form", "Customer", doc.customer], "field": "tax_id"}
    return None


def _late_draft_text(doc):
    from erpnext_sumu_einvoice.utils.payload import LATE_LIMIT_MIN

    tx = doc.get("sumu_transaction_type") or "b2b"
    window = _("1 hour") if LATE_LIMIT_MIN.get(tx, 60) == 60 else _("24 hours")
    issued = " ".join(str(v) for v in (doc.get("sumu_issue_date") or doc.posting_date, doc.get("sumu_issue_time") or doc.posting_time) if v)
    return _(
        "It reached SUMU after the {0} limit for {1} invoices (issue time {2}, Oman time), so SUMU kept it as a "
        "draft: not sent to the buyer and not reported. Cancel & amend it: the new invoice gets the current date "
        "and time."
    ).format(window, tx.upper(), issued)


def _files(name):
    from erpnext_sumu_einvoice.utils.documents import existing_attachment

    out = {}
    for kind, key in (("invoice.pdf", "pdf"), ("invoice.xml", "xml"), ("tdd.xml", "tdd")):
        row = existing_attachment(name, kind)
        if row:
            out[key] = row.file_url
    return out


@frappe.whitelist()
def invoice_card(name: str):
    require_invoice_access("Sales Invoice", name, "read")
    doc = frappe.get_doc("Sales Invoice", name)
    company = frappe.db.get_value(
        "Company", doc.company, ["sumu_data_consent", "sumu_taxpayer_id", "sumu_auto_send"], as_dict=True
    )
    if not company or not company.sumu_data_consent or not company.sumu_taxpayer_id:
        return {"show": False}
    d = doc.get("sumu_delivery_status") or "not_sent"
    t = doc.get("sumu_tax_report_status") or "pending"
    sent = bool(doc.get("sumu_transaction_id")) and d != "draft"
    card = {
        "show": True,
        "docstatus": doc.docstatus,
        "transaction_id": doc.get("sumu_transaction_id"),
        "transaction_type": doc.get("sumu_transaction_type"),
        "error": doc.get("sumu_last_error"),
        "problems": [],
        "files": _files(name) if sent else {},
        "can_resubmit_tax": t == "failed",
    }

    if doc.docstatus == 0 or (doc.docstatus == 1 and not sent and d != "draft" and not doc.get("sumu_send_queued")):
        from erpnext_sumu_einvoice.utils.payload import presend_check

        problems, _payload = presend_check(doc)
        problems = [p for p in problems if "Submit the Sales Invoice first" not in p]
        if doc.docstatus == 0:
            from erpnext_sumu_einvoice.utils.payload import late_problem

            late = late_problem(doc)
            if late:
                problems.append(late)
        card["problems"] = [{"text": p, "fix": _fix_for(p)} for p in problems]

    if doc.docstatus == 0 or not sent:
        from erpnext_sumu_einvoice.utils.payload import invoice_warnings

        card["warnings"] = [{"text": w, "fix": _fix_for(w)} for w in invoice_warnings(doc)]

    if doc.docstatus == 0:
        card.update(
            colour="red" if card["problems"] else ("orange" if card.get("warnings") else "gray"),
            title=_("Fix before submitting") if card["problems"] else (
                _("Check before submitting") if card.get("warnings") else (
                    _("Sent to SUMU automatically when you submit") if cint(company.sumu_auto_send) else _("Ready for SUMU")
                )
            ),
            action=None,
        )
        return card
    if doc.docstatus == 2:
        card.update(colour="gray", title=_("Cancelled"), action=None)
        return card

    tax_bad = t in ("rejected", "failed", "self_billing_required", "disregarded")
    if sent and tax_bad:
        card.update(colour="red", title=_("Tax report {0}").format(_(t.replace("_", " "))), action="refresh")
    elif sent and d in ("failed", "rejected"):
        card.update(colour="red", title=_("Delivery failed") if d == "failed" else _("Refused by the buyer"), action="refresh")
    elif sent and t == "acknowledged":
        card.update(
            colour="green",
            title=_("Delivered · Reported to the Tax Authority") if d == "delivered" else _("Reported to the Tax Authority"),
            action="refresh",
        )
    elif sent:
        card.update(colour="blue", title=_("Sent to SUMU · waiting for delivery and tax report"), action="refresh")
    elif d == "draft":
        card.update(
            colour="orange",
            title=_("Kept as a draft at SUMU: not sent or reported"),
            action="amend",
            detail=card["error"],
            error=_late_draft_text(doc) if "window" in (card["error"] or "") or "late" in (card["error"] or "").lower() else card["error"],
        )
    elif doc.get("sumu_send_queued") and doc.get("sumu_last_error") and doc.get("sumu_next_attempt_at"):
        from erpnext_sumu_einvoice.utils.send import MAX_TRANSIENT_FAILURES

        failures = frappe.db.count("SUMU Submission Attempt", {"sales_invoice": name, "result": "retry"})
        card.update(
            colour="orange",
            title=_("SUMU not reached yet · next try at {0} (attempt {1} of {2})").format(
                frappe.utils.format_time(doc.sumu_next_attempt_at, "HH:mm"), failures + 1, MAX_TRANSIENT_FAILURES
            ),
            action="send",
        )
    elif doc.get("sumu_send_queued"):
        card.update(colour="blue", title=_("Sending to SUMU…"), action="refresh_page", polling=True)
    elif card["problems"] or doc.get("sumu_last_error"):
        n = len(card["problems"])
        card.update(
            colour="red",
            title=(
                (_("Not sent: 1 thing to fix") if n == 1 else _("Not sent: {0} things to fix").format(n))
                if n
                else _("Not sent to SUMU")
            ),
            action="send",
        )
    else:
        card.update(colour="gray", title=_("Not sent to SUMU yet"), action="send")
    if sent and d not in ("delivered", "skipped", "failed", "rejected") and not tax_bad and t != "acknowledged":
        card["polling"] = True  # the page re-reads the status for a while instead of relying on realtime only
    if not card["problems"] and card.get("error") and card.get("colour") in ("red", "orange") and card.get("action") != "amend":
        card["error_fix"] = _fix_for_error(doc, card.get("detail") or card["error"])

    files = card["files"]
    fmt = lambda v: frappe.utils.format_datetime(v, "dd-MM-yyyy HH:mm") if v else None
    customer = frappe.db.get_value(
        "Customer", doc.customer, ["sumu_peppol_registered", "sumu_peppol_checked_on", "tax_id"], as_dict=True
    ) or {}
    card["details"] = {
        "invoice_type": {"380": _("Tax invoice"), "381": _("Credit note"), "383": _("Debit note"), "386": _("Prepayment invoice")}.get(
            "381" if cint(doc.get("is_return")) else "383" if cint(doc.get("is_debit_note")) else "380", _("Tax invoice")
        ),
        "issue_date": frappe.utils.formatdate(doc.get("sumu_issue_date")) if doc.get("sumu_issue_date") else None,
        "issue_time": doc.get("sumu_issue_time"),
        "uuid": doc.get("sumu_invoice_uuid"),
        "draft_id": doc.get("sumu_draft_id"),
        "buyer": _("On Peppol") if customer.get("sumu_peppol_registered") else (
            _("Not on Peppol") if customer.get("sumu_peppol_checked_on") else (_("B2C buyer") if not customer.get("tax_id") else _("Peppol not checked"))
        ),
        "flags": [l for f, l in (("sumu_flag_export", _("Export")), ("sumu_flag_ecommerce", _("E-commerce")), ("sumu_flag_prepayment", _("Prepayment"))) if doc.get(f)],
        "reason": doc.get("sumu_reason_for_issuance"),
        "tax_report_reason": doc.get("sumu_tax_report_reason"),
        "attempts": frappe.db.count("SUMU Submission Attempt", {"sales_invoice": name}),
        "last_sync": fmt(doc.get("sumu_last_sync_at")),
    }
    card["times"] = [fmt(doc.get("sumu_sent_at")), None, fmt(doc.get("sumu_delivered_at")), fmt(doc.get("sumu_tax_reported_at"))]
    card["steps"] = [
        {"label": _("Sent"), "done": sent},
        {"label": _("Files"), "done": bool(files.get("pdf") and files.get("xml"))},
        {
            "label": _("Delivered") if d != "skipped" else _("No delivery (B2C)"),
            "done": d in ("delivered", "skipped"),
            "failed": d in ("failed", "rejected"),
        },
        {"label": _("Reported"), "done": t == "acknowledged", "failed": tax_bad},
    ]
    return card


# --------------------------------------------------------------------------- company checklist


@frappe.whitelist()
def company_checklist(company: str):
    require_company_admin(company)
    from erpnext_sumu_einvoice.utils.company import _vat_accounts

    doc = frappe.get_doc("Company", company)
    has_key = bool(doc.get("sumu_api_key"))
    env = _("live") if doc.get("sumu_environment") == "live" else _("sandbox")
    steps = []

    connected = has_key and doc.get("sumu_data_consent")
    problem = doc.get("sumu_connection_error")
    since = frappe.utils.format_datetime(doc.get("sumu_connection_error_at"), "dd-MM-yyyy HH:mm") if problem else ""
    steps.append(
        {
            "label": _("Connected to SUMU"),
            "ok": bool(connected) and not problem,
            "detail": (
                _("Problem since {0}: {1}").format(since, problem) if connected and problem
                else env if connected
                else _("enter the API key, tick 'Allow sending data', Save")
            ),
            "action": "sumu_test_connection" if connected else None,
            "action_label": _("Test"),
        }
    )
    linked = bool(doc.get("sumu_taxpayer_id"))
    steps.append(
        {
            "label": _("Taxpayer linked"),
            "ok": linked,
            "detail": (doc.get("sumu_taxpayer_id") or "")[:8] + "…" if linked else _("onboard, or sync an existing one"),
            "action": None if linked else ("sumu_sync_taxpayer" if connected else None),
            "action_label": _("Sync"),
            "action2": None if linked or not connected else "sumu_onboard_taxpayer",
            "action2_label": _("Onboard"),
        }
    )
    on_peppol = doc.get("sumu_peppol_status") == "registered"
    caps = (doc.get("sumu_peppol_capabilities") or "").replace("_", " ").replace(",", ", ")
    steps.append(
        {
            "label": _("On Peppol"),
            "ok": on_peppol,
            "detail": caps or (doc.get("sumu_peppol_status") or "").replace("_", " "),
            "action": None if on_peppol or not linked else "register_peppol",
            "action_label": _("Register"),
        }
    )
    default_tpl = frappe.db.get_value(
        "Sales Taxes and Charges Template", {"company": company, "is_default": 1, "disabled": 0}, "title"
    )
    bad_accounts = []
    missing_reason = []
    for acc in _vat_accounts(company):
        cat, rate = acc.sumu_tax_category_code, frappe.utils.flt(acc.tax_rate)
        if (rate and cat in ("Z", "E", "O")) or (rate == 5 and not cat):
            bad_accounts.append(acc.name)
        elif cat in ("Z", "E") and not acc.sumu_tax_exemption_reason_code:
            missing_reason.append(acc.name)
    vat_ok = bool(default_tpl) and not bad_accounts
    steps.append(
        {
            "label": _("VAT templates"),
            "ok": vat_ok,
            "detail": (default_tpl + " " + _("(default)")) if vat_ok else (
                _("category doesn't match the rate: {0}").format(", ".join(bad_accounts)) if bad_accounts else _("no default template")
            ),
            "action": None if vat_ok else "sumu_create_vat_templates",
            "action_label": _("Create"),
        }
    )
    if missing_reason:
        steps.append(
            {
                "label": _("Zero-rated / exempt reasons"),
                "ok": False,
                "detail": ", ".join(missing_reason),
                "route": ["Form", "Account", missing_reason[0]],
                "action_label": _("Choose reason"),
            }
        )
    hs = frappe.db.count("SUMU HS Code")
    svc = frappe.db.count("SUMU Service Type")
    steps.append(
        {
            "label": _("Oman code lists"),
            "ok": hs > 0 and svc > 0,
            "detail": _("{0} HS codes, {1} service types").format(hs, svc),
            "action": None if (hs and svc) or not connected else ("sumu_sync_hs_codes" if not hs else "sumu_sync_service_types"),
            "action_label": _("Download"),
        }
    )
    return {"steps": steps, "done": sum(1 for s in steps if s["ok"]), "total": len(steps)}


# --------------------------------------------------------------------------- customer / item pills


@frappe.whitelist()
def customer_status(customer: str):
    require_invoice_access("Customer", customer, "read")
    from erpnext_sumu_einvoice.utils.payload import _missing_address_parts, address_payload, clean_vat, customer_address_doc

    c = frappe.get_doc("Customer", customer)
    pills = []
    b2b = bool(clean_vat(c.get("tax_id")) or (c.get("sumu_peppol_id") or "").strip())
    if not b2b:
        return [{"label": _("B2C customer (no VAT)"), "colour": "blue"}]
    if c.get("sumu_peppol_registered"):
        pills.append({"label": _("On Peppol ✓"), "colour": "green"})
    elif c.get("sumu_peppol_checked_on"):
        pills.append({"label": _("Not on Peppol"), "colour": "orange"})
    else:
        pills.append({"label": _("Peppol not checked"), "colour": "gray"})
    addr = customer_address_doc(frappe._dict(customer=customer, customer_address=None))
    address = address_payload(addr) if addr else {}
    if not address.get("address_line_2") and c.get("sumu_address_line_2"):
        address["address_line_2"] = c.sumu_address_line_2
    if not address.get("address_line_3") and c.get("sumu_address_line_3"):
        address["address_line_3"] = c.sumu_address_line_3
    missing = _missing_address_parts(address)
    pills.append(
        {"label": _("Address complete ✓"), "colour": "green"}
        if not missing
        else {"label": _("Address missing: {0}").format(", ".join(missing)), "colour": "red"}
    )
    return pills



# --------------------------------------------------------------------------- inbound panel


@frappe.whitelist()
def inbound_panel(name: str):
    require_invoice_access("SUMU Inbound Document", name, "read")
    doc = frappe.get_doc("SUMU Inbound Document", name)
    files = {}
    for f in frappe.get_all(
        "File",
        filters={"attached_to_doctype": "SUMU Inbound Document", "attached_to_name": name},
        fields=["file_name", "file_url"],
        order_by="creation asc",
    ):
        low = (f.file_name or "").lower()
        if low.endswith(".pdf"):
            files["pdf"] = f.file_url
        elif "tdd" in low:
            files["tdd"] = f.file_url
        elif low.endswith(".xml"):
            files["xml"] = f.file_url
    supplier = None
    if doc.sender_vat_id:
        supplier = frappe.db.get_value("Supplier", {"tax_id": doc.sender_vat_id, "disabled": 0}, "name")
    pi = None
    if doc.purchase_invoice and frappe.db.exists("Purchase Invoice", doc.purchase_invoice):
        pi = frappe.db.get_value(
            "Purchase Invoice", doc.purchase_invoice, ["name", "docstatus", "grand_total", "supplier"], as_dict=True
        )
    has_files = bool(files.get("xml"))
    if pi:
        state, colour, title, action = "bill", "green", _("Purchase Invoice {0} created").format(pi.name) + (
            " · " + (_("submitted") if pi.docstatus == 1 else _("draft, review and submit it"))
        ), "open_pi"
    elif doc.error_message or doc.status == "error":
        state, colour, title, action = "error", "red", _("Needs attention"), "create" if has_files else "fetch"
    elif not doc.company:
        state, colour, title, action = "error", "red", _("No company matched: choose the company"), None
    elif has_files:
        state, colour, title, action = "files", "blue", _("Files ready · create the Purchase Invoice"), "create"
    else:
        state, colour, title, action = "new", "gray", _("Received · download the files from SUMU"), "fetch"
    type_label = {"380": _("Tax invoice"), "381": _("Credit note"), "383": _("Debit note"), "386": _("Prepayment invoice")}.get(
        doc.invoice_type_code or "380", doc.invoice_type_code
    )
    return {
        "state": state,
        "colour": colour,
        "title": title,
        "action": action,
        "error": doc.error_message or doc.files_error,
        "steps": [
            {"label": _("Received"), "done": True, "at": frappe.utils.format_datetime(doc.received_at, "dd-MM-yyyy HH:mm") if doc.received_at else None},
            {"label": _("Files downloaded"), "done": has_files},
            {"label": _("Bill created"), "done": bool(pi)},
        ],
        "supplier_name": doc.get("sender_name") or (frappe.db.get_value("Supplier", supplier, "supplier_name") if supplier else None),
        "supplier_vat": doc.sender_vat_id,
        "supplier": supplier,
        "invoice": doc.invoice_number,
        "type": type_label,
        "issue_date": frappe.utils.formatdate(doc.issue_date) if doc.issue_date else None,
        "currency": doc.currency or "OMR",
        "net": doc.get("net_amount"),
        "vat": doc.get("vat_amount"),
        "total": doc.total_amount,
        "files": files,
        "purchase_invoice": pi,
        "document_id": doc.document_id,
        "uuid": doc.invoice_uuid,
    }
