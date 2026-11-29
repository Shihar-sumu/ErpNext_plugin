# bench --site <site> execute erpnext_sumu_einvoice.setup.repair_company_tab.run

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from erpnext_sumu_einvoice.setup.custom_fields import CUSTOM_FIELDS


def _anchor_field():
	if frappe.db.exists("DocField", {"parent": "Company", "fieldname": "dashboard_tab"}):
		return "dashboard_tab"
	last_tab = frappe.db.sql(
		"""
		SELECT fieldname FROM `tabDocField`
		WHERE parent = 'Company' AND fieldtype = 'Tab Break'
		ORDER BY idx DESC LIMIT 1
		"""
	)
	return last_tab[0][0] if last_tab else "company_name"


def _reindex_company_sumu_fields(anchor_field):
	anchor_idx = frappe.db.get_value("DocField", {"parent": "Company", "fieldname": anchor_field}, "idx")
	if not anchor_idx:
		anchor_idx = frappe.db.sql(
			"SELECT MAX(idx) FROM `tabDocField` WHERE parent='Company'"
		)[0][0] or 100
	names = [f["fieldname"] for f in CUSTOM_FIELDS["Company"]]
	for offset, fieldname in enumerate(names, start=1):
		frappe.db.set_value(
			"Custom Field",
			{"dt": "Company", "fieldname": fieldname},
			"idx",
			anchor_idx + offset,
			update_modified=False,
		)


def run():
	"""Re-anchor SUMU tab after Dashboard on Company (fixes missing tab in Desk)."""
	insert_after = _anchor_field()
	cf = frappe.get_doc("Custom Field", {"dt": "Company", "fieldname": "sumu_einvoice_tab"})
	cf.insert_after = insert_after
	cf.save(ignore_permissions=True)

	fields = {
		"Company": [{**f, "module": "Sumu Einvoice"} for f in CUSTOM_FIELDS["Company"]],
	}
	create_custom_fields(fields, update=True)
	_reindex_company_sumu_fields(insert_after)
	frappe.clear_cache(doctype="Company")
	frappe.reload_doctype("Company", force=True)
	frappe.db.commit()  # nosemgrep
	idx = frappe.db.get_value("Custom Field", cf.name, "idx")
	return {"insert_after": insert_after, "sumu_tab_idx": idx}