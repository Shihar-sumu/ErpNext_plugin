import frappe
from frappe.model.document import Document

from erpnext_sumu_einvoice.utils.inbound import create_draft_purchase_invoice, fetch_inbound_files


class SUMUInboundDocument(Document):
    pass


@frappe.whitelist()
def download_files(name):
    return fetch_inbound_files(name)


@frappe.whitelist()
def create_purchase_invoice(name):
    return create_draft_purchase_invoice(name)