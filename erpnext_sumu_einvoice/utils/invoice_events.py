# -*- coding: utf-8 -*-
"""Sales Invoice document events."""
import frappe
from frappe import _
from frappe.utils import cint

from erpnext_sumu_einvoice.sumu import SumuApiError


def _company_connected(company):
    row = frappe.db.get_value(
        "Company", company, ["sumu_data_consent", "sumu_taxpayer_id", "sumu_auto_send"], as_dict=True
    )
    return row if row and row.sumu_data_consent and row.sumu_taxpayer_id else None


# SUMU state that belongs to one submission. Frappe's Amend copies even no-copy fields, so an amended
# invoice would otherwise start with the cancelled invoice's error, draft, attempts and times.
SUMU_STATE_FIELDS = (
    "sumu_transaction_id", "sumu_document_id", "sumu_invoice_uuid", "sumu_delivery_status", "sumu_tax_report_status",
    "sumu_issue_date", "sumu_issue_time", "sumu_sent_at", "sumu_delivered_at", "sumu_tax_reported_at",
    "sumu_last_error", "sumu_draft_id", "sumu_send_queued", "sumu_buyer_refused", "sumu_last_sync_at",
    "sumu_documents_pending", "sumu_documents_error", "sumu_documents_attempts", "sumu_tax_report_type",
    "sumu_tax_report_reason", "sumu_qr_code_tlv", "sumu_last_response", "sumu_send_attempts",
    "sumu_next_attempt_at", "sumu_pending_key", "sumu_pending_body", "sumu_remote_updated_at",
)


def _reset_amended(doc):
    """A new amendment starts clean at SUMU. If the cancelled invoice was never issued (typically kept as a
    late draft), it also takes the current date and time, so it isn't late again."""
    original = frappe.db.get_value(
        "Sales Invoice", doc.amended_from, ["sumu_transaction_id", "sumu_delivery_status"], as_dict=True
    ) or {}
    for f in SUMU_STATE_FIELDS:
        if doc.meta.has_field(f):
            doc.set(f, None)
    doc.set("sumu_stages", [])
    never_issued = not original.get("sumu_transaction_id") or original.get("sumu_delivery_status") == "draft"
    if never_issued and cint(doc.get("set_posting_time")):
        doc.set_posting_time = 0


def validate(doc, method=None):
    if doc.docstatus not in (0, 1) or doc.get("_action") not in (None, "save", "submit") or not _company_connected(doc.company):
        return
    if doc.is_new() and doc.get("amended_from"):
        _reset_amended(doc)
    if not cint(doc.get("set_posting_time")) and doc.docstatus in (0, 1) and not doc.get("sumu_transaction_id"):
        # The e-invoice issue time is the posting time: keep it at "now" until the invoice is submitted,
        # so an invoice saved earlier (or amended) is never sent with an old time (B2B 1-hour rule).
        doc.posting_date = frappe.utils.nowdate()
        doc.posting_time = frappe.utils.nowtime()
    if doc.docstatus != 0:
        return
    if not doc.get("sumu_transaction_type") and doc.customer:
        from erpnext_sumu_einvoice.utils.payload import resolve_transaction_type

        doc.sumu_transaction_type = resolve_transaction_type(doc)
    if cint(doc.get("is_return")) and not doc.get("sumu_reason_for_issuance"):
        doc.sumu_reason_for_issuance = "CAN"
    elif cint(doc.get("is_debit_note")) and not doc.get("sumu_reason_for_issuance"):
        doc.sumu_reason_for_issuance = "VAL"


def before_submit(doc, method=None):
    """Stop an invoice that SUMU would refuse before it is booked, while it can still be edited."""
    company = _company_connected(doc.company)
    if not company or cint(doc.get("is_consolidated")):
        return
    from erpnext_sumu_einvoice.utils.payload import late_problem, presend_check

    problems, _payload = presend_check(doc)
    problems = [p for p in problems if "Submit the Sales Invoice first" not in p]
    late = late_problem(doc)
    if late:
        problems.append(late)
    if not problems:
        return
    text = "<br>".join("• " + frappe.utils.escape_html(p) for p in problems)
    if cint(company.sumu_auto_send):
        frappe.throw(
            _("This invoice can't be e-invoiced yet. Fix these, then submit:") + "<br>" + text,
            title=_("SUMU e-invoice check"),
        )
    frappe.msgprint(_("This invoice can't be sent to SUMU yet:") + "<br>" + text, indicator="orange")


def on_submit(doc, method=None):
    company = _company_connected(doc.company)
    if not company or cint(doc.get("is_consolidated")):
        return
    from erpnext_sumu_einvoice.utils.payload import invoice_warnings

    for warning in invoice_warnings(doc):
        frappe.msgprint(warning, title=_("Check the e-invoice"), indicator="orange")
    if not cint(company.sumu_auto_send):
        return
    from erpnext_sumu_einvoice.utils.send import enqueue_send

    doc.db_set({"sumu_delivery_status": "not_sent", "sumu_send_queued": 1}, update_modified=False)
    enqueue_send(doc.name)
    frappe.msgprint(
        _("Sending to SUMU in the background. The Fawtara tab shows the result in a few seconds."),
        indicator="blue",
        alert=True,
    )


def before_cancel(doc, method=None):
    if doc.get("sumu_transaction_id") and doc.get("sumu_delivery_status") != "draft":
        reported = doc.get("sumu_tax_report_status") == "acknowledged"
        frappe.throw(
            (
                _("{0} has been issued through SUMU (transaction {1}) and reported to the Tax Authority.")
                if reported
                else _("{0} has been issued through SUMU (transaction {1}) and is being reported to the Tax Authority.")
            ).format(doc.name, doc.sumu_transaction_id)
            + " "
            + _("It can't be cancelled: issue a credit note (Create > Return / Credit Note) instead."),
            title=_("Issued e-invoice"),
        )
    draft_id = doc.get("sumu_draft_id")
    if draft_id:
        from erpnext_sumu_einvoice.utils.company import get_sumu_client

        try:
            get_sumu_client(doc.company).delete_draft(draft_id)
        except SumuApiError as exc:
            if exc.status_code != 404:
                frappe.throw(
                    _("Could not delete SUMU draft {0}: {1}").format(draft_id, exc.user_message()),
                    title=_("SUMU"),
                )
        doc.db_set({"sumu_draft_id": None, "sumu_delivery_status": "not_sent"}, update_modified=False)
    if doc.get("sumu_send_queued"):
        doc.db_set("sumu_send_queued", 0, update_modified=False)
