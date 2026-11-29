# -*- coding: utf-8 -*-
import re

import frappe
from frappe import _

from erpnext_sumu_einvoice.utils.payload import hs_code_published


def before_save_item(doc, method=None):
    kind = doc.get("sumu_item_type") or "GS"
    if doc.get("sumu_hs_code"):
        doc.sumu_item_classification_code = doc.sumu_hs_code
    hs = (doc.get("sumu_item_classification_code") or "").strip()
    if hs:
        doc.sumu_item_classification_code = hs
        if kind == "GS" and not re.fullmatch(r"\d{12}", hs):
            frappe.msgprint(
                _("Oman HS codes have 12 digits; {0} will be refused by SUMU.").format(hs),
                indicator="orange",
                alert=True,
            )
        elif kind == "GS" and not hs_code_published(hs):
            frappe.msgprint(
                _("HS code {0} is not on Oman's published list, so SUMU will refuse invoices with this item. "
                  "Choose a code from the Oman HS Code list.").format(hs),
                indicator="orange",
                alert=True,
            )
        elif kind == "GS" and not doc.get("sumu_hs_code") and frappe.db.exists("SUMU HS Code", hs):
            doc.sumu_hs_code = hs  # a valid code typed in the old text field: link it to the list
    if doc.get("sumu_service_type"):
        doc.sumu_service_type_code = frappe.db.get_value("SUMU Service Type", doc.sumu_service_type, "code")
    elif kind == "GS":
        doc.sumu_service_type_code = "00000000"


@frappe.whitelist()
def hs_code_status(code: str | None = None):
    """For the item form: is the code on the published Oman list?"""
    code = (code or "").strip()
    return {"valid_format": bool(re.fullmatch(r"\d{12}", code)), "published": bool(code) and hs_code_published(code)}
