# -*- coding: utf-8 -*-
"""Parse PINT OM UBL 2.1 (Invoice / CreditNote) for inbound Purchase Invoices."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

def _flt(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0

UBL_NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}
INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
CREDIT_NS = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"


def _child(parent, local_name):
    if parent is None:
        return None
    for el in parent:
        if _local_tag(el.tag) == local_name:
            return el
    return None


def _txt(node, local_name):
    el = _child(node, local_name)
    if el is None or el.text is None:
        return None
    return el.text.strip()


def _first_descendant(node, local_name):
    for el in node.iter():
        if _local_tag(el.tag) == local_name:
            return el
    return None


def _find_descendant(node, chain):
    cur = node
    for name in chain:
        cur = _child(cur, name)
        if cur is None:
            return None
    return cur


def _local_tag(tag):
    return tag.split("}")[-1] if "}" in tag else tag


def _root_kind(root):
    tag = _local_tag(root.tag)
    if tag == "CreditNote":
        return "in_refund", CREDIT_NS
    return "in_invoice", INVOICE_NS


def parse_ubl(xml_bytes):
    root = ET.fromstring(xml_bytes)
    kind, _doc_ns = _root_kind(root)
    inv_number = _txt(root, "ID")
    inv_uuid = _txt(root, "UUID")
    issue_date = _txt(root, "IssueDate")
    type_code = _txt(root, "InvoiceTypeCode") or _txt(root, "CreditNoteTypeCode")
    currency = _txt(root, "DocumentCurrencyCode") or "OMR"
    customization = _txt(root, "CustomizationID") or ""

    supplier_party = _child(_first_descendant(root, "AccountingSupplierParty"), "Party")
    supplier_vat = None
    supplier_name = None
    if supplier_party is not None:
        supplier_name = _txt(_find_descendant(supplier_party, ["PartyLegalEntity"]), "RegistrationName") or _txt(
            _find_descendant(supplier_party, ["PartyName"]), "Name"
        )
        supplier_vat = _txt(_find_descendant(supplier_party, ["PartyTaxScheme"]), "CompanyID")
        if not supplier_vat:
            endpoint = _child(supplier_party, "EndpointID")
            if endpoint is not None and endpoint.text:
                supplier_vat = re.sub(r"^0248:", "", endpoint.text.strip(), flags=re.I)

    monetary = _first_descendant(root, "LegalMonetaryTotal")
    payable = _child(monetary, "PayableAmount") if monetary is not None else None
    total = _flt(payable.text) if payable is not None and payable.text else 0

    tax_total_el = _child(_first_descendant(root, "TaxTotal"), "TaxAmount")
    tax_amount = _flt(tax_total_el.text) if tax_total_el is not None and tax_total_el.text else 0

    line_tag = "CreditNoteLine" if kind == "in_refund" else "InvoiceLine"
    lines = []
    for line in root.iter():
        if _local_tag(line.tag) != line_tag:
            continue
        qty_el = _child(line, "InvoicedQuantity")
        if qty_el is None:
            qty_el = _child(line, "CreditedQuantity")
        qty = _flt(qty_el.text) if qty_el is not None and qty_el.text else 1
        item = _find_descendant(line, ["Item"])
        item_name = _txt(item, "Name") if item is not None else "Line"
        price_el = _find_descendant(_find_descendant(line, ["Price"]), ["PriceAmount"])
        if price_el is None:
            price_el = _child(_find_descendant(line, ["Price"]), "PriceAmount")
        rate = _flt(price_el.text) if price_el is not None and price_el.text else 0
        if not rate and qty:
            ext = _child(line, "LineExtensionAmount")
            if ext is not None and ext.text:
                rate = _flt(ext.text) / qty
        tax_pct = 0
        cat = _find_descendant(_find_descendant(item, ["ClassifiedTaxCategory"]) if item else None, ["Percent"])
        if cat is not None and cat.text:
            tax_pct = _flt(cat.text)
        seller_id = _txt(_find_descendant(item, ["SellersItemIdentification"]), "ID") if item is not None else None
        lines.append({"item_name": item_name, "qty": qty, "rate": rate, "tax_percent": tax_pct, "seller_item_id": seller_id})

    return {
        "move_type": kind,
        "invoice_number": inv_number,
        "invoice_uuid": inv_uuid,
        "issue_date": issue_date,
        "invoice_type_code": type_code,
        "currency": currency,
        "customization_id": customization,
        "supplier_vat": supplier_vat,
        "supplier_name": supplier_name,
        "total_amount": total,
        "tax_amount": tax_amount,
        "lines": lines,
        "is_pint_om": PINT_OM_PREFIX in customization,
    }


PINT_OM_PREFIX = "urn:peppol:pint:billing-1@om"


def _company_expense_account(company):
    import frappe

    account = frappe.get_cached_value("Company", company, "default_expense_account")
    if account:
        return account
    rows = frappe.get_all(
        "Account",
        filters={"company": company, "is_group": 0, "root_type": "Expense", "disabled": 0},
        pluck="name",
        limit=1,
    )
    return rows[0] if rows else None


def _default_supplier_group():
    import frappe

    leaf = frappe.get_all(
        "Supplier Group",
        filters={"is_group": 0},
        pluck="name",
        limit=1,
    )
    if leaf:
        return leaf[0]
    return frappe.db.get_single_value("Buying Settings", "supplier_group") or "All Supplier Groups"


def ensure_supplier(parsed, company):
    import frappe
    from frappe import _
    vat = (parsed.get("supplier_vat") or "").strip()
    name = parsed.get("supplier_name") or vat or _("Unknown supplier")
    if vat:
        existing = frappe.db.get_value("Supplier", {"tax_id": vat, "disabled": 0}, "name")
        if existing:
            return existing
    existing = frappe.db.get_value("Supplier", {"supplier_name": name}, "name")
    if existing:
        return existing
    doc = frappe.get_doc(
        {
            "doctype": "Supplier",
            "supplier_name": name,
            "supplier_group": _default_supplier_group(),
            "tax_id": vat or None,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name


def _match_item(line, supplier):
    """An existing purchase Item for the supplier's line: by the supplier's item code (Item > Supplier Items >
    Supplier Part Number), then by the exact item name. None: the line stays free text for review."""
    import frappe

    seller_id = (line.get("seller_item_id") or "").strip()
    if seller_id:
        item = frappe.db.get_value("Item Supplier", {"supplier": supplier, "supplier_part_no": seller_id}, "parent")
        if item:
            return item
    name = (line.get("item_name") or "").strip()
    if name:
        rows = frappe.get_all(
            "Item", filters={"item_name": name, "disabled": 0, "is_purchase_item": 1}, pluck="name", limit=2
        )
        if len(rows) == 1:
            return rows[0]
    return None


def _vat_account(company, rate):
    import frappe

    chosen = frappe.get_cached_value("Company", company, "sumu_purchase_vat_account") if rate else None
    if chosen:
        return chosen
    rows = frappe.get_all(
        "Account",
        filters={"company": company, "account_type": "Tax", "is_group": 0, "disabled": 0},
        fields=["name", "tax_rate", "account_name"],
    )
    if not rows:
        return None
    def score(r):
        name = (r.account_name or "").lower()
        return (
            abs((r.tax_rate or 0) - rate) < 0.001,
            "input" in name or "purchase" in name,
            "vat" in name,
        )
    return sorted(rows, key=score, reverse=True)[0].name


def _add_vat_rows(pi, parsed, company):
    """One VAT row per rate found on the supplier's lines (On Net Total when there is one rate)."""
    rates = sorted({round(float(l.get("tax_percent") or 0), 3) for l in parsed.get("lines") or [] if l.get("tax_percent")})
    if not rates:
        return
    if len(rates) == 1:
        account = _vat_account(company, rates[0])
        if account:
            pi.append("taxes", {
                "charge_type": "On Net Total",
                "account_head": account,
                "description": f"VAT {rates[0]:g}%",
                "rate": rates[0],
                "category": "Total",
                "add_deduct_tax": "Add",
            })
        return
    for rate in rates:
        account = _vat_account(company, rate)
        base = sum(float(l.get("qty") or 0) * float(l.get("rate") or 0) for l in parsed["lines"] if round(float(l.get("tax_percent") or 0), 3) == rate)
        if account:
            pi.append("taxes", {
                "charge_type": "Actual",
                "account_head": account,
                "description": f"VAT {rate:g}%",
                "tax_amount": round(base * rate / 100.0, 3),
                "category": "Total",
                "add_deduct_tax": "Add",
            })


def create_purchase_invoice_from_ubl(xml_bytes, company, inbound_doc_name, inbound_transaction_id, received_at=None):
    import frappe
    from frappe import _

    parsed = parse_ubl(xml_bytes)
    if not parsed.get("is_pint_om") and not parsed["invoice_number"]:
        frappe.throw(_("UBL is not a recognised PINT OM billing document."))

    existing = frappe.db.get_value(
        "Purchase Invoice",
        {"company": company, "sumu_inbound_transaction_id": inbound_transaction_id},
        "name",
    )
    if existing:
        return existing

    supplier = ensure_supplier(parsed, company)
    is_debit = parsed.get("invoice_type_code") == "381" or parsed["move_type"] == "in_refund"

    pi = frappe.new_doc("Purchase Invoice")
    pi.company = company
    pi.supplier = supplier
    pi.bill_no = parsed.get("invoice_number")
    if parsed.get("issue_date"):
        pi.bill_date = frappe.utils.getdate(parsed["issue_date"])
    pi.posting_date = parsed.get("issue_date") or frappe.utils.today()
    if isinstance(pi.posting_date, str):
        pi.posting_date = frappe.utils.getdate(pi.posting_date)
    pi.set_posting_time = 1
    pi.is_return = 1 if is_debit else 0
    expense_account = _company_expense_account(company)
    for row in parsed.get("lines") or [{"item_name": "Inbound line", "qty": 1, "rate": parsed.get("total_amount") or 0}]:
        line = {
            "item_name": row["item_name"],
            "description": row["item_name"],
            "qty": row.get("qty") or 1,
            "rate": row.get("rate") or 0,
        }
        item_code = _match_item(row, supplier)
        if item_code:
            line["item_code"] = item_code  # the item's own expense account and UOM apply
        elif expense_account:
            line["expense_account"] = expense_account
        pi.append("items", line)

    _add_vat_rows(pi, parsed, company)

    pi.sumu_inbound_transaction_id = inbound_transaction_id
    pi.sumu_inbound_document = inbound_doc_name
    pi.set_missing_values()
    pi.calculate_taxes_and_totals()
    expected = float(parsed.get("total_amount") or 0)
    if expected and abs(float(pi.grand_total or 0) - expected) > 0.011:
        pi.remarks = _(
            "Check the amounts: this draft totals {0}, the supplier's e-invoice totals {1}."
        ).format(pi.grand_total, expected)
    pi.insert(ignore_permissions=True)
    return pi.name