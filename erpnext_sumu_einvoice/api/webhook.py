# -*- coding: utf-8 -*-
import hashlib
import hmac
import json
import logging
import time

import frappe

from erpnext_sumu_einvoice.sumu import SumuApiError
from erpnext_sumu_einvoice.utils.company import get_sumu_client
from erpnext_sumu_einvoice.utils.sync import apply_transaction_to_invoice, companies_for_taxpayer, find_invoice_by_transaction

_logger = logging.getLogger(__name__)
SIGNATURE_MAX_AGE = 300
HANDLED_EVENTS = {
    "transaction.delivered",
    "transaction.failed",
    "transaction.rejected",
    "tax_report.acknowledged",
    "tax_report.rejected",
    "tax_report.disregarded",
    "document.received",
}


# Guest endpoint by design: SUMU calls it without a session; every request is checked against the
# HMAC signature (X-Sumu-Signature) before anything is read or written.
@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep
def receive():
    """SUMU webhook endpoint: POST /api/method/erpnext_sumu_einvoice.api.webhook.receive"""
    body = handle_sumu_webhook()
    frappe.db.commit()  # nosemgrep
    return body


def handle_sumu_webhook():
    raw_body = frappe.request.get_data()
    headers = frappe.request.headers
    secret = frappe.db.get_default("sumu_webhook_secret")
    if not secret:
        return _json_response(503, error="webhook secret not configured")
    if not _verify_signature(raw_body, headers.get("X-Sumu-Signature", ""), secret):
        return _json_response(401, error="invalid signature")
    try:
        payload = json.loads(raw_body)
    except ValueError:
        return _json_response(400, error="invalid JSON")
    event_id = payload.get("id") or headers.get("X-Sumu-Event-Id")
    event_type = payload.get("type")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    if not event_id or not event_type:
        return _json_response(400, error="missing event id or type")

    if _is_duplicate(event_id):
        return _json_response(200, ok=True, duplicate=True)

    # signature verified above: act as Administrator to update the invoice for SUMU
    frappe.set_user("Administrator")  # nosemgrep
    event_log_name = _create_event_log(event_id, event_type, payload)
    try:
        state, message = _dispatch(event_type, data, event_id)
        _finish_event(event_log_name, state, message)
    except Exception as exc:
        _logger.exception("SUMU webhook failed")
        _finish_event(event_log_name, "failed", str(exc)[:250])
        return _json_response(500, ok=False, error=str(exc))
    if state == "failed":
        return _json_response(500, ok=False, error=message)
    return _json_response(200, ok=True, result=state, message=message)


def _json_response(status, **body):
    frappe.local.response["http_status_code"] = status
    return body


def _verify_signature(raw_body, header, secret):
    parts = {}
    for part in (header or "").split(","):
        if "=" in part:
            key, value = part.split("=", 1)
            parts[key.strip()] = value.strip()
    ts, v1 = parts.get("t"), parts.get("v1")
    if not ts or not v1:
        return False
    expected = hmac.new(secret.strip().encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(v1.lower(), expected):
        return False
    try:
        if time.time() - float(ts) > SIGNATURE_MAX_AGE:
            return False
    except ValueError:
        return False
    return True


def _is_duplicate(event_id):
    state = frappe.db.get_value("SUMU Webhook Event", {"event_id": event_id}, "state")
    return state in ("done", "ignored")


def _create_event_log(event_id, event_type, payload):
    existing = frappe.db.get_value("SUMU Webhook Event", {"event_id": event_id}, "name")
    if existing:  # an earlier attempt failed: process it again
        frappe.db.set_value("SUMU Webhook Event", existing, "state", "processing")
        return existing
    doc = frappe.get_doc(
        {
            "doctype": "SUMU Webhook Event",
            "event_id": event_id,
            "event_type": event_type,
            "payload": json.dumps(payload, indent=2, default=str),
            "state": "processing",
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name


def _finish_event(name, state, message):
    if not name:
        return
    frappe.db.set_value("SUMU Webhook Event", name, {"state": state, "result_message": message})


def _dispatch(event_type, data, event_id):
    if event_type not in HANDLED_EVENTS:
        return "ignored", f"unhandled {event_type}"
    taxpayer_id = data.get("recipient_taxpayer_id") or data.get("taxpayer_id")
    companies = companies_for_taxpayer(taxpayer_id) if taxpayer_id else []
    if event_type == "document.received":
        _store_inbound(companies[:1] if companies else None, data, event_id)
        return "done", "inbound stored"
    if not companies:
        return "ignored", "taxpayer not found"
    transaction_id = data.get("transaction_id") or data.get("document_id")
    if not transaction_id:
        return "ignored", "no transaction id"
    invoice = find_invoice_by_transaction(transaction_id, companies) or frappe.db.get_value(
        "Sales Invoice", {"sumu_draft_id": transaction_id, "company": ["in", companies]}, "name"
    )
    if not invoice:
        return "ignored", f"no invoice for {transaction_id}"
    company = frappe.db.get_value("Sales Invoice", invoice, "company")
    consent = frappe.db.get_value("Company", company, "sumu_data_consent")
    if not consent:
        return "ignored", "data consent off"
    try:
        client = get_sumu_client(company, timeout=5)
        txn = client.get_transaction(transaction_id, taxpayer_id=taxpayer_id)
    except SumuApiError as exc:
        frappe.enqueue("erpnext_sumu_einvoice.tasks.poll_sumu_changes", queue="short")
        return "done", f"deferred to feed: {exc.message}"
    apply_transaction_to_invoice(invoice, txn, defer_downloads=True)
    return "done", f"{invoice} updated"


def _store_inbound(company, data, event_id):
    from erpnext_sumu_einvoice.utils.inbound import upsert_from_feed

    company_name = company[0] if isinstance(company, (list, tuple)) else company
    if not company_name:
        upsert_item = {**data, "direction": "inbound"}
        txn = upsert_item.get("transaction_id") or upsert_item.get("document_id")
        if txn:
            upsert_from_feed(None, {**upsert_item, "event_id": event_id})
        return
    item = {**data, "direction": "inbound", "event_id": event_id}
    upsert_from_feed(company_name, item)
    frappe.enqueue("erpnext_sumu_einvoice.tasks.fetch_pending_documents", queue="short")