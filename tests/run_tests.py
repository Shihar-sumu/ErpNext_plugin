#!/usr/bin/env python3
"""Tests for the SUMU ERPNext app.

Run inside the bench (sites folder), against a site that has the app and test data:

    cd frappe-bench/sites
    SUMU_SITE=frontend ../env/bin/python ../apps/erpnext_sumu_einvoice/tests/run_tests.py
    SUMU_SITE=frontend SUMU_LIVE=1 ../env/bin/python ...   # also dry-runs against the SUMU sandbox

Unit tests build invoices in memory (nothing is saved). SUMU_LIVE=1 only calls the dry-run
endpoint (POST /invoices/validate): nothing is issued.

Test data expected (SUMU_* env vars override): company, customer with VAT + full address,
an individual customer, an item with an HS code, a 5% VAT account and a freight account,
and an issued invoice to build the scenarios from.
"""
import hashlib
import hmac
import json
import os
import sys
import time
import unittest

import frappe

SITE = os.environ.get("SUMU_SITE", "frontend")
LIVE = os.environ.get("SUMU_LIVE") == "1"
COMPANY = os.environ.get("SUMU_COMPANY", "Muscat Steel Supplies LLC")
BASE_INVOICE = os.environ.get("SUMU_BASE_INVOICE", "ACC-SINV-2026-00009")
B2C_CUSTOMER = os.environ.get("SUMU_B2C_CUSTOMER", "Walk-in Customer")
VAT_ACCOUNT = os.environ.get("SUMU_VAT_ACCOUNT", "VAT 5% - MSS")
FREIGHT_ACCOUNT = os.environ.get("SUMU_FREIGHT_ACCOUNT", "Freight Charges - MSS")


def setUpModule():
    frappe.init(site=SITE)
    frappe.connect()
    frappe.set_user("Administrator")


def tearDownModule():
    frappe.db.rollback()
    frappe.destroy()


def make_invoice(rate=100.0, qty=1, discount_percentage=0, inclusive=False, invoice_discount=0,
                 freight=0, freight_taxed=True, customer=None, is_return=False):
    """An in-memory Sales Invoice with ERPNext's own totals calculation."""
    src = frappe.get_doc("Sales Invoice", BASE_INVOICE)
    doc = frappe.copy_doc(src)
    doc.name = "TEST-SUMU-0001"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = "10:15:30"
    doc.set_posting_time = 1
    doc.docstatus = 1
    if customer:
        doc.customer = customer
        doc.customer_address = None
    doc.sumu_transaction_type = None
    item = doc.items[0]
    doc.items = [item]
    item.qty = -abs(qty) if is_return else qty
    item.price_list_rate = rate
    item.discount_percentage = discount_percentage
    item.rate = rate * (1 - discount_percentage / 100.0)
    taxes = []
    if freight:
        taxes.append({"charge_type": "Actual", "account_head": FREIGHT_ACCOUNT, "description": "Freight",
                      "tax_amount": -freight if is_return else freight})
    vat = {"charge_type": "On Net Total", "account_head": VAT_ACCOUNT, "description": "VAT 5%", "rate": 5,
           "included_in_print_rate": 1 if inclusive else 0}
    if freight and freight_taxed:
        vat.update(charge_type="On Previous Row Total", row_id=1)
    taxes.append(vat)
    doc.taxes = []
    for t in taxes:
        doc.append("taxes", t)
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


class PayloadAmounts(unittest.TestCase):
    """T03 (C1): what SUMU receives equals what ERPNext booked."""

    def check(self, doc):
        from erpnext_sumu_einvoice.utils.payload import books_totals, build_sales_invoice_payload, expected_totals

        payload = build_sales_invoice_payload(doc)
        sent, books = expected_totals(payload), books_totals(doc)
        self.assertAlmostEqual(sent[0], books[0], delta=0.011, msg=f"net {sent} vs {books}")
        self.assertAlmostEqual(sent[1], books[1], delta=0.011, msg=f"vat {sent} vs {books}")
        return payload

    def test_plain(self):
        p = self.check(make_invoice())
        self.assertEqual(p["items"][0]["unit_price"], 100.0)

    def test_line_discount(self):
        p = self.check(make_invoice(discount_percentage=10))
        line = p["items"][0]
        self.assertEqual(line["unit_price"], 90.0)
        self.assertEqual(line["gross_price"], 100.0)
        self.assertEqual(line["price_discount"], 10.0)

    def test_vat_inclusive(self):
        p = self.check(make_invoice(rate=105, inclusive=True))
        self.assertEqual(p["items"][0]["unit_price"], 100.0)

    def test_invoice_discount(self):
        p = self.check(make_invoice(invoice_discount=10))
        self.assertEqual(p["items"][0]["unit_price"], 90.0)

    def test_freight_as_item_line(self):
        frappe.db.set_value("Company", COMPANY, "sumu_charges_as", "Item line", update_modified=False)
        p = self.check(make_invoice(freight=10))
        self.assertNotIn("allowance_charges", p)
        line = p["items"][-1]
        self.assertEqual((line["unit_price"], line["item_type"], line["tax_category_code"], line["tax_percent"]), (10.0, "S", "S", 5))

    def test_freight_as_document_charge(self):
        frappe.db.set_value("Company", COMPANY, "sumu_charges_as", "Document charge", update_modified=False)
        try:
            p = self.check(make_invoice(freight=10))
        finally:
            frappe.db.set_value("Company", COMPANY, "sumu_charges_as", "Item line", update_modified=False)
        charge = p["allowance_charges"][0]
        self.assertTrue(charge["is_charge"])
        self.assertEqual((charge["amount"], charge["tax_category_code"], charge["tax_percent"]), (10.0, "S", 5))
        self.assertEqual(charge["reason_code"], "FC")

    def test_freight_without_vat_is_blocked(self):
        from erpnext_sumu_einvoice.utils.payload import presend_problems

        problems = presend_problems(make_invoice(freight=10, freight_taxed=False))
        self.assertTrue(any("no VAT" in p for p in problems), problems)


class CreditNoteAndTypes(unittest.TestCase):
    """T04 (C2/N3), T11 (N4), T02 (H2)."""

    def test_credit_note(self):
        from erpnext_sumu_einvoice.utils.payload import build_sales_invoice_payload

        p = build_sales_invoice_payload(make_invoice(is_return=True))
        self.assertEqual(p["invoice_type_code"], "381")
        self.assertGreater(p["items"][0]["quantity"], 0)
        self.assertGreater(p["items"][0]["unit_price"], 0)
        self.assertEqual(p["reason_for_issuance"], "QTY")
        self.assertEqual(p["previous_invoice_reference"], BASE_INVOICE)
        self.assertTrue(p["previous_invoice_uuid"])

    def test_credit_note_needs_reason(self):
        from erpnext_sumu_einvoice.utils.payload import presend_problems

        doc = make_invoice(is_return=True)
        doc.sumu_reason_for_issuance = None
        self.assertTrue(any("Reason for Issuance" in p for p in presend_problems(doc)))

    def test_b2c_detected(self):
        from erpnext_sumu_einvoice.utils.payload import build_sales_invoice_payload

        p = build_sales_invoice_payload(make_invoice(customer=B2C_CUSTOMER))
        self.assertEqual(p["invoice_transaction_type"][:2], "01")

    def test_b2b_detected(self):
        from erpnext_sumu_einvoice.utils.payload import build_sales_invoice_payload

        p = build_sales_invoice_payload(make_invoice())
        self.assertEqual(p["invoice_transaction_type"][:2], "10")

    def test_issue_time_is_posting_time(self):
        from erpnext_sumu_einvoice.utils.payload import build_sales_invoice_payload

        p = build_sales_invoice_payload(make_invoice())
        system_tz = frappe.utils.get_system_timezone()
        if system_tz in ("Asia/Muscat", "Asia/Dubai"):
            self.assertEqual(p["issue_time"], "10:15:30")
        self.assertEqual(p["issue_date"], frappe.utils.today())

    def test_item_type_and_note(self):
        from erpnext_sumu_einvoice.utils.payload import build_sales_invoice_payload

        doc = make_invoice()
        doc.remarks = "No Remarks"
        p = build_sales_invoice_payload(doc)
        self.assertIn(p["items"][0]["item_type"], ("G", "S"))
        self.assertNotIn("invoice_note", p)


class PresendChecks(unittest.TestCase):
    """T21 (M1, M2, M10)"""

    def test_line_without_vat_is_blocked(self):
        from erpnext_sumu_einvoice.utils.payload import presend_problems

        doc = make_invoice()
        doc.taxes = []
        doc.calculate_taxes_and_totals()
        self.assertTrue(any("has no VAT" in p for p in presend_problems(doc)))

    def test_debit_note_without_original(self):
        from erpnext_sumu_einvoice.utils.payload import presend_problems

        doc = make_invoice()
        doc.is_debit_note = 1
        doc.return_against = None
        self.assertTrue(any("original invoice" in p for p in presend_problems(doc)))

    def test_pos_consolidated_blocked(self):
        from erpnext_sumu_einvoice.utils.payload import presend_problems

        doc = make_invoice()
        doc.is_consolidated = 1
        self.assertTrue(any("consolidated" in p for p in presend_problems(doc)))

    def test_submit_blocked_without_vat(self):
        from erpnext_sumu_einvoice.utils.invoice_events import before_submit

        doc = make_invoice()
        doc.taxes = []
        doc.calculate_taxes_and_totals()
        with self.assertRaises(frappe.ValidationError):
            before_submit(doc)

    def test_vat_account_category_mismatch(self):
        from erpnext_sumu_einvoice.utils.payload import presend_problems

        old = frappe.db.get_value("Account", VAT_ACCOUNT, "sumu_tax_category_code")
        frappe.db.set_value("Account", VAT_ACCOUNT, "sumu_tax_category_code", "Z", update_modified=False)
        try:
            self.assertTrue(any("SUMU Tax Category is Z" in p for p in presend_problems(make_invoice())))
        finally:
            frappe.db.set_value("Account", VAT_ACCOUNT, "sumu_tax_category_code", old, update_modified=False)

    def test_clean_invoice_has_no_problems(self):
        from erpnext_sumu_einvoice.utils.payload import presend_problems

        self.assertEqual(presend_problems(make_invoice()), [])


class Misc(unittest.TestCase):
    def test_customer_vat_regex(self):
        """T08 (C7)"""
        from erpnext_sumu_einvoice.utils.customer import derive_peppol_id

        self.assertEqual(derive_peppol_id("om 1212323233"), "0248:OM1212323233")
        self.assertIsNone(derive_peppol_id("12345"))

    def test_conflict_kinds(self):
        """T05 / T16"""
        from erpnext_sumu_einvoice.sumu import SumuApiError

        self.assertEqual(SumuApiError(409, message="Request with this key is still in progress, retry shortly").conflict_kind(), "in_progress")
        self.assertEqual(SumuApiError(409, message="Idempotency-Key used for a different request").conflict_kind(), "key_mismatch")
        self.assertEqual(SumuApiError(409, message="Invoice number already used").conflict_kind(), "number_used")
        self.assertTrue(SumuApiError(503).is_retryable)
        self.assertFalse(SumuApiError(400).is_retryable)

    def test_tax_state(self):
        """T18 (H8)"""
        from erpnext_sumu_einvoice.utils.sync import tax_state

        self.assertEqual(tax_state({"status": "acknowledged", "type": "disregard"}), "disregarded")
        self.assertEqual(tax_state({"status": "failed"}), "failed")
        self.assertEqual(tax_state({"status": "acknowledged", "type": "submit"}), "acknowledged")

    def test_utc_to_local(self):
        """T20 (L4)"""
        from erpnext_sumu_einvoice.utils.sync import sumu_dt

        if frappe.utils.get_system_timezone() == "Asia/Muscat":
            self.assertEqual(str(sumu_dt("2026-11-24T07:48:05.123Z")), "2026-11-24 11:48:05")


class Webhook(unittest.TestCase):
    """T13 (H1): signature verification."""

    def sign(self, body, secret, ts=None):
        ts = str(int(ts or time.time()))
        mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
        return f"t={ts},v1={mac}"

    def test_signature(self):
        from erpnext_sumu_einvoice.api.webhook import _verify_signature

        body = json.dumps({"id": "evt_1", "type": "transaction.delivered"}).encode()
        self.assertTrue(_verify_signature(body, self.sign(body, "s3cret"), "s3cret"))
        self.assertFalse(_verify_signature(body, self.sign(body, "wrong"), "s3cret"))
        self.assertFalse(_verify_signature(body, self.sign(body, "s3cret", time.time() - 600), "s3cret"))
        self.assertFalse(_verify_signature(body + b" ", self.sign(body, "s3cret"), "s3cret"))


@unittest.skipUnless(LIVE, "set SUMU_LIVE=1 to dry-run against the SUMU sandbox")
class SandboxDryRun(unittest.TestCase):
    """The same scenarios checked by SUMU itself (validate endpoint, nothing issued)."""

    def dry(self, doc):
        from erpnext_sumu_einvoice.utils.company import get_sumu_client
        from erpnext_sumu_einvoice.utils.payload import build_sales_invoice_payload

        result = get_sumu_client(COMPANY).dry_run(build_sales_invoice_payload(doc)) or {}
        errors = [i.get("message") for i in result.get("issues") or [] if i.get("severity") == "error"]
        self.assertTrue(result.get("valid"), errors)

    def test_plain(self):
        self.dry(make_invoice())

    def test_line_discount(self):
        self.dry(make_invoice(discount_percentage=10))

    def test_vat_inclusive(self):
        self.dry(make_invoice(rate=105, inclusive=True))

    def test_invoice_discount(self):
        self.dry(make_invoice(invoice_discount=10))

    def test_freight(self):
        self.dry(make_invoice(freight=10))

    def test_b2c(self):
        self.dry(make_invoice(customer=B2C_CUSTOMER))

    def test_credit_note(self):
        self.dry(make_invoice(is_return=True))


if __name__ == "__main__":
    result = unittest.main(verbosity=2, exit=False).result
    sys.exit(0 if result.wasSuccessful() else 1)
