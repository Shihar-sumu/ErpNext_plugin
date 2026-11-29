# bench --site <site> execute erpnext_sumu_einvoice.devtools.verify_v12.run
"""Dry-run sample invoice, UBL→PI smoke test, optional sync/stages."""

from __future__ import annotations

import json
from pathlib import Path

import frappe
from frappe.utils.file_manager import save_file

from erpnext_sumu_einvoice.utils.sync import apply_transaction_to_invoice
from erpnext_sumu_einvoice.utils.ubl_import import create_purchase_invoice_from_ubl


def run():
    out = {"dry_run": None, "ubl_pi": None, "stages": None, "sync": None}

    inv_name = frappe.db.get_value(
        "Sales Invoice",
        {"remarks": ["like", "%SUMU-SAMPLE%"], "docstatus": 1},
        "name",
        order_by="creation desc",
    )
    if not inv_name:
        inv_name = frappe.db.get_value("Sales Invoice", {"docstatus": 1}, "name", order_by="creation desc")
    if not inv_name:
        frappe.throw(frappe._("No submitted Sales Invoice found."))

    doc = frappe.get_doc("Sales Invoice", inv_name)
    out["invoice"] = inv_name
    try:
        out["dry_run"] = doc.sumu_validate_payload()
    except Exception as exc:
        out["dry_run_error"] = str(exc)

    company = doc.company
    fixture = Path(frappe.get_app_path("erpnext_sumu_einvoice")).parent / "tests" / "data" / "pint_om_invoice.xml"
    if not fixture.is_file():
        frappe.throw(f"Missing fixture: {fixture}")

    xml = fixture.read_bytes()
    txn = "VERIFY-UBL-" + frappe.generate_hash(length=10)
    inbound = frappe.get_doc(
        {
            "doctype": "SUMU Inbound Document",
            "document_id": txn,
            "company": company,
            "invoice_number": "SUP-VERIFY-UBL",
            "status": "received",
            "has_xml": 1,
        }
    ).insert(ignore_permissions=True)
    save_file("SUMU-VERIFY-UBL.xml", xml, "SUMU Inbound Document", inbound.name, is_private=1)

    pi_name = create_purchase_invoice_from_ubl(xml, company, inbound.name, txn)
    inbound.db_set({"purchase_invoice": pi_name, "status": "linked"})
    pi = frappe.get_doc("Purchase Invoice", pi_name)
    out["ubl_pi"] = {
        "inbound": inbound.name,
        "purchase_invoice": pi_name,
        "qty": pi.items[0].qty if pi.items else None,
        "rate": pi.items[0].rate if pi.items else None,
    }

    mock = {
        "transaction_id": doc.get("sumu_transaction_id") or "mock-txn",
        "invoice_uuid": doc.get("sumu_invoice_uuid"),
        "delivery": {"status": "delivered"},
        "tax_report": {"status": "acknowledged", "reported_at": "2026-11-21T10:00:00Z"},
        "events": [
            {"status": "queued", "at": "2026-11-21T09:00:00Z"},
            {"status": "sent", "at": "2026-11-21T09:01:00Z"},
            {"status": "delivered", "at": "2026-11-21T09:05:00Z"},
        ],
    }
    apply_transaction_to_invoice(inv_name, mock, defer_downloads=True)
    stages = frappe.get_all(
        "SUMU Processing Stage",
        filters={"parent": inv_name, "parenttype": "Sales Invoice"},
        fields=["stage_name", "result", "sequence"],
        order_by="sequence asc",
    )
    out["stages"] = {"count": len(stages), "rows": stages}

    if doc.get("sumu_transaction_id"):
        try:
            doc.sumu_sync_status()
            out["sync"] = "ok"
        except Exception as exc:
            out["sync_error"] = str(exc)
    else:
        out["sync"] = "skipped (no sumu_transaction_id)"

    print(json.dumps(out, indent=2, default=str))
    return out