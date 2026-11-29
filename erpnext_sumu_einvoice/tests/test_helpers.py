"""Checks that need no test data: VAT parsing, error kinds, status mapping, webhook signatures, UBL import."""

import hashlib
import hmac
import json
import time
from pathlib import Path

import frappe

from erpnext_sumu_einvoice.tests.utils import SumuTestCase


class TestHelpers(SumuTestCase):
    def test_customer_vat_regex(self):
        """T08 (C7)"""
        from erpnext_sumu_einvoice.utils.customer import derive_peppol_id

        self.assertEqual(derive_peppol_id("om 1212323233"), "0248:OM1212323233")
        self.assertIsNone(derive_peppol_id("12345"))

    def test_conflict_kinds(self):
        """T05 / T16"""
        from erpnext_sumu_einvoice.sumu import SumuApiError

        msg = "Request with this key is still in progress, retry shortly"
        self.assertEqual(SumuApiError(409, message=msg).conflict_kind(), "in_progress")
        msg = "Idempotency-Key used for a different request"
        self.assertEqual(SumuApiError(409, message=msg).conflict_kind(), "key_mismatch")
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

    def test_ubl_import(self):
        from erpnext_sumu_einvoice.utils.ubl_import import parse_ubl

        parsed = parse_ubl((Path(__file__).parent / "data" / "pint_om_invoice.xml").read_bytes())
        self.assertEqual(parsed["invoice_number"], "SUP-2026-0042")
        self.assertEqual(parsed["supplier_vat"], "OM1100000001")
        self.assertTrue(parsed["is_pint_om"])
        self.assertEqual(len(parsed["lines"]), 1)
        self.assertEqual(parsed["lines"][0]["qty"], 2.0)
        self.assertEqual(parsed["lines"][0]["rate"], 5.0)


class TestInboundMapping(SumuTestCase):
    """document.received has no gross total and no sender name."""

    def test_webhook_summary_total_is_net_plus_vat(self):
        from erpnext_sumu_einvoice.utils.inbound import _vals_from_transaction

        data = {
            "document_id": "d51c8b3a",
            "direction": "inbound",
            "sender": {"participant_id": "0248:OM1100000001", "vat_id": "OM1100000001"},
            "summary": {"invoice_number": "EINV-1", "currency": "OMR", "total_excluding_tax": "108", "total_tax": "5.4"},
        }
        vals = _vals_from_transaction(data, None)
        self.assertEqual((vals["net_amount"], vals["vat_amount"], vals["total_amount"]), (108.0, 5.4, 113.4))

    def test_feed_gross_total_wins(self):
        from erpnext_sumu_einvoice.utils.inbound import _vals_from_transaction

        totals = {"total_excluding_tax": 100, "total_tax": 5, "total_including_tax": 105.5}
        vals = _vals_from_transaction({"direction": "inbound", "totals": totals}, None)
        self.assertEqual(vals["total_amount"], 105.5)

    def test_no_amounts_does_not_zero_existing(self):
        from erpnext_sumu_einvoice.utils.inbound import _vals_from_transaction

        vals = _vals_from_transaction({"direction": "inbound", "invoice_number": "X-1"}, None)
        self.assertNotIn("total_amount", vals)

    def test_sender_name_filled_from_xml(self):
        from erpnext_sumu_einvoice.utils.inbound import _fill_sender_from_xml

        saved = {}

        class Doc(dict):
            def db_set(self, vals, update_modified=False):
                saved.update(vals)

        xml = (Path(__file__).parent / "data" / "pint_om_invoice.xml").read_bytes()
        _fill_sender_from_xml(Doc(sender_name=None, sender_vat_id="OM1100000001"), xml)
        self.assertEqual(saved.get("sender_name"), "Test Supplier LLC")
        saved.clear()
        _fill_sender_from_xml(Doc(sender_name="Known", sender_vat_id="OM1100000001"), xml)
        self.assertEqual(saved, {})


class TestWebhookSignature(SumuTestCase):
    """T13 (H1)"""

    @staticmethod
    def sign(body, secret, ts=None):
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
