# -*- coding: utf-8 -*-
"""Sync Oman code lists (HS codes, service types) from SUMU GET /codelist/codes."""
from __future__ import annotations

import html

import frappe
from frappe import _
from frappe.utils import now_datetime

from erpnext_sumu_einvoice.sumu import SumuApiError

HS_LIST_CODE = "HS_CODE"
SERVICE_LIST_CODE = "SERVICE_TYPE"
PAGE_SIZE = 200


def _sumu_company():
    rows = frappe.get_all(
        "Company",
        filters={"sumu_data_consent": 1, "sumu_api_key": ["is", "set"]},
        pluck="name",
        order_by="sumu_taxpayer_id desc",
        limit=1,
    )
    return rows[0] if rows else None


def _upsert_page(doctype, docs):
    """Insert new codes in one statement; update the descriptions of existing ones."""
    rows = []
    for row in docs:
        code = (row.get("code") or "").strip()
        if code:
            rows.append((code, html.unescape(row.get("name") or code).strip(), 1 if row.get("is_active", True) else 0))
    if not rows:
        return 0
    existing = set(frappe.get_all(doctype, filters={"name": ["in", [r[0] for r in rows]]}, pluck="name"))
    now = now_datetime()
    user = frappe.session.user or "Administrator"
    new_rows = [
        (code, code, desc, active, now, now, user, user, 0)
        for code, desc, active in rows
        if code not in existing
    ]
    if new_rows:
        frappe.db.bulk_insert(
            doctype,
            fields=["name", "code", "description", "is_active", "creation", "modified", "owner", "modified_by", "docstatus"],
            values=new_rows,
            ignore_duplicates=True,
        )
    for code, desc, active in rows:
        if code in existing:
            frappe.db.set_value(doctype, code, {"description": desc, "is_active": active}, update_modified=False)
    return len(rows)


def _sync_list(doctype, list_code, raise_errors=False, company=None):
    from erpnext_sumu_einvoice.utils.company import get_sumu_client

    company = company or _sumu_company()
    if not company:
        if raise_errors:
            frappe.throw(_("No company is connected to SUMU yet (API key and consent)."))
        return 0
    client = get_sumu_client(company)
    offset, total = 0, 0
    while True:
        try:
            result = client.list_codes(list_code, limit=PAGE_SIZE, offset=offset) or {}
        except SumuApiError:
            if raise_errors:
                raise
            frappe.log_error(title=f"SUMU code list {list_code} at offset {offset}")
            break
        docs = result.get("docs") or []
        total += _upsert_page(doctype, docs)
        frappe.db.commit()  # nosemgrep
        offset += len(docs)
        if len(docs) < PAGE_SIZE:
            break
    return total


def sync_hs_codes_from_sumu(raise_errors=False, company=None):
    return _sync_list("SUMU HS Code", HS_LIST_CODE, raise_errors, company)


def sync_service_types_from_sumu(raise_errors=False, company=None):
    return _sync_list("SUMU Service Type", SERVICE_LIST_CODE, raise_errors, company)


def sync_hs_codes_job(user=None):
    """Background job started from the Company form; tells the user when it is done."""
    try:
        n = sync_hs_codes_from_sumu(raise_errors=True)
        link_item_legacy_hs_codes()
        frappe.db.commit()  # nosemgrep
        msg, indicator = _("Oman HS codes synced from SUMU: {0} codes.").format(n), "green"
    except SumuApiError as exc:
        msg, indicator = _("HS code sync failed: {0}").format(exc.user_message()), "red"
    except Exception:
        frappe.log_error(title="SUMU HS code sync")
        msg, indicator = _("HS code sync failed. See Error Log."), "red"
    if user:
        frappe.publish_realtime("msgprint", {"message": msg, "indicator": indicator, "title": "SUMU"}, user=user)


def link_item_legacy_service_types():
    """Map Item.sumu_service_type_code text to the Link field after a sync."""
    if not frappe.db.has_column("Item", "sumu_service_type"):
        return
    items = frappe.get_all(
        "Item",
        filters={"sumu_service_type": ["is", "not set"], "sumu_service_type_code": ["is", "set"]},
        fields=["name", "sumu_service_type_code"],
    )
    for row in items:
        code = (row.sumu_service_type_code or "").strip()
        if code and frappe.db.exists("SUMU Service Type", code):
            frappe.db.set_value("Item", row.name, "sumu_service_type", code, update_modified=False)


def link_item_legacy_hs_codes():
    """Map Item.sumu_item_classification_code text to the HS Code link after a sync."""
    if not frappe.db.has_column("Item", "sumu_hs_code"):
        return
    items = frappe.get_all(
        "Item",
        filters={"sumu_hs_code": ["is", "not set"], "sumu_item_classification_code": ["is", "set"]},
        fields=["name", "sumu_item_classification_code"],
    )
    for row in items:
        code = (row.sumu_item_classification_code or "").strip()
        if code and frappe.db.exists("SUMU HS Code", code):
            frappe.db.set_value("Item", row.name, "sumu_hs_code", code, update_modified=False)
