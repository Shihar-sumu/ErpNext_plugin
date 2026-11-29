# -*- coding: utf-8 -*-
"""Apply SUMU's transaction record to a Sales Invoice (status, times, stages, files)."""
import json
from datetime import datetime, timezone

import frappe
from frappe import _
from frappe.utils import get_system_timezone, now_datetime
from zoneinfo import ZoneInfo

from erpnext_sumu_einvoice.sumu import SumuApiError
from erpnext_sumu_einvoice.utils.documents import fetch_final_documents, missing_final_document_kinds

DELIVERY_STATES = {"queued", "sent", "delivered", "failed", "rejected", "skipped", "draft"}
TAX_STATES = {"pending", "submitted", "acknowledged", "rejected", "failed", "self_billing_required", "skipped"}
FINAL_DELIVERY = {"delivered", "failed", "rejected", "skipped"}
FINAL_TAX = {"acknowledged", "rejected", "failed", "self_billing_required", "disregarded", "skipped"}


# Built per call so each request gets its own site's language (a module-level _() would fix the
# first site's language for every site on the bench).
def _event_stages():
    return {
        "draft": (_("Kept as draft at SUMU"), "pending"),
        "queued": (_("Queued at SUMU"), "done"),
        "sent": (_("Sent over Peppol"), "done"),
        "delivered": (_("Delivered to buyer"), "done"),
        "skipped": (_("Delivery skipped (not a Peppol delivery)"), "done"),
        "failed": (_("Delivery failed"), "failed"),
        "rejected": (_("Refused by buyer"), "failed"),
        "tax_reported": (_("Reported to the Tax Authority"), "done"),
        "tax_report_rejected": (_("Tax report rejected"), "failed"),
    }


def _tax_report_stages():
    return {
        "pending": (_("Tax report: pending"), "pending"),
        "submitted": (_("Tax report: submitted"), "pending"),
        "acknowledged": (_("Tax report: acknowledged"), "done"),
        "rejected": (_("Tax report: rejected"), "failed"),
        "failed": (_("Tax report: failed"), "failed"),
        "self_billing_required": (_("Tax report: self-billing required"), "failed"),
        "disregarded": (_("Tax report: disregarded"), "failed"),
        "skipped": (_("Tax report: not required"), "done"),
    }


def sumu_dt(value):
    """SUMU sends UTC ISO times; store them in the system time zone (naive, as Frappe expects)."""
    if not value:
        return None
    try:
        text = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
    except ValueError:
        return str(value).replace("T", " ")[:19]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone(ZoneInfo(get_system_timezone() or "UTC"))
    return local.replace(tzinfo=None, microsecond=0)


def tax_state(tax_report):
    """Map SUMU's tax report block to one state. A disregard is never shown as acknowledged."""
    status = (tax_report or {}).get("status")
    if (tax_report or {}).get("type") == "disregard":
        return "disregarded"
    return status if status in TAX_STATES else None


def _stage_rows(data):
    rows = []
    for event in data.get("events") or []:
        status = event.get("status") or event.get("type")
        label, result = _event_stages().get(status, (status or _("Update"), "done"))
        msg = event.get("message")
        if status == "failed":
            msg = msg or (data.get("delivery") or {}).get("error")
        rows.append({"stage_name": label, "result": result, "at": sumu_dt(event.get("at")), "message": msg})
    tax = tax_state(data.get("tax_report"))
    if tax and not any(r["stage_name"] == _tax_report_stages().get(tax, ("",))[0] for r in rows):
        label, result = _tax_report_stages().get(tax, (_("Tax report"), "pending"))
        tr = data.get("tax_report") or {}
        rows.append(
            {
                "stage_name": label,
                "result": result,
                "at": sumu_dt(tr.get("reported_at")),
                "message": tr.get("disregard_reason") or tr.get("reason"),
            }
        )
    return [{**row, "sequence": i + 1} for i, row in enumerate(rows)]


def _write_stages(invoice_name, data):
    rows = _stage_rows(data)
    if not rows:
        return
    frappe.db.delete(
        "SUMU Processing Stage",
        {"parent": invoice_name, "parenttype": "Sales Invoice", "parentfield": "sumu_stages"},
    )
    for row in rows:
        frappe.get_doc(
            {
                "doctype": "SUMU Processing Stage",
                "parent": invoice_name,
                "parenttype": "Sales Invoice",
                "parentfield": "sumu_stages",
                **row,
            }
        ).db_insert()


def apply_transaction_to_invoice(invoice_name, data, defer_downloads=False):
    current = frappe.db.get_value(
        "Sales Invoice",
        invoice_name,
        ["sumu_delivery_status", "sumu_tax_report_status", "sumu_remote_updated_at", "sumu_issue_date"],
        as_dict=True,
    )
    if not current:
        return
    remote_updated = data.get("updated_at")
    if remote_updated and current.sumu_remote_updated_at and str(remote_updated) < current.sumu_remote_updated_at:
        return  # older than what we already applied

    delivery = data.get("delivery") or {}
    tax_report = data.get("tax_report") or {}
    vals = {
        "sumu_last_sync_at": now_datetime(),
        "sumu_last_response": json.dumps(data, indent=2, default=str),
    }
    if remote_updated:
        vals["sumu_remote_updated_at"] = str(remote_updated)
    for src, dst in (("invoice_uuid", "sumu_invoice_uuid"), ("transaction_id", "sumu_transaction_id"), ("qr_code_tlv", "sumu_qr_code_tlv")):
        if data.get(src):
            vals[dst] = data[src]
    if data.get("issue_date") and not current.sumu_issue_date:
        vals["sumu_issue_date"] = data["issue_date"]

    new_delivery = delivery.get("status") or data.get("status")
    if new_delivery not in DELIVERY_STATES:
        new_delivery = current.sumu_delivery_status
    new_tax = tax_state(tax_report) or current.sumu_tax_report_status
    vals["sumu_delivery_status"] = new_delivery
    vals["sumu_tax_report_status"] = new_tax
    if new_delivery == "rejected" or (new_delivery == "failed" and delivery.get("response_code") == "RE"):
        vals["sumu_buyer_refused"] = 1
    if delivery.get("delivered_at"):
        vals["sumu_delivered_at"] = sumu_dt(delivery["delivered_at"])
    if tax_report.get("reported_at"):
        vals["sumu_tax_reported_at"] = sumu_dt(tax_report["reported_at"])
    if tax_report.get("type"):
        vals["sumu_tax_report_type"] = tax_report["type"]
    reason = tax_report.get("disregard_reason") or tax_report.get("reason")
    vals["sumu_tax_report_reason"] = reason or None

    errors = []
    if new_delivery in ("failed", "rejected"):
        errors.append(_("Delivery {0}: {1}").format(new_delivery, delivery.get("error") or delivery.get("reason") or "-"))
    if new_tax in ("rejected", "failed", "self_billing_required", "disregarded"):
        errors.append(_("Tax report {0}: {1}").format(new_tax, reason or "-"))
    if errors:
        vals["sumu_last_error"] = "\n".join(errors)
    elif new_delivery in ("queued", "sent", "delivered", "skipped") and new_tax in ("pending", "submitted", "acknowledged", "skipped"):
        vals["sumu_last_error"] = None

    frappe.db.set_value("Sales Invoice", invoice_name, vals, update_modified=False)
    _write_stages(invoice_name, data)
    from erpnext_sumu_einvoice.utils.send import notify_form

    notify_form(invoice_name)

    missing = missing_final_document_kinds(invoice_name, new_delivery, new_tax)
    if missing:
        if defer_downloads:
            frappe.db.set_value("Sales Invoice", invoice_name, "sumu_documents_pending", 1, update_modified=False)
        else:
            try:
                fetch_final_documents(invoice_name)
            except Exception:
                frappe.db.set_value("Sales Invoice", invoice_name, "sumu_documents_pending", 1, update_modified=False)

    if (new_delivery, new_tax) != (current.sumu_delivery_status, current.sumu_tax_report_status):
        frappe.get_doc(
            {
                "doctype": "Comment",
                "comment_type": "Info",
                "reference_doctype": "Sales Invoice",
                "reference_name": invoice_name,
                "content": _("SUMU: delivery {0}, tax report {1}").format(new_delivery, new_tax),
            }
        ).insert(ignore_permissions=True)


def sync_invoice(invoice_name, defer_downloads=False):
    """GET the transaction from SUMU and apply it. Raises SumuApiError on API errors."""
    from erpnext_sumu_einvoice.utils.company import get_sumu_client

    inv = frappe.db.get_value(
        "Sales Invoice", invoice_name, ["company", "sumu_transaction_id", "sumu_draft_id"], as_dict=True
    )
    tx = inv.sumu_transaction_id or inv.sumu_draft_id
    if not tx:
        frappe.throw(_("{0} has not been sent to SUMU yet.").format(invoice_name))
    taxpayer_id = frappe.db.get_value("Company", inv.company, "sumu_taxpayer_id")
    data = get_sumu_client(inv.company).get_transaction(tx, taxpayer_id=taxpayer_id)
    apply_transaction_to_invoice(invoice_name, data, defer_downloads=defer_downloads)
    return data


def sync_invoice_in_background(invoice):
    try:
        sync_invoice(invoice, defer_downloads=False)
        frappe.db.commit()  # nosemgrep
    except Exception:
        frappe.db.rollback()
        frappe.log_error(title=f"SUMU sync {invoice}")


def run_sync_unfinished(limit=50):
    """Scheduled: invoices whose delivery or tax report is not final, least recently synced first."""
    rows = frappe.get_all(
        "Sales Invoice",
        filters={"docstatus": ["!=", 0], "sumu_transaction_id": ["is", "set"]},
        or_filters=[
            ["sumu_delivery_status", "not in", list(FINAL_DELIVERY)],
            ["sumu_tax_report_status", "not in", list(FINAL_TAX)],
        ],
        fields=["name"],
        order_by="sumu_last_sync_at asc",
        limit=limit,
    )
    for row in rows:
        try:
            sync_invoice(row.name, defer_downloads=True)
            frappe.db.commit()  # nosemgrep
        except SumuApiError as exc:
            frappe.db.rollback()
            if exc.is_auth_error or exc.is_rate_limited:
                break
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"SUMU sync {row.name}")


def find_invoice_by_transaction(transaction_id, company_names=None):
    filters = {"sumu_transaction_id": transaction_id}
    if company_names:
        filters["company"] = ["in", company_names]
    rows = frappe.get_all("Sales Invoice", filters=filters, pluck="name", limit=1)
    return rows[0] if rows else None


def companies_for_taxpayer(taxpayer_id):
    return frappe.get_all("Company", filters={"sumu_taxpayer_id": taxpayer_id}, pluck="name")


def log_submission(*args, **kwargs):
    """Old API, kept so external callers don't break. Attempts are logged by utils.send."""
    return None
