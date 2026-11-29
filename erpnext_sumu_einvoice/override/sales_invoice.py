# -*- coding: utf-8 -*-
"""SUMU actions on the Sales Invoice form. Each one checks permissions, never shows a raw
traceback for a SUMU answer, and returns {state, message, indicator} for the form."""
import json

import frappe
from frappe import _

from erpnext.accounts.doctype.sales_invoice.sales_invoice import SalesInvoice
from erpnext_sumu_einvoice.sumu import SumuApiError
from erpnext_sumu_einvoice.utils.permissions import require_invoice_access


def _result(state, message, indicator):
    return {"state": state, "message": message, "indicator": indicator}


class SumuSalesInvoiceMixin:
    """SUMU actions on the Sales Invoice. Frappe v16 adds this class to ERPNext's own Sales Invoice
    (hook extend_doctype_class); on v15 it is combined with it below (override_doctype_class)."""

    @frappe.whitelist(methods=["POST"])
    def sumu_send(self):
        require_invoice_access("Sales Invoice", self.name, "submit")
        from erpnext_sumu_einvoice.utils.send import send_invoice

        result = send_invoice(self.name)
        frappe.db.commit()  # nosemgrep
        return dict(result)

    @frappe.whitelist(methods=["POST"])
    def sumu_queue_send(self):
        require_invoice_access("Sales Invoice", self.name, "submit")
        if self.docstatus != 1:
            frappe.throw(_("Submit the invoice first."))
        if self.get("sumu_transaction_id") and self.get("sumu_delivery_status") != "draft":
            return _result("already_sent", _("Already sent to SUMU."), "green")
        self.db_set({"sumu_send_queued": 1, "sumu_next_attempt_at": None}, update_modified=False)
        from erpnext_sumu_einvoice.utils.send import enqueue_send

        enqueue_send(self.name)
        return _result("queued", _("Queued: it is sent in the background within a minute."), "blue")

    @frappe.whitelist()
    def sumu_validate_payload(self):
        """Local checks first, then SUMU's dry run. Nothing is issued."""
        require_invoice_access("Sales Invoice", self.name, "read")
        from erpnext_sumu_einvoice.utils.company import get_sumu_client
        from erpnext_sumu_einvoice.utils.payload import presend_check

        if self.get("sumu_transaction_id") and self.get("sumu_delivery_status") != "draft":
            return _result("already_sent", _("Already issued through SUMU: nothing to check."), "green")

        problems, payload = presend_check(self)
        if problems:
            return _result("problems", _problems_html(_("Fix these before sending:"), problems), "red")
        try:
            result = get_sumu_client(self.company).dry_run(payload) or {}
        except SumuApiError as exc:
            return _result("problems", _problems_html(_("SUMU refused the invoice:"), exc.details_as_text().split("\n")), "red")
        errors = [i.get("message") for i in result.get("issues") or [] if i.get("severity") == "error"]
        warnings = [
            i.get("message")
            for i in result.get("issues") or []
            if i.get("severity") == "warning" and not str(i.get("rule_id") or "").endswith("META-001")
        ]
        if not result.get("valid", not errors) or errors:
            return _result("problems", _problems_html(_("SUMU found errors:"), errors or [_("Invalid")]), "red")
        msg = _("SUMU checked the invoice: it is valid and ready to send.")
        if warnings:
            msg += _problems_html("<br>" + _("Warnings:"), warnings)
        return _result("valid", msg, "green" if not warnings else "orange")

    @frappe.whitelist(methods=["POST"])
    def sumu_sync_status(self):
        require_invoice_access("Sales Invoice", self.name, "read")
        from erpnext_sumu_einvoice.utils.sync import sync_invoice

        try:
            data = sync_invoice(self.name)
        except SumuApiError as exc:
            return _result("error", exc.user_message(), "red")
        frappe.db.commit()  # nosemgrep
        delivery = (data.get("delivery") or {}).get("status") or data.get("status")
        tax = (data.get("tax_report") or {}).get("status")
        return _result("synced", _("Updated from SUMU: delivery {0}, tax report {1}.").format(delivery, tax), "green")

    @frappe.whitelist(methods=["POST"])
    def sumu_resubmit_tax_report(self):
        require_invoice_access("Sales Invoice", self.name, "submit")
        from erpnext_sumu_einvoice.utils.company import get_sumu_client

        if self.get("sumu_tax_report_status") != "failed":
            frappe.throw(_("Only a failed tax report can be resubmitted."))
        taxpayer_id = frappe.db.get_value("Company", self.company, "sumu_taxpayer_id")
        try:
            get_sumu_client(self.company).resubmit_tax_report(self.sumu_transaction_id, taxpayer_id)
        except SumuApiError as exc:
            return _result("error", exc.user_message(), "red")
        self.db_set("sumu_tax_report_status", "submitted", update_modified=False)
        return _result("resubmitted", _("Tax report resubmitted to the Tax Authority."), "green")

    @frappe.whitelist(methods=["POST"])
    def sumu_check_participant(self):
        require_invoice_access("Sales Invoice", self.name, "read")
        from erpnext_sumu_einvoice.utils.customer import check_customer_on_peppol

        return check_customer_on_peppol(self.customer, self.company)

    @frappe.whitelist(methods=["POST"])
    def sumu_fetch_all_documents(self):
        require_invoice_access("Sales Invoice", self.name, "read")
        from erpnext_sumu_einvoice.utils.documents import fetch_final_documents

        if not self.get("sumu_transaction_id"):
            frappe.throw(_("This invoice has not been sent to SUMU yet."))
        try:
            fetch_final_documents(self.name, defer_error=False)
        except SumuApiError as exc:
            return _result("error", exc.user_message(), "red")
        return _result("done", _("SUMU files are attached to the invoice (PDF, XML, Tax Data Document)."), "green")

    @frappe.whitelist(methods=["POST"])
    def sumu_download_document(self, kind: str = "invoice.pdf"):
        require_invoice_access("Sales Invoice", self.name, "read")
        from erpnext_sumu_einvoice.utils.documents import KINDS, download_one

        if kind not in KINDS:
            frappe.throw(_("Unknown document type."))
        if not self.get("sumu_transaction_id"):
            frappe.throw(_("This invoice has not been sent to SUMU yet."))
        try:
            f = download_one(self, kind)
        except SumuApiError as exc:
            frappe.throw(exc.user_message(), title=_("SUMU"))
        return f.file_url

    @frappe.whitelist()
    def sumu_show_response(self):
        require_invoice_access("Sales Invoice", self.name, "read")
        tx = self.get("sumu_transaction_id") or self.get("sumu_draft_id")
        if tx:
            from erpnext_sumu_einvoice.utils.company import get_sumu_client

            taxpayer_id = frappe.db.get_value("Company", self.company, "sumu_taxpayer_id")
            try:
                data = get_sumu_client(self.company).get_transaction(tx, taxpayer_id=taxpayer_id)
                return json.dumps(data, indent=2, default=str)
            except SumuApiError:
                pass
        if self.get("sumu_last_response"):
            return self.sumu_last_response
        frappe.throw(_("No SUMU data on this invoice yet."))


def _problems_html(title, items):
    items = [frappe.utils.escape_html(str(i)).lstrip("- ") for i in items if str(i).strip()]
    return f"{title}<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


class SumuSalesInvoice(SumuSalesInvoiceMixin, SalesInvoice):
    """Frappe v15 only: v15 has no extend_doctype_class hook."""
