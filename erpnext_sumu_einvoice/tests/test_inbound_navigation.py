"""1.4.3: received documents come only from SUMU (sync, no "new"), and are reachable from Buying."""

from unittest.mock import patch

import frappe

from erpnext_sumu_einvoice.setup import buying_sidebar
from erpnext_sumu_einvoice.tests.utils import SumuTestCase


def _buying_entries():
    """The Buying sidebar as this Frappe version stores it, as (link_to, label) in order."""
    if frappe.db.exists("DocType", "Custom Sidebar"):
        from frappe.desk.doctype.custom_sidebar import custom_sidebar as cs

        return [(i.get("link_to"), i.get("label")) for i in cs.layer_arrangement("Buying", None)]
    if frappe.db.exists("DocType", "Workspace Sidebar") and frappe.db.exists("Workspace Sidebar", "Buying"):
        return [
            (r.link_to, r.label)
            for r in frappe.get_all(
                "Workspace Sidebar Item",
                filters={"parenttype": "Workspace Sidebar", "parent": "Buying"},
                fields=["link_to", "label"],
                order_by="idx asc",
            )
        ]
    return None  # Frappe 15: no such sidebar


class TestInboundNavigation(SumuTestCase):
    def test_nobody_creates_inbound_documents_by_hand(self):
        self.assertTrue(frappe.get_meta("SUMU Inbound Document").in_create)

    def test_sync_reads_sumu_for_connected_companies(self):
        from erpnext_sumu_einvoice.tests.fixtures import COMPANY

        with (
            patch("erpnext_sumu_einvoice.tasks._connected_companies", return_value=[COMPANY]),
            patch("erpnext_sumu_einvoice.tasks.poll_changes_for_company", return_value=0) as poll,
        ):
            from erpnext_sumu_einvoice.utils.inbound_sync import sync_inbound

            result = sync_inbound()
        self.assertEqual(result["companies"], 1)
        self.assertEqual(result["new"], 0)
        self.assertEqual(result["failed"], [])
        self.assertTrue(poll.called)

    def test_sync_needs_read_permission(self):
        frappe.set_user("Guest")
        try:
            from erpnext_sumu_einvoice.utils.inbound_sync import sync_inbound

            with self.assertRaises(frappe.PermissionError):
                sync_inbound()
        finally:
            frappe.set_user("Administrator")

    def test_buying_sidebar_entry_after_purchase_invoice_once(self):
        frappe.db.set_default(buying_sidebar.DONE_FLAG, None)
        buying_sidebar.add_to_buying_sidebar()
        buying_sidebar.add_to_buying_sidebar()
        entries = _buying_entries()
        if entries is None:
            return  # Frappe 15: nothing to check
        links = [link for link, _label in entries]
        self.assertEqual(links.count("SUMU Inbound Document"), 1)
        if "Purchase Invoice" in links:
            self.assertEqual(links.index("SUMU Inbound Document"), links.index("Purchase Invoice") + 1)

    def test_sidebar_failure_never_breaks_install(self):
        with (
            patch.object(buying_sidebar, "_add_site_layer_item", side_effect=RuntimeError("boom")),
            patch.object(buying_sidebar, "_add_workspace_sidebar_item", side_effect=RuntimeError("boom")),
        ):
            buying_sidebar.add_to_buying_sidebar()  # logged, not raised
