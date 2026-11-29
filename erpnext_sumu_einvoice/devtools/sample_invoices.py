# -*- coding: utf-8 -*-
"""
Create 10 submitted Sales Invoices aligned with l10n_om_sumu_einvoice test scenarios.

bench --site <site> execute erpnext_sumu_einvoice.devtools.sample_invoices.create --kwargs '{"skip_existing": true}'
"""
from __future__ import annotations

import frappe
from frappe.utils import flt, nowdate

COMPANY = "Demo Oman LLC"
VAT_ACCOUNT = "Oman VAT 5% - DOL"
VAT_EXPORT_ACCOUNT = "Oman VAT Export - DOL"
PARENT_TAX = "Duties and Taxes - DOL"
WAREHOUSE = "Stores - DOL"
TAX_TEMPLATE_5 = "Oman VAT 5% - SUMU"
TAX_TEMPLATE_Z = "Oman VAT 0% Export - SUMU"

SAMPLE_MARKER = "SUMU-SAMPLE"


def create(skip_existing=True):
    frappe.set_user("Administrator")  # nosemgrep
    company = _company()
    _ensure_tax_accounts(company)
    _ensure_tax_templates(company)
    _ensure_master_data(company)
    plans = _invoice_plans()
    created = []
    for plan in plans:
        if skip_existing and frappe.db.exists(
            "Sales Invoice",
            {"company": company.name, "remarks": ["like", f"%{plan['marker']}%"], "docstatus": 1},
        ):
            created.append(frappe.db.get_value("Sales Invoice", {"remarks": ["like", f"%{plan['marker']}%"]}, "name"))
            continue
        name = _make_invoice(company.name, plan)
        created.append(name)
    frappe.db.commit()  # nosemgrep
    return {"invoices": created, "count": len(created)}


def _company():
    return frappe.get_doc("Company", COMPANY)


def _ensure_tax_accounts(company):
    abbr = company.abbr
    parent = PARENT_TAX
    for account_name, category in (("Oman VAT 5%", "S"), ("Oman VAT Export", "Z")):
        full = f"{account_name} - {abbr}"
        if not frappe.db.exists("Account", full):
            frappe.get_doc(
                {
                    "doctype": "Account",
                    "account_name": account_name,
                    "parent_account": parent,
                    "company": company.name,
                    "account_type": "Tax",
                    "sumu_tax_category_code": category,
                }
            ).insert(ignore_permissions=True)
        else:
            frappe.db.set_value("Account", full, "sumu_tax_category_code", category, update_modified=False)


def _ensure_tax_templates(company):
    for title, account, rate in (
        (TAX_TEMPLATE_5, VAT_ACCOUNT, 5),
        (TAX_TEMPLATE_Z, VAT_EXPORT_ACCOUNT, 0),
    ):
        if frappe.db.exists("Sales Taxes and Charges Template", {"title": title, "company": company.name}):
            continue
        tpl = frappe.get_doc(
            {
                "doctype": "Sales Taxes and Charges Template",
                "title": title,
                "company": company.name,
                "is_default": 1 if rate == 5 else 0,
                "taxes": [
                    {
                        "charge_type": "On Net Total",
                        "account_head": account,
                        "rate": rate,
                        "description": title,
                    }
                ],
            }
        )
        tpl.insert(ignore_permissions=True)


def _ensure_master_data(company):
    _customer_b2b()
    _customer_b2c()
    _customer_export_de()
    _item_goods()
    _item_service()


def _customer_b2b():
    name = "SUMU Buyer"
    if not frappe.db.exists("Customer", name):
        frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": name,
                "customer_type": "Company",
                "tax_id": "OM1100449099",
                "sumu_peppol_id": "0248:OM1100449099",
                "sumu_address_line_2": "Al Amerat",
                "sumu_address_line_3": "Bawshar",
            }
        ).insert(ignore_permissions=True)
    else:
        frappe.db.set_value("Customer", name, "sumu_peppol_id", "0248:OM1100449099", update_modified=False)
    if not frappe.db.exists("Address", {"address_title": "SUMU Buyer-Billing"}):
        addr = frappe.get_doc(
            {
                "doctype": "Address",
                "address_title": "SUMU Buyer-Billing",
                "address_type": "Billing",
                "address_line1": "Building 12",
                "sumu_address_line_2": "Al Amerat",
                "sumu_address_line_3": "Bawshar",
                "city": "Muscat",
                "pincode": "133",
                "country": "Oman",
                "links": [{"link_doctype": "Customer", "link_name": name}],
            }
        )
        addr.insert(ignore_permissions=True)


def _customer_b2c():
    name = "SUMU B2C Shopper"
    if frappe.db.exists("Customer", name):
        return
    frappe.get_doc(
        {
            "doctype": "Customer",
            "customer_name": name,
            "customer_type": "Individual",
            "tax_id": "OM1999888770",
        }
    ).insert(ignore_permissions=True)
    addr = frappe.get_doc(
        {
            "doctype": "Address",
            "address_title": "B2C-Muscat",
            "address_type": "Billing",
            "address_line1": "Street 8",
            "city": "Muscat",
            "pincode": "100",
            "country": "Oman",
            "links": [{"link_doctype": "Customer", "link_name": name}],
        }
    )
    addr.insert(ignore_permissions=True)


def _customer_export_de():
    name = "SUMU Export DE"
    if frappe.db.exists("Customer", name):
        return
    frappe.get_doc(
        {
            "doctype": "Customer",
            "customer_name": name,
            "customer_type": "Company",
            "tax_id": "DE123456789",
            "sumu_peppol_id": "9930:DE123456789",
        }
    ).insert(ignore_permissions=True)
    bill = frappe.get_doc(
        {
            "doctype": "Address",
            "address_title": "Export DE Billing",
            "address_type": "Billing",
            "address_line1": "Hauptstrasse 1",
            "city": "Berlin",
            "pincode": "10115",
            "country": "Germany",
            "links": [{"link_doctype": "Customer", "link_name": name}],
        }
    )
    bill.insert(ignore_permissions=True)
    ship = frappe.get_doc(
        {
            "doctype": "Address",
            "address_title": "Export DE Ship",
            "address_type": "Shipping",
            "address_line1": "Lager 2",
            "city": "Hamburg",
            "pincode": "20095",
            "country": "Germany",
            "links": [{"link_doctype": "Customer", "link_name": name}],
        }
    )
    ship.insert(ignore_permissions=True)


def _item_goods():
    code = "SUMU-GOODS-01"
    goods_svc = "00000000" if frappe.db.exists("SUMU Service Type", "00000000") else None
    if frappe.db.exists("Item", code):
        frappe.db.set_value(
            "Item",
            code,
            {
                "sumu_item_type": "GS",
                "sumu_item_classification_code": "010121100001",
                "sumu_service_type": goods_svc,
                "sumu_service_type_code": "00000000",
            },
            update_modified=False,
        )
        return
    doc = frappe.get_doc(
        {
            "doctype": "Item",
            "item_code": code,
            "item_name": "SUMU Demo Chair",
            "item_group": "Products",
            "stock_uom": "Nos",
            "is_stock_item": 1,
            "sumu_item_type": "GS",
            "sumu_item_classification_code": "010121100001",
            "sumu_service_type": goods_svc,
            "sumu_service_type_code": "00000000",
        }
    )
    doc.insert(ignore_permissions=True)
    if frappe.db.exists("Item", "SUMU-ITEM-01"):
        frappe.db.set_value("Item", "SUMU-ITEM-01", "sumu_item_classification_code", "010121100001")


def _item_service():
    code = "SUMU-SVC-01"
    svc_type = "81000000"
    if not frappe.db.exists("SUMU Service Type", svc_type):
        svc_type = None
    values = {
        "sumu_item_type": "SV",
        "sumu_service_type": svc_type,
        "sumu_service_type_code": svc_type or "81000000",
    }
    if frappe.db.exists("Item", code):
        frappe.db.set_value("Item", code, values, update_modified=False)
        return
    frappe.get_doc(
        {
            "doctype": "Item",
            "item_code": code,
            "item_name": "SUMU Installation",
            "item_group": "Services",
            "stock_uom": "Hour",
            "is_stock_item": 0,
            **values,
        }
    ).insert(ignore_permissions=True)


def _invoice_plans():
    return [
        {
            "marker": f"{SAMPLE_MARKER} 01 B2B Standard",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "taxes": TAX_TEMPLATE_5,
            "lines": [{"item_code": "SUMU-GOODS-01", "qty": 2, "rate": 20}],
        },
        {
            "marker": f"{SAMPLE_MARKER} 02 B2B Goods+Service Discount",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "taxes": TAX_TEMPLATE_5,
            "lines": [
                {"item_code": "SUMU-GOODS-01", "qty": 3, "rate": 20, "discount_percentage": 10},
                {"item_code": "SUMU-SVC-01", "qty": 2, "rate": 15},
            ],
        },
        {
            "marker": f"{SAMPLE_MARKER} 03 B2C Simplified",
            "customer": "SUMU B2C Shopper",
            "sumu_transaction_type": "b2c",
            "taxes": TAX_TEMPLATE_5,
            "lines": [{"item_code": "SUMU-GOODS-01", "qty": 1, "rate": 25}],
        },
        {
            "marker": f"{SAMPLE_MARKER} 04 Export Zero-rated",
            "customer": "SUMU Export DE",
            "sumu_transaction_type": "b2b",
            "sumu_flag_export": 1,
            "taxes": TAX_TEMPLATE_Z,
            "use_shipping_address": 1,
            "lines": [{"item_code": "SUMU-GOODS-01", "qty": 5, "rate": 40}],
        },
        {
            "marker": f"{SAMPLE_MARKER} 05 B2B High Value 300 OMR",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "taxes": TAX_TEMPLATE_5,
            "lines": [{"item_code": "SUMU-GOODS-01", "qty": 1, "rate": 300}],
        },
        {
            "marker": f"{SAMPLE_MARKER} 06 B2B E-Commerce",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "sumu_flag_ecommerce": 1,
            "taxes": TAX_TEMPLATE_5,
            "lines": [{"item_code": "SUMU-GOODS-01", "qty": 2, "rate": 55}],
        },
        {
            "marker": f"{SAMPLE_MARKER} 07 B2B Buyer PO Reference",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "taxes": TAX_TEMPLATE_5,
            "po_no": "PO-SUMU-2026-042",
            "lines": [{"item_code": "SUMU-GOODS-01", "qty": 4, "rate": 18}],
        },
        {
            "marker": f"{SAMPLE_MARKER} 08 B2B Multi HS Lines",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "taxes": TAX_TEMPLATE_5,
            "lines": [
                {"item_code": "SUMU-GOODS-01", "qty": 1, "rate": 90},
                {"item_code": "SUMU-ITEM-01", "qty": 2, "rate": 45},
            ],
        },
        {
            "marker": f"{SAMPLE_MARKER} 09 B2B Service Line",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "taxes": TAX_TEMPLATE_5,
            "lines": [{"item_code": "SUMU-SVC-01", "qty": 8, "rate": 12.5}],
        },
        {
            "marker": f"{SAMPLE_MARKER} 10 B2B Mixed Qty Invoice Note",
            "customer": "SUMU Buyer",
            "sumu_transaction_type": "b2b",
            "taxes": TAX_TEMPLATE_5,
            "remarks_note": "Sandbox manual SUMU submission batch — invoice note field.",
            "lines": [
                {"item_code": "SUMU-GOODS-01", "qty": 6, "rate": 22},
                {"item_code": "SUMU-SVC-01", "qty": 1, "rate": 50},
            ],
        },
    ]


def _make_invoice(company, plan):
    si = frappe.new_doc("Sales Invoice")
    si.company = company
    si.customer = plan["customer"]
    si.posting_date = nowdate()
    si.due_date = nowdate()
    si.taxes_and_charges = frappe.db.get_value(
        "Sales Taxes and Charges Template",
        {"title": plan["taxes"], "company": company},
        "name",
    )
    si.remarks = plan["marker"]
    if plan.get("remarks_note"):
        si.remarks = f"{plan['marker']} — {plan['remarks_note']}"
    si.sumu_transaction_type = plan.get("sumu_transaction_type", "b2b")
    for flag in ("sumu_flag_export", "sumu_flag_ecommerce", "sumu_flag_prepayment"):
        if plan.get(flag):
            si.set(flag, 1)
    if plan.get("po_no"):
        si.po_no = plan["po_no"]
    if plan.get("use_shipping_address"):
        si.shipping_address_name = _resolve_address(plan["customer"], "Shipping")
    bill = _resolve_address(plan["customer"], "Billing")
    if bill:
        si.customer_address = bill
    for row in plan["lines"]:
        item_code = row["item_code"]
        if not frappe.db.exists("Item", item_code):
            item_code = "SUMU-GOODS-01"
        line = {
            "item_code": item_code,
            "qty": flt(row.get("qty", 1)),
            "rate": flt(row.get("rate", 10)),
            "warehouse": WAREHOUSE if frappe.db.get_value("Item", item_code, "is_stock_item") else None,
        }
        if row.get("discount_percentage"):
            line["discount_percentage"] = flt(row["discount_percentage"])
        si.append("items", line)
    si.run_method("set_missing_values")
    si.run_method("calculate_taxes_and_totals")
    si.insert(ignore_permissions=True)
    si.sumu_transaction_type = plan.get("sumu_transaction_type", "b2b")
    for flag in ("sumu_flag_export", "sumu_flag_ecommerce"):
        if plan.get(flag):
            si.db_set(flag, 1, update_modified=False)
    si.submit()
    return si.name


def _resolve_address(customer, address_type):
    return frappe.db.get_value(
        "Address",
        [
            ["Dynamic Link", "link_doctype", "=", "Customer"],
            ["Dynamic Link", "link_name", "=", customer],
            ["Address", "address_type", "=", address_type],
        ],
        "name",
    )