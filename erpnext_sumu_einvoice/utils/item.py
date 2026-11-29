# -*- coding: utf-8 -*-
import re

import frappe
from frappe import _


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
    if doc.get("sumu_service_type"):
        doc.sumu_service_type_code = frappe.db.get_value("SUMU Service Type", doc.sumu_service_type, "code")
    elif kind == "GS":
        doc.sumu_service_type_code = "00000000"
