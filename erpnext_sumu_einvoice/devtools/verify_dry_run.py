# bench --site <site> execute erpnext_sumu_einvoice.devtools.verify_dry_run.run
import json

import frappe


def run(name=None):
    if not name:
        name = frappe.db.get_value(
            "Sales Invoice",
            {"remarks": ["like", "%SUMU-SAMPLE%"], "docstatus": 1},
            "name",
            order_by="creation desc",
        )
    doc = frappe.get_doc("Sales Invoice", name)
    result = doc.sumu_validate_payload()
    print(json.dumps({"invoice": name, "dry_run": result}, indent=2, default=str))
    return result