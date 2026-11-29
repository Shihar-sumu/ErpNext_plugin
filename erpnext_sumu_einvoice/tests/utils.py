"""Base test class that works on Frappe v15 (FrappeTestCase) and v16 (IntegrationTestCase)."""

try:  # Frappe v16
    from frappe.tests import IntegrationTestCase as _Base
except ImportError:  # Frappe v15
    from frappe.tests.utils import FrappeTestCase as _Base

import frappe

from erpnext_sumu_einvoice.tests.fixtures import ensure_test_data


def before_tests():
    """`bench run-tests --app erpnext_sumu_einvoice` runs only this app's hook, so finish the setup
    wizard here on a fresh site. Same arguments ERPNext v15 uses for its own tests; works on v15 and v16."""
    frappe.clear_cache()
    if frappe.db.get_single_value("System Settings", "setup_complete"):
        return
    from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

    year = frappe.utils.now_datetime().year
    setup_complete(
        {
            "currency": "OMR",
            "full_name": "SUMU Test User",
            "company_name": "SUMU Wizard LLC",
            "timezone": "Asia/Muscat",
            "company_abbr": "SWL",
            "industry": "Manufacturing",
            "country": "Oman",
            "fy_start_date": f"{year}-01-01",
            "fy_end_date": f"{year}-12-31",
            "language": "english",
            "company_tagline": "Testing",
            "email": "sumu-test@example.com",
            "password": "test",
            "chart_of_accounts": "Standard",
        }
    )
    frappe.db.commit()  # nosemgrep


class SumuTestCase(_Base):
    """Creates the SUMU test company, customers, item and accounts before the class runs.
    The base class rolls the database back after the class."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ensure_test_data()
