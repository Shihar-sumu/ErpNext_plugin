"""User-flow fixes from the 1.4.2 review: messages, lateness, Peppol ID following the VAT number, alerts, fixes."""

from datetime import timedelta

import frappe
from frappe.utils import now_datetime

from erpnext_sumu_einvoice.tests.utils import SumuTestCase


class TestFlowFixes(SumuTestCase):
    def test_network_message_is_plain(self):
        from erpnext_sumu_einvoice.sumu import SumuApiError

        exc = SumuApiError(0, error_code="NETWORK_ERROR", message="HTTPSConnectionPool(host='x'): Read timed out.")
        text = exc.user_message()
        self.assertNotIn("HTTPSConnectionPool", text)
        self.assertIn("did not answer in time", text)
        self.assertIn("network connection failed", SumuApiError(0, message="Connection refused").user_message())

    def test_late_problem(self):
        from erpnext_sumu_einvoice.utils.payload import late_problem

        old = now_datetime() - timedelta(hours=3)
        doc = frappe._dict(posting_date=old.date(), posting_time=old.strftime("%H:%M:%S"), sumu_transaction_type="b2b")
        self.assertTrue(late_problem(doc, "b2b"))
        self.assertIsNone(late_problem(doc, "b2c"))
        now = now_datetime()
        fresh = frappe._dict(posting_date=now.date(), posting_time=now.strftime("%H:%M:%S"))
        self.assertIsNone(late_problem(fresh, "b2b"))

    def test_hs_code_published(self):
        from erpnext_sumu_einvoice.utils.payload import hs_code_published

        if not frappe.db.count("SUMU HS Code"):
            self.assertTrue(hs_code_published("000000000000"))  # no list loaded: don't block
            return
        code = frappe.get_all("SUMU HS Code", filters={"is_active": 1}, pluck="code", limit=1)[0]
        self.assertTrue(hs_code_published(code))
        self.assertFalse(hs_code_published("999999999999"))

    def test_peppol_id_follows_vat(self):
        name = "SUMU Test VAT Follow"
        if frappe.db.exists("Customer", name):
            frappe.delete_doc("Customer", name, force=1)
        group = frappe.db.get_value("Customer Group", {"is_group": 0})  # v15 refuses a group as the customer's group
        c = frappe.get_doc(
            {"doctype": "Customer", "customer_name": name, "tax_id": "OM1100000001", "customer_group": group}
        ).insert()
        self.assertEqual(c.sumu_peppol_id, "0248:OM1100000001")
        c.tax_id = "OM1100000002"
        c.save()
        self.assertEqual(c.sumu_peppol_id, "0248:OM1100000002")
        c.sumu_peppol_id = "0088:1234567890123"  # typed by hand: kept
        c.save()
        c.tax_id = "OM1100000003"
        c.save()
        self.assertEqual(c.sumu_peppol_id, "0088:1234567890123")
        frappe.delete_doc("Customer", name, force=1)

    def test_company_problem_recorded_and_cleared(self):
        from erpnext_sumu_einvoice.utils.alerts import clear_problem, record_problem

        company = frappe.get_all("Company", pluck="name", limit=1)[0]
        record_problem(company, "SUMU rejected the API key.", notify=False)
        self.assertEqual(frappe.db.get_value("Company", company, "sumu_connection_error"), "SUMU rejected the API key.")
        clear_problem(company)
        self.assertFalse(frappe.db.get_value("Company", company, "sumu_connection_error"))

    def test_fix_buttons(self):
        from erpnext_sumu_einvoice.utils.ui import _fix_for

        self.assertEqual(_fix_for("The posting date and time are 3 hours ago, past ...")["action"], "now_time")
        fix = _fix_for("Customer Nobody At All 9 needs a full billing address for a B2B invoice. Missing: street.")
        self.assertEqual(fix["action"], "new_address")
        self.assertEqual(_fix_for("Item X1: HS code 1 is not on Oman's published list.")["route"][1], "Item")
