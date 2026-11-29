"""Optional: SUMU's own validation (dry run, nothing is issued) of the same scenarios.

Runs only when SUMU_API_KEY and SUMU_TAXPAYER_ID are set, for example from a CI secret:

    SUMU_API_KEY=your_sandbox_api_key SUMU_TAXPAYER_ID=your_taxpayer_id \\
        bench --site test_site run-tests --app erpnext_sumu_einvoice --module erpnext_sumu_einvoice.tests.test_sandbox
"""

import os
import unittest

from erpnext_sumu_einvoice.tests.fixtures import B2C_CUSTOMER, COMPANY, make_invoice
from erpnext_sumu_einvoice.tests.utils import SumuTestCase

LIVE = bool(os.environ.get("SUMU_API_KEY") and os.environ.get("SUMU_TAXPAYER_ID"))


@unittest.skipUnless(LIVE, "set SUMU_API_KEY and SUMU_TAXPAYER_ID to dry-run against the SUMU sandbox")
class TestSandboxDryRun(SumuTestCase):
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
