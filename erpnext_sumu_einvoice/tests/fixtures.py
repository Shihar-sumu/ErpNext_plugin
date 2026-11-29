"""Test data for the SUMU app, created on any site (also a fresh CI site).

Everything is created only when missing, so the helpers can run before every test class.
Nothing here talks to SUMU.
"""

import os

import frappe
from frappe.utils import today

COMPANY = "SUMU Test Trading LLC"
ABBR = "STT"
CURRENCY = "OMR"
PRICE_LIST = "SUMU Test Selling OMR"
HS_CODE = "851713000000"
ITEM = "SUMU-TEST-PHONE"
B2B_CUSTOMER = "SUMU Test Buyer LLC"
B2B_VAT = "OM1100449002"
B2C_CUSTOMER = "SUMU Test Walk-in"
BASE_INVOICE = "SUMU-TEST-BASE-0001"
TEST_TAXPAYER_ID = "00000000-0000-4000-8000-000000000001"


def vat_account():
    return f"VAT 5% - {ABBR}"


def freight_account():
    return f"SUMU Test Freight - {ABBR}"


def ensure_test_data():
    frappe.set_user("Administrator")
    if not frappe.db.get_value("Currency", CURRENCY, "enabled"):
        frappe.db.set_value("Currency", CURRENCY, "enabled", 1)
    _company()
    _accounts()
    _price_list()
    _item()
    _customers()
    _base_invoice()


def _first_leaf(doctype, preferred=None):
    if preferred and frappe.db.exists(doctype, preferred):
        return preferred
    return frappe.db.get_value(doctype, {"is_group": 0}, "name")


def _company():
    if not frappe.db.exists("Company", COMPANY):
        frappe.get_doc(
            {
                "doctype": "Company",
                "company_name": COMPANY,
                "abbr": ABBR,
                "default_currency": CURRENCY,
                "country": "Oman",
                "create_chart_of_accounts_based_on": "Standard Template",
                "chart_of_accounts": "Standard",
            }
        ).insert(ignore_permissions=True)
    values = {
        "sumu_data_consent": 1,
        "sumu_environment": "test",
        "sumu_charges_as": "Item line",
        "sumu_auto_send": 1,
        "sumu_taxpayer_id": os.environ.get("SUMU_TAXPAYER_ID") or TEST_TAXPAYER_ID,
    }
    frappe.db.set_value("Company", COMPANY, values, update_modified=False)
    key = os.environ.get("SUMU_API_KEY")
    if key:
        from frappe.utils.password import set_encrypted_password

        set_encrypted_password("Company", COMPANY, key, "sumu_api_key")


def _accounts():
    if not frappe.db.exists("Account", vat_account()):
        parent = frappe.db.get_value("Account", {"company": COMPANY, "account_name": "Duties and Taxes", "is_group": 1})
        frappe.get_doc(
            {
                "doctype": "Account",
                "account_name": "VAT 5%",
                "parent_account": parent,
                "company": COMPANY,
                "account_type": "Tax",
                "tax_rate": 5,
            }
        ).insert(ignore_permissions=True)
    frappe.db.set_value("Account", vat_account(), "sumu_tax_category_code", "S", update_modified=False)
    if not frappe.db.exists("Account", freight_account()):
        parent = frappe.db.get_value("Account", {"company": COMPANY, "root_type": "Income", "is_group": 1, "parent_account": ["is", "set"]})
        frappe.get_doc(
            {
                "doctype": "Account",
                "account_name": "SUMU Test Freight",
                "parent_account": parent,
                "company": COMPANY,
                "account_type": "Chargeable",
            }
        ).insert(ignore_permissions=True)


def _price_list():
    if not frappe.db.exists("Price List", PRICE_LIST):
        frappe.get_doc(
            {"doctype": "Price List", "price_list_name": PRICE_LIST, "currency": CURRENCY, "selling": 1, "enabled": 1}
        ).insert(ignore_permissions=True)


def _item():
    if not frappe.db.exists("SUMU HS Code", HS_CODE):
        frappe.get_doc({"doctype": "SUMU HS Code", "code": HS_CODE, "description": "Smartphones", "is_active": 1}).insert(
            ignore_permissions=True
        )
    if not frappe.db.exists("Item", ITEM):
        frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": ITEM,
                "item_name": "SUMU Test Phone",
                "item_group": _first_leaf("Item Group", "Products"),
                "stock_uom": "Nos",
                "is_stock_item": 0,
                "sumu_item_type": "GS",
                "sumu_hs_code": HS_CODE,
            }
        ).insert(ignore_permissions=True)


def _customer(name, customer_type, tax_id=None):
    if frappe.db.exists("Customer", name):
        return
    frappe.get_doc(
        {
            "doctype": "Customer",
            "customer_name": name,
            "customer_type": customer_type,
            "customer_group": _first_leaf("Customer Group", "Commercial"),
            "territory": _first_leaf("Territory", "Oman"),
            "tax_id": tax_id,
        }
    ).insert(ignore_permissions=True)


def _customers():
    _customer(B2B_CUSTOMER, "Company", B2B_VAT)
    if not frappe.db.exists("Address", {"address_title": B2B_CUSTOMER}):
        frappe.get_doc(
            {
                "doctype": "Address",
                "address_title": B2B_CUSTOMER,
                "address_type": "Billing",
                "address_line1": "Building 12, Way 3021",
                "sumu_address_line_2": "Al Amerat",
                "sumu_address_line_3": "Bawshar",
                "city": "Muscat",
                "pincode": "133",
                "country": "Oman",
                "is_primary_address": 1,
                "links": [{"link_doctype": "Customer", "link_name": B2B_CUSTOMER}],
            }
        ).insert(ignore_permissions=True)
    _customer(B2C_CUSTOMER, "Individual")


def _base_invoice():
    """An issued invoice to correct with credit notes. Only the parent row is stored: the payload reads
    the original's number, dates and SUMU UUID from the database, nothing else."""
    if frappe.db.exists("Sales Invoice", BASE_INVOICE):
        return
    doc = make_invoice()
    doc.name = BASE_INVOICE
    doc.sumu_invoice_uuid = "11111111-2222-4333-8444-555555555555"
    doc.sumu_issue_date = today()
    doc.db_insert()


def make_invoice(rate=100.0, qty=1, discount_percentage=0, inclusive=False, invoice_discount=0, freight=0,
                 freight_taxed=True, customer=None, is_return=False):
    """An in-memory, submitted-looking Sales Invoice with ERPNext's own totals calculation."""
    company = frappe.get_cached_doc("Company", COMPANY)
    doc = frappe.new_doc("Sales Invoice")
    doc.name = "TEST-SUMU-0001"
    doc.company = COMPANY
    doc.customer = customer or B2B_CUSTOMER
    doc.customer_name = doc.customer
    doc.posting_date = today()
    doc.due_date = today()
    doc.posting_time = "10:15:30"
    doc.set_posting_time = 1
    doc.docstatus = 1
    doc.currency = CURRENCY
    doc.conversion_rate = 1
    doc.selling_price_list = PRICE_LIST
    doc.price_list_currency = CURRENCY
    doc.plc_conversion_rate = 1
    doc.party_account_currency = CURRENCY
    doc.debit_to = company.default_receivable_account
    doc.ignore_pricing_rule = 1
    doc.sumu_transaction_type = None
    doc.append(
        "items",
        {
            "item_code": ITEM,
            "item_name": "SUMU Test Phone",
            "description": "SUMU Test Phone",
            "uom": "Nos",
            "stock_uom": "Nos",
            "conversion_factor": 1,
            "qty": -abs(qty) if is_return else qty,
            "price_list_rate": rate,
            "discount_percentage": discount_percentage,
            "rate": rate * (1 - discount_percentage / 100.0),
            "income_account": company.default_income_account,
            "cost_center": company.cost_center,
        },
    )
    taxes = []
    if freight:
        taxes.append(
            {
                "charge_type": "Actual",
                "account_head": freight_account(),
                "description": "Freight",
                "tax_amount": -freight if is_return else freight,
                "cost_center": company.cost_center,
            }
        )
    vat = {
        "charge_type": "On Net Total",
        "account_head": vat_account(),
        "description": "VAT 5%",
        "rate": 5,
        "included_in_print_rate": 1 if inclusive else 0,
        "cost_center": company.cost_center,
    }
    if freight and freight_taxed:
        vat.update(charge_type="On Previous Row Total", row_id=1)
    taxes.append(vat)
    for row in taxes:
        doc.append("taxes", row)
    doc.discount_amount = 0
    doc.additional_discount_percentage = 0
    if invoice_discount:
        doc.apply_discount_on = "Net Total"
        doc.additional_discount_percentage = invoice_discount
    doc.is_return = 1 if is_return else 0
    if is_return:
        doc.return_against = BASE_INVOICE
        doc.sumu_reason_for_issuance = "QTY"
    doc.calculate_taxes_and_totals()
    return doc
