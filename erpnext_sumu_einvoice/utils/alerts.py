# -*- coding: utf-8 -*-
"""Company-level SUMU problems: shown on the setup checklist and sent to the admins once, so a revoked key
or a long outage doesn't go unnoticed while every invoice quietly fails."""
import frappe
from frappe import _
from frappe.utils import now_datetime

from erpnext_sumu_einvoice.utils.permissions import COMPANY_ROLES

NOTIFY_EVERY_SECONDS = 6 * 3600


def _admins():
    users = frappe.get_all(
        "Has Role",
        filters={"role": ["in", list(COMPANY_ROLES)], "parenttype": "User"},
        pluck="parent",
        distinct=True,
    )
    return [
        u
        for u in users
        if u not in ("Administrator", "Guest")
        and frappe.db.get_value("User", u, ["enabled", "user_type"]) == (1, "System User")
    ] or ["Administrator"]


def record_problem(company, text, notify=True):
    """Store the problem on the Company and tell the admins (at most every few hours per company)."""
    if not company:
        return
    frappe.db.set_value(
        "Company",
        company,
        {"sumu_connection_error": text[:1000], "sumu_connection_error_at": now_datetime()},
        update_modified=False,
    )
    if not notify:
        return
    cache_key = f"sumu_alert_sent:{company}"
    if frappe.cache.get_value(cache_key):
        return
    frappe.cache.set_value(cache_key, 1, expires_in_sec=NOTIFY_EVERY_SECONDS)
    subject = _("SUMU e-invoicing problem for {0}").format(company)
    body = text + "<br><br>" + _("Invoices are not being sent until this is fixed. Open the company's SUMU setup.")
    for user in _admins():
        try:
            frappe.get_doc(
                {
                    "doctype": "Notification Log",
                    "for_user": user,
                    "type": "Alert",
                    "subject": subject,
                    "email_content": body,
                    "document_type": "Company",
                    "document_name": company,
                }
            ).insert(ignore_permissions=True)
        except Exception:
            frappe.log_error(title="SUMU alert")


def clear_problem(company):
    if company and frappe.db.get_value("Company", company, "sumu_connection_error"):
        frappe.db.set_value(
            "Company", company, {"sumu_connection_error": None, "sumu_connection_error_at": None}, update_modified=False
        )
        frappe.cache.delete_value(f"sumu_alert_sent:{company}")
