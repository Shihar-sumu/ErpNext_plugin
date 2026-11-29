# -*- coding: utf-8 -*-
"""Scheduled jobs. Each record is handled on its own: one failure never stops the batch."""
import frappe
from frappe.utils import add_days, now_datetime

from erpnext_sumu_einvoice.sumu import SumuApiError
from erpnext_sumu_einvoice.utils.codelist_sync import (
    link_item_legacy_hs_codes,
    link_item_legacy_service_types,
    sync_hs_codes_from_sumu,
    sync_service_types_from_sumu,
)
from erpnext_sumu_einvoice.utils.company import get_sumu_client
from erpnext_sumu_einvoice.utils.documents import cron_fetch_pending_outbound
from erpnext_sumu_einvoice.utils.inbound import upsert_from_feed
from erpnext_sumu_einvoice.utils.sync import apply_transaction_to_invoice, run_sync_unfinished


def _connected_companies():
    return frappe.get_all(
        "Company",
        filters={"sumu_data_consent": 1, "sumu_taxpayer_id": ["is", "set"], "sumu_api_key": ["is", "set"]},
        pluck="name",
    )


def poll_sumu_changes():
    seen = 0
    for company in _connected_companies():
        try:
            seen += poll_changes_for_company(company)
            frappe.db.commit()  # nosemgrep
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"SUMU changes feed {company}")
    return seen


def poll_changes_for_company(company, max_pages=10, raise_errors=False):
    doc = frappe.get_doc("Company", company)
    client = get_sumu_client(company)
    cursor = doc.get("sumu_feed_cursor") or (
        add_days(now_datetime(), -7).strftime("%Y-%m-%dT%H:%M:%S") + "Z"
    )
    offset = doc.get("sumu_feed_offset") or 0
    count = 0
    for _page in range(max_pages):
        try:
            result = client.list_changes(cursor, taxpayer_id=doc.sumu_taxpayer_id, limit=100, offset=offset)
        except SumuApiError as exc:
            if exc.status_code == 401:
                from erpnext_sumu_einvoice.utils.alerts import record_problem

                record_problem(company, exc.user_message())
            if raise_errors:
                raise
            break
        if _page == 0:
            from erpnext_sumu_einvoice.utils.alerts import clear_problem

            clear_problem(company)
        items = (result or {}).get("docs") or []
        if not items:
            break
        for item in items:
            try:
                if item.get("direction") == "outbound" and item.get("transaction_id"):
                    inv = frappe.get_all(
                        "Sales Invoice",
                        filters={"sumu_transaction_id": item["transaction_id"], "company": company},
                        pluck="name",
                        limit=1,
                    ) or frappe.get_all(
                        "Sales Invoice",
                        filters={"sumu_draft_id": item["transaction_id"], "company": company},
                        pluck="name",
                        limit=1,
                    )
                    if inv:
                        apply_transaction_to_invoice(inv[0], item, defer_downloads=True)
                elif item.get("direction") == "inbound":
                    upsert_from_feed(company, item)
                count += 1
            except Exception:
                frappe.log_error(title=f"SUMU feed item {item.get('transaction_id')}")
        last = items[-1].get("updated_at") or cursor
        if last == cursor and len(items) == 100:
            offset += len(items)
        else:
            cursor, offset = last, 0
        frappe.db.set_value(
            "Company",
            company,
            {"sumu_feed_cursor": cursor, "sumu_feed_offset": offset, "sumu_feed_last_run_at": now_datetime()},
            update_modified=False,
        )
        if len(items) < 100:
            break
    return count


def send_queued_invoices():
    from erpnext_sumu_einvoice.utils.send import run_send_queue

    run_send_queue()


def sync_pending_transactions():
    run_sync_unfinished()


def fetch_pending_documents():
    from erpnext_sumu_einvoice.utils.inbound import cron_fetch_inbound_files

    cron_fetch_pending_outbound()
    cron_fetch_inbound_files()


def sync_hs_codes():
    sync_hs_codes_from_sumu()
    link_item_legacy_hs_codes()


def sync_service_types():
    sync_service_types_from_sumu()
    link_item_legacy_service_types()
