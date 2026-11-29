# -*- coding: utf-8 -*-
"""The send state machine: the only place that creates or issues an invoice at SUMU.

Outcome per SUMU answer (plan.md section 7.2):

- 202 ``queued``           -> sent; transaction id, UUID, issue date/time stored
- 202/200 ``draft``        -> kept as a draft at SUMU (late, or schematron) with SUMU's reason
- 400                      -> needs attention, every issue listed; not retried
- 401 / 403 / 404          -> needs attention with a clear reason; not retried
- 409 in progress          -> retried shortly with the same key and body
- 409 number used          -> the existing draft or transaction is found and linked
- 409 key reused           -> new key next time; needs attention
- 0 / 429 / 5xx            -> retried with the same key and body after 2, 5, 10, 20, 30 minutes
"""
import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime
from frappe.utils.file_lock import LockTimeoutError
from frappe.utils.synchronization import filelock

from erpnext_sumu_einvoice.sumu import SumuApiError
from erpnext_sumu_einvoice.utils.company import get_sumu_client
from erpnext_sumu_einvoice.utils.payload import (
    LATE_LIMIT_MIN,
    SumuCheckError,
    idempotency_key,
    minutes_since_issue,
    presend_check,
    resolve_transaction_type,
)

# Short first: a B2B invoice must reach SUMU within 1 hour of its issue time. The queue runs every minute.
RETRY_DELAYS_MIN = (2, 5, 10, 20, 30)
MAX_TRANSIENT_FAILURES = 5


class SendResult(dict):
    """{"state": ..., "message": ..., "indicator": ...}"""

    def __init__(self, state, message, indicator="blue", **extra):
        super().__init__(state=state, message=message, indicator=indicator, **extra)


# --------------------------------------------------------------------------- helpers


def _log_attempt(doc, result, attempt_no, key, payload=None, exc=None, response=None, message=None):
    row = {
        "doctype": "SUMU Submission Attempt",
        "sales_invoice": doc.name,
        "result": result,
        "attempted_at": now_datetime(),
        "attempt_no": attempt_no,
        "idempotency_key": key,
        "issue_date": (payload or {}).get("issue_date"),
        "issue_time": (payload or {}).get("issue_time"),
    }
    if exc is not None:
        row.update(
            http_status=exc.status_code,
            error_code=exc.error_code,
            message=(message or exc.user_message())[:5000],
            request_id=exc.request_id,
        )
    elif response is not None:
        row.update(
            http_status=response.http_status,
            transaction_id=response.get("transaction_id"),
            request_id=response.request_id,
            message=(message or response.message or "")[:5000],
        )
    elif message:
        row["message"] = message[:5000]
    frappe.get_doc(row).insert(ignore_permissions=True)


def _warnings_text(response):
    lines = []
    for w in response.warnings:
        if w.get("message"):
            lines.append(f"- {w['message']}")
    return "\n".join(lines)


def _problems_text(problems):
    return "\n".join(f"- {p}" for p in problems)


def notify_form(name):
    """Tell an open Sales Invoice form to refresh its SUMU card (without touching 'modified')."""
    frappe.publish_realtime("sumu_update", {"name": name}, doctype="Sales Invoice", docname=name, after_commit=True)


def _set(doc, values):
    # SUMU fields are read-only bookkeeping: don't move 'modified', or the open form would get
    # "has been modified after you have opened it" on its next action.
    doc.db_set(values, update_modified=False)
    notify_form(doc.name)


def _attempt_no(doc):
    return cint(doc.get("sumu_send_attempts")) + 1


def _retry_at(doc):
    failures = frappe.db.count("SUMU Submission Attempt", {"sales_invoice": doc.name, "result": "retry"})
    delay = RETRY_DELAYS_MIN[min(max(failures - 1, 0), len(RETRY_DELAYS_MIN) - 1)]
    return add_to_date(now_datetime(), minutes=delay)


def find_existing_transaction(client, doc, status=None):
    """Look up SUMU's record for this invoice number (draft or issued)."""
    taxpayer_id = frappe.db.get_value("Company", doc.company, "sumu_taxpayer_id")
    for page in range(5):
        params = {
            "taxpayer_id": taxpayer_id,
            "direction": "outbound",
            "order": "desc",
            "limit": 100,
            "offset": page * 100,
        }
        if status:
            params["status"] = status
        try:
            result = client.list_transactions(params=params) or {}
        except SumuApiError:
            return None
        rows = result.get("docs") or []
        for row in rows:
            if row.get("invoice_number") == doc.name:
                return row
        if len(rows) < 100:
            return None
    return None


# --------------------------------------------------------------------------- outcomes


def _on_accepted(doc, response, attempt_no, key, payload):
    from erpnext_sumu_einvoice.utils.alerts import clear_problem

    clear_problem(doc.company)
    tx = response.get("transaction_id")
    _set(
        doc,
        {
            "sumu_transaction_id": tx,
            "sumu_document_id": response.get("document_id") or tx,
            "sumu_invoice_uuid": response.get("invoice_uuid"),
            "sumu_issue_date": payload.get("issue_date"),
            "sumu_issue_time": payload.get("issue_time"),
            "sumu_delivery_status": response.status if response.status in ("queued", "sent", "delivered", "skipped") else "queued",
            "sumu_tax_report_status": "pending",
            "sumu_last_error": None,
            "sumu_send_queued": 0,
            "sumu_next_attempt_at": None,
            "sumu_pending_key": None,
            "sumu_pending_body": None,
            "sumu_send_attempts": attempt_no,
            "sumu_sent_at": now_datetime(),
            "sumu_documents_pending": 1,
            "sumu_documents_attempts": 0,
            "sumu_draft_id": None,
        },
    )
    _log_attempt(doc, "success", attempt_no, key, payload, response=response, message=response.message or "Accepted")
    frappe.enqueue(
        "erpnext_sumu_einvoice.utils.sync.sync_invoice_in_background",
        queue="short",
        enqueue_after_commit=True,
        invoice=doc.name,
    )
    return SendResult(
        "sent",
        _("Sent to SUMU. Transaction {0}. Delivery and the tax report are updated automatically.").format(tx),
        "green",
        transaction_id=tx,
    )


def _on_draft(doc, response, attempt_no, key, payload):
    draft_id = response.get("transaction_id")
    reason = response.message or ""
    warnings = _warnings_text(response)
    text = _("SUMU kept this invoice as a draft: it was not sent to the buyer or reported.")
    if reason:
        text += "\n" + reason
    if warnings:
        text += "\n" + warnings
    tx_type = resolve_transaction_type(doc)
    if minutes_since_issue(doc) > LATE_LIMIT_MIN.get(tx_type, 60):
        text += "\n" + _(
            "The invoice is past the {0} submission window. Cancel and amend it in ERPNext so it gets today's "
            "date and time, then send the amended invoice."
        ).format(_("1-hour B2B") if tx_type == "b2b" else _("24-hour B2C"))
    _set(
        doc,
        {
            "sumu_draft_id": draft_id,
            "sumu_delivery_status": "draft",
            "sumu_last_error": text,
            "sumu_send_queued": 0,
            "sumu_next_attempt_at": None,
            "sumu_pending_key": None,
            "sumu_pending_body": None,
            "sumu_send_attempts": attempt_no,
            "sumu_issue_date": payload.get("issue_date"),
            "sumu_issue_time": payload.get("issue_time"),
        },
    )
    _log_attempt(doc, "draft", attempt_no, key, payload, response=response, message=text)
    return SendResult("draft", text, "orange", draft_id=draft_id)


def _on_needs_attention(doc, attempt_no, key, payload, text, exc=None, result="failed"):
    _set(
        doc,
        {
            "sumu_last_error": text,
            "sumu_send_queued": 0,
            "sumu_next_attempt_at": None,
            "sumu_pending_key": None,
            "sumu_pending_body": None,
            "sumu_send_attempts": attempt_no,
            "sumu_delivery_status": "draft" if doc.get("sumu_draft_id") else "not_sent",
        },
    )
    if key:
        _log_attempt(doc, result, attempt_no, key, payload, exc=exc, message=text)
    return SendResult("needs_attention", text, "red")


def _on_retry(doc, attempt_no, key, payload, exc):
    failures = frappe.db.count("SUMU Submission Attempt", {"sales_invoice": doc.name, "result": "retry"}) + 1
    if failures >= MAX_TRANSIENT_FAILURES:
        text = _(
            "SUMU failed {0} times in a row ({1}). Sending is stopped for this invoice. Contact SUMU support "
            "with request id {2}, then use Send to SUMU again."
        ).format(failures, exc.user_message(), exc.request_id or "-")
        _log_attempt(doc, "retry", attempt_no, key, payload, exc=exc)
        _set(doc, {"sumu_last_error": text, "sumu_send_queued": 0, "sumu_next_attempt_at": None})
        from erpnext_sumu_einvoice.utils.alerts import record_problem

        record_problem(doc.company, _("Sending {0} failed {1} times: {2}").format(doc.name, failures, exc.user_message()))
        return SendResult("needs_attention", text, "red")
    when = _retry_at(doc)
    text = exc.user_message()
    _set(
        doc,
        {
            "sumu_last_error": text,
            "sumu_send_queued": 1,
            "sumu_next_attempt_at": when,
            "sumu_pending_key": key,
            "sumu_pending_body": json.dumps(payload, default=str),
        },
    )
    _log_attempt(doc, "retry", attempt_no, key, payload, exc=exc)
    return SendResult("retry", text + "\n" + _("Next try at {0}.").format(when), "orange")


def _link_existing(doc, client, attempt_no, key, payload, exc):
    row = find_existing_transaction(client, doc)
    if not row:
        return _on_needs_attention(
            doc,
            attempt_no,
            key,
            payload,
            _("SUMU says invoice number {0} is already used, but no matching transaction was found. "
              "Check Transactions on the SUMU dashboard.").format(doc.name),
            exc,
        )
    if row.get("status") == "draft":
        doc.db_set("sumu_draft_id", row.get("transaction_id"), update_modified=False)
        return _on_needs_attention(
            doc,
            attempt_no,
            key,
            payload,
            _("SUMU holds draft {0} for this invoice number. Send again to issue the draft.").format(
                row.get("transaction_id")
            ),
            exc,
        )
    _set(
        doc,
        {
            "sumu_transaction_id": row.get("transaction_id"),
            "sumu_document_id": row.get("transaction_id"),
            "sumu_invoice_uuid": row.get("invoice_uuid"),
            "sumu_issue_date": row.get("issue_date") or payload.get("issue_date"),
            "sumu_issue_time": payload.get("issue_time"),
            "sumu_delivery_status": row.get("status") or "queued",
            "sumu_last_error": None,
            "sumu_send_queued": 0,
            "sumu_pending_key": None,
            "sumu_pending_body": None,
            "sumu_documents_pending": 1,
        },
    )
    _log_attempt(doc, "success", attempt_no, key, payload, exc=exc, message="Linked to the existing SUMU transaction")
    return SendResult(
        "sent",
        _("This invoice was already issued at SUMU (transaction {0}); it is now linked.").format(row.get("transaction_id")),
        "green",
    )


# --------------------------------------------------------------------------- main


def send_invoice(name):
    """Send one invoice. Never raises for a SUMU answer: the outcome is stored on the invoice and
    returned. Raises only when the invoice can't be sent at all (permissions, lock)."""
    try:
        with filelock(f"sumu_send_{frappe.scrub(name)}", timeout=2):
            return _send_locked(name)
    except LockTimeoutError:
        return SendResult(
            "in_progress", _("{0} is being sent to SUMU right now. Refresh in a moment.").format(name), "blue"
        )


def _send_locked(name):
    doc = frappe.get_doc("Sales Invoice", name)
    if doc.get("sumu_transaction_id") and doc.get("sumu_delivery_status") != "draft":
        return SendResult(
            "already_sent", _("Already sent to SUMU (transaction {0}).").format(doc.sumu_transaction_id), "green"
        )

    attempt_no = _attempt_no(doc)
    pending_key = doc.get("sumu_pending_key")
    pending_body = doc.get("sumu_pending_body")
    if pending_key and pending_body:
        # retry of a request whose answer we never got: same key, same body
        key, payload = pending_key, json.loads(pending_body)
        attempt_no = cint(doc.get("sumu_send_attempts")) + 1
    else:
        try:
            problems, payload = presend_check(doc)
        except SumuCheckError as exc:
            problems, payload = exc.problems, None
        if problems:
            text = _("Not sent to SUMU. Fix these first:") + "\n" + _problems_text(problems)
            return _on_needs_attention(doc, attempt_no - 1, None, None, text)
        key = idempotency_key(doc, attempt_no)
        doc.db_set({"sumu_pending_key": key, "sumu_pending_body": json.dumps(payload, default=str)}, update_modified=False)
        frappe.db.commit()  # nosemgrep

    try:
        client = get_sumu_client(doc.company)
    except frappe.ValidationError as exc:
        return _on_needs_attention(doc, attempt_no, None, payload, str(exc))

    try:
        if doc.get("sumu_draft_id"):
            try:
                response = client.issue_draft(doc.sumu_draft_id, payload, key)
            except SumuApiError as exc:
                if exc.status_code != 404:
                    raise
                doc.db_set("sumu_draft_id", None, update_modified=False)
                response = client.create_invoice(payload, idempotency_key=key)
        else:
            response = client.create_invoice(payload, idempotency_key=key)
    except SumuApiError as exc:
        return _handle_error(doc, client, attempt_no, key, payload, exc)

    if response.is_draft:
        return _on_draft(doc, response, attempt_no, key, payload)
    return _on_accepted(doc, response, attempt_no, key, payload)


def _handle_error(doc, client, attempt_no, key, payload, exc):
    if exc.is_retryable:
        return _on_retry(doc, attempt_no, key, payload, exc)
    if exc.status_code == 409:
        kind = exc.conflict_kind()
        if kind == "in_progress":
            return _on_retry(doc, attempt_no, key, payload, exc)
        if kind == "number_used":
            return _link_existing(doc, client, attempt_no, key, payload, exc)
        return _on_needs_attention(
            doc,
            attempt_no,
            key,
            payload,
            _("SUMU refused the request (409): {0}").format(exc.details_as_text()),
            exc,
        )
    if exc.is_schematron:
        row = find_existing_transaction(client, doc, status="draft")
        if row:
            doc.db_set("sumu_draft_id", row.get("transaction_id"), update_modified=False)
        text = _("SUMU found errors in the invoice:") + "\n" + exc.details_as_text()
        if row:
            text += "\n" + _("SUMU keeps draft {0} for this number. Fix the invoice data and send again.").format(
                row.get("transaction_id")
            )
        return _on_needs_attention(doc, attempt_no, key, payload, text, exc)
    if exc.status_code == 400:
        text = _("SUMU refused the invoice:") + "\n" + exc.details_as_text()
        return _on_needs_attention(doc, attempt_no, key, payload, text, exc)
    if exc.status_code == 401:
        from erpnext_sumu_einvoice.utils.alerts import record_problem

        record_problem(doc.company, exc.user_message())
    return _on_needs_attention(doc, attempt_no, key, payload, exc.user_message(), exc)


# --------------------------------------------------------------------------- entry points


def send_in_background(invoice):
    """Background job (auto-send on submit, queue). Records the outcome, never raises."""
    try:
        send_invoice(invoice)
        frappe.db.commit()  # nosemgrep
    except Exception:
        frappe.db.rollback()
        frappe.log_error(title=f"SUMU send {invoice}")


def enqueue_send(invoice):
    frappe.enqueue(
        "erpnext_sumu_einvoice.utils.send.send_in_background",
        queue="short",
        job_id=f"sumu-send-{invoice}",
        deduplicate=True,
        enqueue_after_commit=True,
        invoice=invoice,
    )


def run_send_queue(limit=20):
    """Scheduled: send invoices queued for (re)try whose time has come. Oldest first."""
    now = now_datetime()
    rows = frappe.get_all(
        "Sales Invoice",
        filters={"docstatus": 1, "sumu_send_queued": 1},
        or_filters=[["sumu_next_attempt_at", "is", "not set"], ["sumu_next_attempt_at", "<=", now]],
        fields=["name"],
        order_by="sumu_next_attempt_at asc, modified asc",
        limit=limit,
    )
    for row in rows:
        send_in_background(row.name)
