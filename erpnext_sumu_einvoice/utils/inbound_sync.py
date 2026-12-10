"""Sync received documents from SUMU on demand, from the SUMU Inbound Document list.

Received documents only ever come from SUMU, so the list offers a sync instead of a "new" button.
Anyone who can read the list can run it: it only reads SUMU's changes feed for the companies the
user can see, the same feed the scheduler reads every 5 minutes, and sends nothing.
"""

import frappe
from frappe import _

from erpnext_sumu_einvoice.sumu.exceptions import SumuApiError


@frappe.whitelist(methods=["POST"])
def sync_inbound():
    if not frappe.has_permission("SUMU Inbound Document", "read"):
        frappe.throw(_("You are not allowed to see SUMU Inbound Documents."), frappe.PermissionError)

    from erpnext_sumu_einvoice.tasks import _connected_companies, poll_changes_for_company

    companies = [c for c in _connected_companies() if frappe.has_permission("Company", "read", doc=c)]
    if not companies:
        frappe.throw(
            _("No company is connected to SUMU yet. Set it up in Company → SUMU E-Invoicing."),
            title=_("SUMU"),
        )

    before = frappe.db.count("SUMU Inbound Document")
    failed = []
    for company in companies:
        try:
            poll_changes_for_company(company, max_pages=5, raise_errors=True)
        except SumuApiError as exc:
            failed.append(_("{0}: {1}").format(company, exc.user_message()))

    return {
        "new": frappe.db.count("SUMU Inbound Document") - before,
        "companies": len(companies),
        "failed": failed,
    }
