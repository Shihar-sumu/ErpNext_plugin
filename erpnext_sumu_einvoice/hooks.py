import frappe

app_name = "erpnext_sumu_einvoice"
app_title = "SUMU E-Invoicing"
app_publisher = "OceanGate for Smart Technologies LLC"
app_description = "Oman Fawtara e-invoicing over Peppol through the SUMU API"
app_email = "support@joinsumu.com"
app_license = "mit"
app_version = "1.4.1"

required_apps = ["erpnext"]

# {{ sumu_fawtara_qr(doc) }} in any Sales Invoice print format (the "SUMU Tax Invoice" format uses it)
jinja = {"methods": ["erpnext_sumu_einvoice.utils.print_qr.sumu_fawtara_qr"]}

after_install = "erpnext_sumu_einvoice.setup.install.after_install"
after_migrate = "erpnext_sumu_einvoice.setup.install.after_migrate"
before_uninstall = "erpnext_sumu_einvoice.setup.install.before_uninstall"
before_tests = "erpnext_sumu_einvoice.tests.utils.before_tests"

doc_events = {
    "Customer": {"before_save": "erpnext_sumu_einvoice.utils.customer.before_save_customer"},
    "Item": {"before_save": "erpnext_sumu_einvoice.utils.item.before_save_item"},
    "Sales Invoice": {
        "validate": "erpnext_sumu_einvoice.utils.invoice_events.validate",
        "before_submit": "erpnext_sumu_einvoice.utils.invoice_events.before_submit",
        "on_submit": "erpnext_sumu_einvoice.utils.invoice_events.on_submit",
        "before_cancel": "erpnext_sumu_einvoice.utils.invoice_events.before_cancel",
    },
}

fixtures = [
    {
        "dt": "Custom Field",
        "filters": [["module", "=", "Sumu Einvoice"]],
    },
]

scheduler_events = {
    "cron": {
        # every minute: retries must fit SUMU's 1-hour B2B window (the query only reads queued invoices)
        "* * * * *": [
            "erpnext_sumu_einvoice.tasks.send_queued_invoices",
        ],
        "*/5 * * * *": [
            "erpnext_sumu_einvoice.tasks.poll_sumu_changes",
        ],
        "*/15 * * * *": [
            "erpnext_sumu_einvoice.tasks.sync_pending_transactions",
            "erpnext_sumu_einvoice.tasks.fetch_pending_documents",
        ],
    },
    "weekly": [
        "erpnext_sumu_einvoice.tasks.sync_hs_codes",
        "erpnext_sumu_einvoice.tasks.sync_service_types",
    ],
}

# Frappe v16 can add methods to a DocType without replacing its class, so other apps that also change
# Sales Invoice keep working. v15 has no such hook and needs the class override.
if int(frappe.__version__.split(".")[0]) >= 16:
    extend_doctype_class = {
        "Sales Invoice": ["erpnext_sumu_einvoice.override.sales_invoice.SumuSalesInvoiceMixin"],
    }
else:
    override_doctype_class = {  # nosemgrep
        "Sales Invoice": "erpnext_sumu_einvoice.override.sales_invoice.SumuSalesInvoice",
    }

doctype_js = {
    "Sales Invoice": "public/js/sales_invoice.js",
    "Company": "public/js/company.js",
    "Customer": "public/js/customer.js",
    "Item": "public/js/item.js",
    "SUMU Inbound Document": "public/js/sumu_inbound_document.js",
    "Purchase Invoice": "public/js/purchase_invoice.js",
}

doctype_list_js = {
    "Sales Invoice": "public/js/sales_invoice_list.js",
}
