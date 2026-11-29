# -*- coding: utf-8 -*-
"""Who may call which SUMU action (plan.md section 8)."""
import frappe
from frappe import _

SUMU_MANAGER = "SUMU Manager"
COMPANY_ROLES = ("System Manager", "Accounts Manager", SUMU_MANAGER)


def _deny():
    frappe.throw(_("You are not permitted to use SUMU e-invoicing actions."), frappe.PermissionError)


def require_company_admin(company=None):
    """Settings, keys, onboarding, Peppol registration, webhooks, code lists."""
    if frappe.session.user == "Guest" or frappe.get_user().doc.user_type != "System User":
        _deny()
    if not set(COMPANY_ROLES) & set(frappe.get_roles()):
        _deny()
    if company and not frappe.has_permission("Company", "read", company):
        _deny()


def require_invoice_access(doctype, name, ptype="write"):
    """Send, retry, sync, download: the user must be allowed to change (or read) that document."""
    if frappe.session.user == "Guest" or frappe.get_user().doc.user_type != "System User":
        _deny()
    if not frappe.has_permission(doctype, ptype, name):
        _deny()


def ensure_role():
    if not frappe.db.exists("Role", SUMU_MANAGER):
        frappe.get_doc(
            {"doctype": "Role", "role_name": SUMU_MANAGER, "desk_access": 1, "is_custom": 1}
        ).insert(ignore_permissions=True)
