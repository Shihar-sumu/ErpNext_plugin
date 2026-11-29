# -*- coding: utf-8 -*-
"""Inbound Peppol documents — parity with Odoo sumu.inbound.document."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt, now_datetime
from frappe.utils.file_lock import LockTimeoutError
from frappe.utils.file_manager import save_file
from frappe.utils.synchronization import filelock

from erpnext_sumu_einvoice.sumu import SumuApiError
from erpnext_sumu_einvoice.utils.company import get_sumu_client
from erpnext_sumu_einvoice.utils.ubl_import import create_purchase_invoice_from_ubl

DOWNLOAD_MAX_ATTEMPTS = 5


def upsert_from_feed(company_name, item):
    if item.get("direction") != "inbound":
        return
    txn = item.get("transaction_id") or item.get("document_id")
    if not txn:
        return
    name = frappe.db.get_value("SUMU Inbound Document", {"document_id": txn}, "name")
    vals = _vals_from_transaction(item, company_name)
    if name:
        if not company_name:
            vals.pop("company", None)
        frappe.db.set_value("SUMU Inbound Document", name, vals, update_modified=True)
        return name
    vals.update(
        {"doctype": "SUMU Inbound Document", "document_id": txn, "status": "received", "files_pending": 1}
    )
    if item.get("event_id"):
        vals["event_id"] = item["event_id"]
    return frappe.get_doc(vals).insert(ignore_permissions=True).name


def _vals_from_transaction(item, company):
    """Map a SUMU transaction (feed row or GET) or a document.received webhook payload."""
    sender = item.get("sender") or {}
    totals = item.get("totals") or {}
    summary = item.get("summary") or {}
    vals = {
        "company": company,
        "invoice_number": item.get("invoice_number") or summary.get("invoice_number"),
        "invoice_uuid": item.get("invoice_uuid"),
        "invoice_type_code": item.get("document_type_code") or item.get("invoice_type_code") or "380",
        "sender_vat_id": sender.get("vat_id") or item.get("sender_vat_id"),
        "sender_participant_id": sender.get("participant_id") or item.get("sender_participant_id"),
        "sender_name": sender.get("name") or item.get("sender_name"),
        "received_at": _dt(item.get("received_at") or item.get("created_at")) or now_datetime(),
        "issue_date": item.get("issue_date") or summary.get("issue_date"),
        "currency": totals.get("currency") or summary.get("currency") or item.get("invoice_currency_code"),
        "net_amount": flt(totals.get("total_excluding_tax") or summary.get("total_excluding_tax")),
        "vat_amount": flt(totals.get("total_tax") or summary.get("total_tax")),
        "total_amount": flt(totals.get("total_including_tax") or summary.get("total_including_tax") or item.get("total_amount")),
    }
    if not vals["total_amount"] and (vals["net_amount"] or vals["vat_amount"]):
        # document.received carries only the tax-exclusive amount and the tax (no gross total)
        vals["total_amount"] = flt(vals["net_amount"] + vals["vat_amount"], 3)
    if not vals["net_amount"] and not vals["vat_amount"] and not vals["total_amount"]:
        # nothing known yet: don't overwrite amounts with zeros
        for key in ("net_amount", "vat_amount", "total_amount"):
            vals.pop(key)
    if not vals.get("sender_name") and vals.get("sender_vat_id"):
        vals["sender_name"] = frappe.db.get_value(
            "Supplier", {"tax_id": vals["sender_vat_id"], "disabled": 0}, "supplier_name"
        ) or frappe.db.get_value("Company", {"tax_id": vals["sender_vat_id"]}, "company_name")
    return {k: v for k, v in vals.items() if v not in (None, "")}


def _dt(value):
    from erpnext_sumu_einvoice.utils.sync import sumu_dt

    return sumu_dt(value)


def _inbound_xml_content(inbound_name):
    """The supplier's invoice XML (never the Tax Data Document, which is also an .xml)."""
    files = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": "SUMU Inbound Document",
            "attached_to_name": inbound_name,
            "file_name": ["like", "%.xml"],
        },
        fields=["name", "file_name"],
        order_by="creation desc",
    )
    for f in files:
        if "tdd" in (f.file_name or "").lower():
            continue
        content = frappe.get_doc("File", f.name).get_content()
        head = (content[:600].decode("utf-8", "ignore") if isinstance(content, bytes) else str(content)[:600])
        if "TaxData" in head:
            continue
        return content
    return None


@frappe.whitelist(methods=["POST"])
def fetch_inbound_files(name: str):
    from erpnext_sumu_einvoice.utils.permissions import require_invoice_access

    require_invoice_access("SUMU Inbound Document", name, "write")
    doc = frappe.get_doc("SUMU Inbound Document", name)
    if not doc.document_id or not doc.company:
        frappe.throw(_("Missing document ID or company."))
    refresh_from_sumu(doc)
    errors = _download_inbound_files(doc)
    _record_download_result(doc.name, errors)
    if errors:
        frappe.msgprint(_("Some files failed: {0}").format(errors), indicator="orange")
    else:
        frappe.msgprint(_("Downloaded inbound files."), indicator="green")


def refresh_from_sumu(doc):
    """Update sender, amounts and dates from SUMU's transaction record."""
    try:
        client = get_sumu_client(doc.company)
        taxpayer_id = frappe.db.get_value("Company", doc.company, "sumu_taxpayer_id")
        data = client.get_transaction(doc.document_id, taxpayer_id=taxpayer_id) or {}
    except SumuApiError:
        return
    vals = _vals_from_transaction({**data, "direction": "inbound"}, doc.company)
    vals.pop("company", None)
    if vals:
        frappe.db.set_value("SUMU Inbound Document", doc.name, vals, update_modified=True)
        doc.reload()


def _download_inbound_files(doc):
    client = get_sumu_client(doc.company)
    taxpayer_id = frappe.db.get_value("Company", doc.company, "sumu_taxpayer_id")
    label = (doc.invoice_number or doc.document_id).replace("/", "_")
    errors = []
    have = {
        f.file_name
        for f in frappe.get_all(
            "File",
            filters={"attached_to_doctype": "SUMU Inbound Document", "attached_to_name": doc.name},
            fields=["file_name"],
        )
    }
    for kind, filename in (
        ("invoice.xml", f"SUMU-INBOUND-{label}.xml"),
        ("invoice.pdf", f"SUMU-INBOUND-{label}.pdf"),
        ("tdd.xml", f"SUMU-INBOUND-{label}-TDD.xml"),
    ):
        if any(h.startswith(filename.rsplit(".", 1)[0]) for h in have):
            continue
        try:
            response = client.download_document(doc.document_id, kind=kind, taxpayer_id=taxpayer_id)
        except SumuApiError as exc:
            if kind != "tdd.xml":
                errors.append(f"{kind}: {exc.message}")
            continue
        if not response.content:
            continue
        save_file(filename, response.content, "SUMU Inbound Document", doc.name, is_private=1)
        if kind == "invoice.xml":
            doc.db_set("has_xml", 1, update_modified=False)
            _fill_sender_from_xml(doc, response.content)
        if kind == "invoice.pdf":
            doc.db_set("has_pdf", 1, update_modified=False)
    return "; ".join(errors)


def _fill_sender_from_xml(doc, xml_bytes):
    """SUMU's feed and webhook carry only the sender's VAT number and Peppol ID; the supplier's name
    is in the invoice XML. Fill what is still empty."""
    if doc.get("sender_name") and doc.get("sender_vat_id"):
        return
    try:
        from erpnext_sumu_einvoice.utils.ubl_import import parse_ubl

        parsed = parse_ubl(xml_bytes)
    except Exception:
        return
    vals = {}
    if not doc.get("sender_name") and parsed.get("supplier_name"):
        vals["sender_name"] = parsed["supplier_name"][:140]
    if not doc.get("sender_vat_id") and parsed.get("supplier_vat"):
        vals["sender_vat_id"] = parsed["supplier_vat"]
    if vals:
        doc.db_set(vals, update_modified=False)


def _record_download_result(name, error):
    doc = frappe.db.get_value(
        "SUMU Inbound Document",
        name,
        ["has_xml", "has_pdf", "files_attempts"],
        as_dict=True,
    )
    if doc.get("has_xml") and doc.get("has_pdf"):
        frappe.db.set_value(
            "SUMU Inbound Document",
            name,
            {"files_pending": 0, "files_attempts": 0, "files_error": None},
            update_modified=False,
        )
        return
    attempts = (doc.get("files_attempts") or 0) + 1
    give_up = attempts >= DOWNLOAD_MAX_ATTEMPTS
    frappe.db.set_value(
        "SUMU Inbound Document",
        name,
        {
            "files_pending": 0 if give_up else 1,
            "files_attempts": attempts,
            "files_error": (error or _("not available yet"))[:250],
        },
        update_modified=False,
    )


@frappe.whitelist(methods=["POST"])
def create_draft_purchase_invoice(name: str):
    return create_purchase_invoice(name)


@frappe.whitelist(methods=["POST"])
def create_purchase_invoice(name: str):
    from erpnext_sumu_einvoice.utils.permissions import require_invoice_access

    require_invoice_access("SUMU Inbound Document", name, "write")
    if not frappe.has_permission("Purchase Invoice", "create"):
        frappe.throw(_("You are not permitted to create Purchase Invoices."), frappe.PermissionError)
    try:
        with filelock(f"sumu_inbound_{frappe.scrub(name)}", timeout=2):
            return _create_purchase_invoice(name)
    except LockTimeoutError:
        frappe.throw(_("A Purchase Invoice is being created for this document right now."))


def _create_purchase_invoice(name):
    doc = frappe.get_doc("SUMU Inbound Document", name)
    if not doc.company:
        frappe.throw(_("Assign a company first."))
    if doc.purchase_invoice:
        frappe.throw(_("Already linked to {0}.").format(doc.purchase_invoice))

    xml = _inbound_xml_content(doc.name)
    if not xml:
        fetch_inbound_files(name)
        xml = _inbound_xml_content(doc.name)
    if not xml:
        doc.db_set({"status": "unlinked", "error_message": _("UBL XML not available from SUMU yet.")})
        frappe.throw(_("The invoice XML is not available from SUMU yet. Click Fetch from SUMU and try again."))

    try:
        pi_name = create_purchase_invoice_from_ubl(
            xml, doc.company, doc.name, doc.document_id, received_at=doc.received_at
        )
    except Exception as exc:
        doc.db_set({"status": "error", "error_message": str(exc)[:500]})
        raise

    doc.db_set({"purchase_invoice": pi_name, "status": "linked", "error_message": None})
    _sync_files_to_purchase_invoice(doc.name, pi_name)
    frappe.msgprint(_("Purchase Invoice {0} created.").format(pi_name), indicator="green")
    return pi_name


def _sync_files_to_purchase_invoice(inbound_name, pi_name):
    for f in frappe.get_all(
        "File",
        filters={"attached_to_doctype": "SUMU Inbound Document", "attached_to_name": inbound_name},
        fields=["file_name", "name"],
    ):
        content = frappe.get_doc("File", f.name).get_content()
        save_file(f.file_name, content, "Purchase Invoice", pi_name, is_private=1)


def cron_fetch_inbound_files():
    rows = frappe.get_all(
        "SUMU Inbound Document",
        filters={"files_pending": 1, "company": ["is", "set"]},
        pluck="name",
        limit=20,
    )
    for name in rows:
        try:
            doc = frappe.get_doc("SUMU Inbound Document", name)
            err = _download_inbound_files(doc)
            _record_download_result(name, err)
            frappe.db.commit()  # nosemgrep
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"SUMU inbound fetch {name}")