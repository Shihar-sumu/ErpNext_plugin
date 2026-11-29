"""Payload and pre-send checks: what SUMU receives must equal what ERPNext booked."""

import frappe

from erpnext_sumu_einvoice.tests.fixtures import (
    B2C_CUSTOMER,
    BASE_INVOICE,
    COMPANY,
    make_invoice,
    vat_account,
)
from erpnext_sumu_einvoice.tests.utils import SumuTestCase
from erpnext_sumu_einvoice.utils.payload import (
    books_totals,
    build_sales_invoice_payload,
    expected_totals,
    presend_problems,
)


class TestPayloadAmounts(SumuTestCase):
    """T03 (C1)"""

    def check(self, doc):
        payload = build_sales_invoice_payload(doc)
        sent, books = expected_totals(payload), books_totals(doc)
        self.assertAlmostEqual(sent[0], books[0], delta=0.011, msg=f"net {sent} vs {books}")
        self.assertAlmostEqual(sent[1], books[1], delta=0.011, msg=f"vat {sent} vs {books}")
        return payload

    def test_plain(self):
        p = self.check(make_invoice())
        self.assertEqual(p["items"][0]["unit_price"], 100.0)

    def test_line_discount(self):
        line = self.check(make_invoice(discount_percentage=10))["items"][0]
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
        self.assertEqual(
            (line["unit_price"], line["item_type"], line["tax_category_code"], line["tax_percent"]), (10.0, "S", "S", 5)
        )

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
        problems = presend_problems(make_invoice(freight=10, freight_taxed=False))
        self.assertTrue(any("no VAT" in p for p in problems), problems)


class TestCreditNoteAndTypes(SumuTestCase):
    """T04 (C2/N3), T11 (N4), T02 (H2)"""

    def test_credit_note(self):
        p = build_sales_invoice_payload(make_invoice(is_return=True))
        self.assertEqual(p["invoice_type_code"], "381")
        self.assertGreater(p["items"][0]["quantity"], 0)
        self.assertGreater(p["items"][0]["unit_price"], 0)
        self.assertEqual(p["reason_for_issuance"], "QTY")
        self.assertEqual(p["previous_invoice_reference"], BASE_INVOICE)
        self.assertTrue(p["previous_invoice_uuid"])

    def test_credit_note_needs_reason(self):
        doc = make_invoice(is_return=True)
        doc.sumu_reason_for_issuance = None
        self.assertTrue(any("Reason for Issuance" in p for p in presend_problems(doc)))

    def test_b2c_detected(self):
        p = build_sales_invoice_payload(make_invoice(customer=B2C_CUSTOMER))
        self.assertEqual(p["invoice_transaction_type"][:2], "01")

    def test_b2b_detected(self):
        p = build_sales_invoice_payload(make_invoice())
        self.assertEqual(p["invoice_transaction_type"][:2], "10")

    def test_issue_time_is_posting_time(self):
        p = build_sales_invoice_payload(make_invoice())
        if frappe.utils.get_system_timezone() in ("Asia/Muscat", "Asia/Dubai"):
            self.assertEqual(p["issue_time"], "10:15:30")
        self.assertTrue(p["issue_date"])

    def test_item_type_and_note(self):
        doc = make_invoice()
        doc.remarks = "No Remarks"
        p = build_sales_invoice_payload(doc)
        self.assertIn(p["items"][0]["item_type"], ("G", "S"))
        self.assertNotIn("invoice_note", p)


class TestPresendChecks(SumuTestCase):
    """T21 (M1, M2, M10), T31, T32"""

    def test_line_without_vat_is_blocked(self):
        doc = make_invoice()
        doc.taxes = []
        doc.calculate_taxes_and_totals()
        self.assertTrue(any("has no VAT" in p for p in presend_problems(doc)))

    def test_debit_note_without_original(self):
        doc = make_invoice()
        doc.is_debit_note = 1
        doc.return_against = None
        self.assertTrue(any("original invoice" in p for p in presend_problems(doc)))

    def test_pos_consolidated_blocked(self):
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
        old = frappe.db.get_value("Account", vat_account(), "sumu_tax_category_code")
        frappe.db.set_value("Account", vat_account(), "sumu_tax_category_code", "Z", update_modified=False)
        try:
            self.assertTrue(any("SUMU Tax Category is Z" in p for p in presend_problems(make_invoice())))
        finally:
            frappe.db.set_value("Account", vat_account(), "sumu_tax_category_code", old, update_modified=False)

    def test_clean_invoice_has_no_problems(self):
        self.assertEqual(presend_problems(make_invoice()), [])
