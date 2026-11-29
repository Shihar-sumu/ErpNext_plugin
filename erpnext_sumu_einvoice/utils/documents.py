# -*- coding: utf-8 -*-
"""SUMU's PDF, UBL XML and Tax Data Document, attached to the Sales Invoice once."""

import frappe
from frappe import _
from frappe.utils.file_manager import save_file

from erpnext_sumu_einvoice.sumu import SumuApiError

DOWNLOAD_MAX_ATTEMPTS = 5
KINDS = ("invoice.pdf", "invoice.xml", "tdd.xml")
LABELS = {"invoice.pdf": "PDF", "invoice.xml": "invoice XML", "tdd.xml": "Tax Data Document"}


def file_name_for(invoice_name, kind):
    stem = {"invoice.pdf": "invoice", "invoice.xml": "invoice", "tdd.xml": "tdd"}[kind]
    ext = kind.rsplit(".", 1)[-1]
    return f"SUMU-{stem}-{invoice_name}.{ext}".replace("/", "_")


def existing_attachment(invoice_name, kind):
    """The File for this kind, matching both the new and the older naming."""
    stem = "tdd" if kind == "tdd.xml" else "invoice"
    ext = kind.rsplit(".", 1)[-1]
    rows = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": "Sales Invoice",
            "attached_to_name": invoice_name,
            "file_name": ["like", f"SUMU-{stem}%{ext}"],
        },
        fields=["name", "file_url", "file_name"],
        order_by="creation desc",
    )
    for row in rows:
        if kind == "invoice.xml" and "tdd" in row.file_name.lower():
            continue
        return row
    return None


def missing_final_document_kinds(invoice_name, delivery_status=None, tax_report_status=None):
    doc = frappe.db.get_value(
        "Sales Invoice",
        invoice_name,
        ["sumu_transaction_id", "sumu_delivery_status", "sumu_tax_report_status"],
        as_dict=True,
    )
    if not doc or not doc.sumu_transaction_id:
        return []
    delivery_status = delivery_status or doc.sumu_delivery_status
    tax_report_status = tax_report_status or doc.sumu_tax_report_status
    kinds = []
    if delivery_status in ("queued", "sent", "delivered", "skipped", "failed", "rejected"):
        kinds += [k for k in ("invoice.pdf", "invoice.xml") if not existing_attachment(invoice_name, k)]
    if tax_report_status == "acknowledged" and not existing_attachment(invoice_name, "tdd.xml"):
        kinds.append("tdd.xml")
    return kinds


def download_one(doc, kind, client=None):
    """Download one document and attach it (reusing an existing attachment). Returns the File row."""
    from erpnext_sumu_einvoice.utils.company import get_sumu_client

    found = existing_attachment(doc.name, kind)
    if found:
        return found
    client = client or get_sumu_client(doc.company)
    taxpayer_id = frappe.db.get_value("Company", doc.company, "sumu_taxpayer_id")
    response = client.download_document(doc.sumu_transaction_id, kind=kind, taxpayer_id=taxpayer_id)
    if not response.content:
        raise SumuApiError(status_code=404, error_code="NOT_FOUND_ERROR", message=_("{0} is not available yet").format(LABELS[kind]))
    f = save_file(file_name_for(doc.name, kind), response.content, "Sales Invoice", doc.name, is_private=1)
    return frappe._dict(name=f.name, file_url=f.file_url, file_name=f.file_name)


def fetch_final_documents(invoice_name, defer_error=True):
    from erpnext_sumu_einvoice.utils.company import get_sumu_client

    doc = frappe.get_doc("Sales Invoice", invoice_name)
    if not doc.get("sumu_transaction_id"):
        return []
    client = get_sumu_client(doc.company)
    errors, saved = [], []
    for kind in missing_final_document_kinds(invoice_name):
        try:
            saved.append(download_one(doc, kind, client))
        except SumuApiError as exc:
            errors.append(f"{LABELS[kind]}: {exc.message}")
    if errors:
        attempts = (doc.get("sumu_documents_attempts") or 0) + 1
        give_up = attempts >= DOWNLOAD_MAX_ATTEMPTS
        frappe.db.set_value(
            "Sales Invoice",
            doc.name,
            {
                "sumu_documents_error": "; ".join(errors)[:140],
                "sumu_documents_pending": 0 if give_up else 1,
                "sumu_documents_attempts": attempts,
            },
            update_modified=False,
        )
        if not defer_error:
            frappe.throw(_("Some SUMU files could not be downloaded: {0}").format("; ".join(errors)))
    elif not missing_final_document_kinds(invoice_name):
        frappe.db.set_value(
            "Sales Invoice",
            doc.name,
            {"sumu_documents_pending": 0, "sumu_documents_error": None, "sumu_documents_attempts": 0},
            update_modified=False,
        )
    return saved


def cron_fetch_pending_outbound(limit=30):
    rows = frappe.get_all(
        "Sales Invoice",
        filters={"docstatus": ["!=", 0], "sumu_transaction_id": ["is", "set"], "sumu_documents_pending": 1},
        fields=["name"],
        order_by="modified asc",
        limit=limit,
    )
    for row in rows:
        try:
            fetch_final_documents(row.name)
            frappe.db.commit()  # nosemgrep
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"SUMU fetch documents {row.name}")
