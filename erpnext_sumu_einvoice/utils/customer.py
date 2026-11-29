# -*- coding: utf-8 -*-
import re

import frappe
from frappe import _
from frappe.utils import now_datetime

from erpnext_sumu_einvoice.sumu.mapping import OMAN_VAT_RE


def derive_peppol_id(tax_id):
    vat = re.sub(r"\s", "", tax_id or "").upper()
    if vat and OMAN_VAT_RE.match(vat):
        return f"0248:{vat}"
    return None


@frappe.whitelist()
def derive_peppol_id_for_ui(tax_id: str | None = None):
    return derive_peppol_id(tax_id)


def _default_company():
    company = frappe.defaults.get_user_default("Company")
    if company and frappe.db.get_value("Company", company, "sumu_data_consent"):
        return company
    rows = frappe.get_all("Company", filters={"sumu_data_consent": 1, "sumu_api_key": ["is", "set"]}, pluck="name", limit=1)
    return rows[0] if rows else company


def check_customer_on_peppol(customer_name, company=None):
    """Look the customer's Peppol ID up through SUMU and store the answer on the customer."""
    from erpnext_sumu_einvoice.sumu import SumuApiError
    from erpnext_sumu_einvoice.utils.company import get_sumu_client

    customer = frappe.get_doc("Customer", customer_name)
    participant = (customer.get("sumu_peppol_id") or "").strip() or derive_peppol_id(customer.get("tax_id"))
    if not participant:
        return {
            "state": "missing",
            "indicator": "orange",
            "message": _("Set the customer's Oman VAT number (Tax ID) or Peppol ID first."),
        }
    try:
        data = get_sumu_client(company or _default_company()).lookup_participant(participant) or {}
    except SumuApiError as exc:
        return {"state": "error", "indicator": "red", "message": exc.user_message()}
    registered = bool(data.get("registered"))
    frappe.db.set_value(
        "Customer",
        customer.name,
        {
            "sumu_peppol_id": participant,
            "sumu_peppol_registered": 1 if registered else 0,
            "sumu_peppol_checked_on": now_datetime(),
        },
        update_modified=False,
    )
    if registered:
        return {
            "state": "registered",
            "indicator": "green",
            "registered": True,
            "message": _("{0} ({1}) is registered on Peppol and receives e-invoices.").format(customer.name, participant),
        }
    return {
        "state": "not_registered",
        "indicator": "orange",
        "registered": False,
        "message": _(
            "{0} ({1}) is not on Peppol. B2B invoices to this customer are still reported to the Tax Authority; "
            "SUMU delivers them through its fallback address."
        ).format(customer.name, participant)
        + (" " + data.get("reason") if data.get("reason") and "SML" not in data.get("reason") else ""),
    }


@frappe.whitelist(methods=["POST"])
def check_peppol_participant(customer: str | None = None, company: str | None = None, participant_id: str | None = None):
    from erpnext_sumu_einvoice.utils.permissions import require_invoice_access

    if not customer:
        frappe.throw(_("Save the customer first."))
    require_invoice_access("Customer", customer, "write")
    return check_customer_on_peppol(customer, company)


def before_save_customer(doc, method=None):
    current = (doc.get("sumu_peppol_id") or "").strip()
    if not doc.is_new() and doc.has_value_changed("tax_id"):
        old = doc.get_doc_before_save()
        old_derived = derive_peppol_id(old.get("tax_id")) if old else None
        # The Peppol ID was derived from the old VAT number (or empty): follow the new VAT number, and
        # forget the old Peppol check. A Peppol ID typed by hand that isn't the VAT-based one is kept.
        if not current or current == old_derived:
            doc.sumu_peppol_id = derive_peppol_id(doc.get("tax_id")) or ""
            doc.sumu_peppol_registered = 0
            doc.sumu_peppol_checked_on = None
            return
    if current:
        doc.sumu_peppol_id = current
        return
    peppol = derive_peppol_id(doc.get("tax_id"))
    if peppol:
        doc.sumu_peppol_id = peppol
