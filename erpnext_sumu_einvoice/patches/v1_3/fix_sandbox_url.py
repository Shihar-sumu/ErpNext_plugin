import frappe

OLD = ("https://api.staging.joinsumu.com/v1/api", "https://api.staging.joinsumu.com/v1/api/")
NEW = "https://sandbox.api.joinsumu.com/v1/api"


def execute():
    """Companies created before 1.3.0 stored the staging URL as their sandbox URL."""
    if not frappe.db.has_column("Company", "sumu_test_base_url"):
        return
    for name in frappe.get_all("Company", filters={"sumu_test_base_url": ["in", OLD]}, pluck="name"):
        frappe.db.set_value("Company", name, "sumu_test_base_url", NEW, update_modified=False)
    for name in frappe.get_all("Company", filters={"sumu_test_base_url": ["in", ("", None)]}, pluck="name"):
        frappe.db.set_value("Company", name, "sumu_test_base_url", NEW, update_modified=False)
