import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from erpnext_sumu_einvoice.setup.buying_sidebar import add_to_buying_sidebar, remove_from_buying_sidebar
from erpnext_sumu_einvoice.setup.custom_fields import CUSTOM_FIELDS


def _apply_custom_fields():
    fields = {
        dt: [{**f, "module": "Sumu Einvoice"} for f in field_list]
        for dt, field_list in CUSTOM_FIELDS.items()
    }
    create_custom_fields(fields, update=True)


def _site_settings():
    from erpnext_sumu_einvoice.utils.payload import site_id
    from erpnext_sumu_einvoice.utils.permissions import ensure_role

    ensure_role()
    site_id()
    if not frappe.db.get_default("sumu_webhook_secret"):
        frappe.db.set_default("sumu_webhook_secret", "whsec_" + frappe.generate_hash(length=32))


def after_install():
    _apply_custom_fields()
    _site_settings()
    add_to_buying_sidebar()
    frappe.db.commit()  # nosemgrep


def after_migrate():
    _apply_custom_fields()
    _site_settings()
    from erpnext_sumu_einvoice.setup.repair_company_tab import run as repair_company_tab

    repair_company_tab()
    _bootstrap_service_types()
    add_to_buying_sidebar()


def before_uninstall():
    remove_from_buying_sidebar()


def _bootstrap_service_types():
    from erpnext_sumu_einvoice.utils.codelist_sync import (
        link_item_legacy_service_types,
        sync_service_types_from_sumu,
    )

    if not frappe.db.exists("DocType", "SUMU Service Type"):
        return
    if frappe.db.count("SUMU Service Type") == 0:
        try:
            sync_service_types_from_sumu()
        except Exception:
            frappe.log_error(title="SUMU service type bootstrap")
    link_item_legacy_service_types()