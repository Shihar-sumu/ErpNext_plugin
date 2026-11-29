# -*- coding: utf-8 -*-
"""
Static lookup tables between ERPNext accounting concepts and SUMU PINT OM payloads.
Mirror of l10n_om_sumu_einvoice/sumu/mapping.py (Odoo source of truth).

Reference: https://docs.joinsumu.com/sending/create-invoice
"""

MOVE_TYPE_TO_INVOICE_CODE = {
    "Sales Invoice": "380",
    "Sales Invoice Return": "381",
}

CORRECTION_INVOICE_CODES = {"381", "383", "261"}

TRANSACTION_TYPE_B2B = "10000000000000000000"
TRANSACTION_TYPE_B2C = "01000000000000000000"

PAYMENT_MEANS_CODES = [
    ("10", "Cash"),
    ("30", "Credit transfer"),
    ("42", "Bank account payment"),
    ("48", "Bank card"),
    ("49", "Direct debit"),
    ("57", "Standing agreement"),
    ("58", "SEPA credit transfer"),
    ("59", "SEPA direct debit"),
    ("97", "Report"),
]

UNIT_CODE_FALLBACKS = {
    "Units": "H87",
    "Unit": "H87",
    "Nos": "H87",
    "Box": "H87",
    "Hours": "HUR",
    "Hour": "HUR",
    "Days": "DAY",
    "Day": "DAY",
    "kg": "KGM",
    "Kg": "KGM",
    "g": "GRM",
    "L": "LTR",
    "Litre": "LTR",
    "m": "MTR",
    "Meter": "MTR",
    "m²": "MTK",
    "m³": "MTQ",
}
DEFAULT_UNIT_CODE = "H87"

PINT_OM_BILLING_CUSTOMIZATION_PREFIX = "urn:peppol:pint:billing-1@om"

PEPPOL_CAPABILITIES = [
    ("billing_invoice", "Billing invoice"),
    ("billing_credit_note", "Billing credit note"),
    ("selfbilling_invoice", "Self-billing invoice"),
    ("selfbilling_credit_note", "Self-billing credit note"),
]
DEFAULT_PEPPOL_CAPABILITIES = ["billing_invoice", "billing_credit_note"]

import re

# Oman VAT number: OM + 10 characters (9 digits + check character). Compiled so callers can use
# OMAN_VAT_RE.match(); re.match(OMAN_VAT_RE, ...) also works with a compiled pattern.
OMAN_VAT_RE = re.compile(r"^OM\d{9}[0-9A-Z]$")

ISSUANCE_REASONS = ("CAN", "QTY", "VAL", "VAT", "OTH")

# ERPNext item type (GS/SV, kept for existing data) -> SUMU item_type (G/S)
ITEM_TYPE_TO_SUMU = {"GS": "G", "SV": "S", "G": "G", "S": "S"}

# Charge reason (UNCL 7161) used for document-level charges when the account has none set.
CHARGE_REASON_FREIGHT = "FC"
CHARGE_REASON_DEFAULT = "ABK"
FREIGHT_WORDS = ("freight", "shipping", "delivery", "transport", "courier", "carriage")


def fallback_tax_category(tax_amount):
    """Prefer sumu_tax_category_code on the Tax Account — this is only a fallback."""
    if tax_amount and tax_amount > 0:
        return "S"
    return "Z"