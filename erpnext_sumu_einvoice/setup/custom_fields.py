EXEMPTION_REASON_CODES = ['VATZR-OM-01', 'VATZR-OM-02', 'VATZR-OM-03', 'VATZR-OM-04', 'VATZR-OM-05', 'VATZR-OM-06', 'VATZR-OM-07', 'VATZR-OM-08', 'VATZR-OM-09', 'VATZR-OM-10', 'VATZR-OM-11', 'VATZR-OM-12', 'VATZR-OM-13', 'VATZR-OM-14', 'VATZR-OM-15', 'VATZR-OM-16', 'VATEX-OM-01', 'VATEX-OM-02', 'VATEX-OM-03', 'VATEX-OM-04', 'VATEX-OM-05', 'VATEX-OM-06', 'VATEX-OM-07', 'VATEX-OM-08', 'VATEX-OM-09', 'VATEX-OM-10', 'VATEX-OM-11', 'VATEX-OM-12']

CUSTOM_FIELDS = {
    "Account": [
        {
            "fieldname": "sumu_tax_section",
            "label": "SUMU (Oman PINT)",
            "fieldtype": "Section Break",
            "insert_after": "tax_rate",
            "collapsible": 1,
        },
        {
            "fieldname": "sumu_tax_category_code",
            "label": "SUMU Tax Category",
            "fieldtype": "Select",
            "options": "\nS\nZ\nE\nO",
            "description": "S standard rate (5%) · Z zero-rated (0%) · E exempt (0%) · O outside the scope of VAT (0%)",
            "insert_after": "sumu_tax_section",
            "depends_on": "eval:doc.account_type=='Tax'",
        },
        {
            "fieldname": "sumu_tax_exemption_reason_code",
            "label": "SUMU Exemption / Zero-rating Reason",
            "fieldtype": "Select",
            "options": "\n" + "\n".join(EXEMPTION_REASON_CODES),
            "insert_after": "sumu_tax_category_code",
            "depends_on": "eval:doc.account_type=='Tax' && ['Z','E'].includes(doc.sumu_tax_category_code)",
            "description": "Required for Z (VATZR-OM-xx) and E (VATEX-OM-xx). "
            "e.g. VATZR-OM-10 direct export of goods, VATZR-OM-09 export of services, VATEX-OM-01 financial services.",
        },
        {
            "fieldname": "sumu_tax_exemption_reason_text",
            "label": "SUMU Exemption Reason Text",
            "fieldtype": "Data",
            "insert_after": "sumu_tax_exemption_reason_code",
            "depends_on": "eval:doc.account_type=='Tax' && ['Z','E','O'].includes(doc.sumu_tax_category_code)",
        },
        {
            "fieldname": "sumu_charge_reason_code",
            "label": "SUMU Charge Reason Code",
            "fieldtype": "Data",
            "insert_after": "sumu_tax_exemption_reason_text",
            "depends_on": "eval:doc.account_type!='Tax'",
            "description": "Used when this account is added as a charge (e.g. freight) on a Sales Invoice. "
            "UNCL 7161 code, e.g. FC freight, ABK miscellaneous. Empty: FC for freight/shipping accounts, else ABK.",
        },
    ],
    "Address": [
        {
            "fieldname": "sumu_address_line_2",
            "label": "Address Line 2 (Area/District)",
            "fieldtype": "Data",
            "insert_after": "address_line2",
        },
        {
            "fieldname": "sumu_address_line_3",
            "label": "Address Line 3 (Wilayat)",
            "fieldtype": "Data",
            "insert_after": "sumu_address_line_2",
        },
    ],
    "Company": [
        {
            "fieldname": "sumu_einvoice_tab",
            "label": "SUMU E-Invoicing",
            "fieldtype": "Tab Break",
            "insert_after": "dashboard_tab",
        },
        {
            "fieldname": "sumu_environment",
            "label": "SUMU Environment",
            "fieldtype": "Select",
            "options": "test\nlive",
            "default": "test",
            "insert_after": "sumu_einvoice_tab",
        },
        {
            "fieldname": "sumu_api_key",
            "label": "SUMU API Key",
            "fieldtype": "Password",
            "insert_after": "sumu_environment",
        },
        {
            "fieldname": "sumu_data_consent",
            "label": "Allow sending data to SUMU",
            "fieldtype": "Check",
            "insert_after": "sumu_api_key",
        },
        {
            "fieldname": "sumu_taxpayer_id",
            "label": "SUMU Taxpayer ID",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_data_consent",
        },
        {
            "fieldname": "sumu_peppol_id",
            "label": "Peppol Participant ID",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_taxpayer_id",
        },
        {
            "fieldname": "sumu_peppol_status",
            "label": "Peppol Registration Status",
            "fieldtype": "Select",
            "options": "not_registered\nregistered\nfailed\nremoved",
            "default": "not_registered",
            "read_only": 1,
            "insert_after": "sumu_peppol_id",
        },
        {
            "fieldname": "sumu_cr_number",
            "label": "Commercial Registration Number",
            "fieldtype": "Data",
            "insert_after": "sumu_peppol_status",
        },
        {
            "fieldname": "sumu_address_line_2",
            "label": "Address Line 2 (Area/District)",
            "fieldtype": "Data",
            "insert_after": "sumu_cr_number",
        },
        {
            "fieldname": "sumu_address_line_3",
            "label": "Address Line 3 (Wilayat)",
            "fieldtype": "Data",
            "insert_after": "sumu_address_line_2",
        },
        {
            "fieldname": "sumu_country_subdivision",
            "label": "Governorate",
            "fieldtype": "Data",
            "insert_after": "sumu_address_line_3",
        },
        {
            "fieldname": "sumu_peppol_capabilities",
            "label": "Published Capability Keys",
            "fieldtype": "Small Text",
            "read_only": 1,
            "insert_after": "sumu_country_subdivision",
        },
        {
            "fieldname": "sumu_feed_cursor",
            "fieldtype": "Data",
            "hidden": 1,
            "insert_after": "sumu_peppol_capabilities",
        },
        {
            "fieldname": "sumu_feed_offset",
            "fieldtype": "Int",
            "hidden": 1,
            "default": "0",
            "insert_after": "sumu_feed_cursor",
        },
        {
            "fieldname": "sumu_feed_last_run_at",
            "label": "Last Checked with SUMU",
            "fieldtype": "Datetime",
            "read_only": 1,
            "insert_after": "sumu_feed_offset",
        },
        {
            "fieldname": "sumu_test_base_url",
            "label": "Sandbox Base URL",
            "fieldtype": "Data",
            "default": "https://sandbox.api.joinsumu.com/v1/api",
            "insert_after": "sumu_feed_last_run_at",
        },
        {
            "fieldname": "sumu_live_base_url",
            "label": "Live Base URL",
            "fieldtype": "Data",
            "default": "https://api.joinsumu.com/v1/api",
            "insert_after": "sumu_test_base_url",
        },
        {
            "fieldname": "sumu_payment_means_code",
            "label": "Default SUMU Payment Means Code",
            "fieldtype": "Select",
            "options": "10\n30\n42\n48\n49\n57\n58\n59\n97",
            "default": "30",
            "insert_after": "sumu_live_base_url",
        },
        {
            "fieldname": "sumu_charges_as",
            "label": "Send freight and other charges as",
            "fieldtype": "Select",
            "options": "Item line\nDocument charge",
            "default": "Item line",
            "insert_after": "sumu_payment_means_code",
            "description": "Charges such as freight (an 'Actual' row on a non-VAT account). 'Item line' adds them as a "
            "service line (works today). 'Document charge' sends them as a PINT document-level charge "
            "(SUMU's sandbox returned a server error for these on 24 Nov 2026).",
        },
        {
            "fieldname": "sumu_auto_send",
            "label": "Send to SUMU automatically on submit",
            "fieldtype": "Check",
            "default": "1",
            "insert_after": "sumu_charges_as",
            "description": "B2B invoices must reach SUMU within 1 hour of their issue time. "
            "When ticked, every submitted Sales Invoice is sent in the background right away.",
        },
    ],
    "Sales Invoice": [
        {
            "fieldname": "sumu_fawtara_tab",
            "label": "Fawtara",
            "fieldtype": "Tab Break",
            "insert_after": "connections_tab",
            # explicit empty value: older versions showed the tab only after submit, and a key that is
            # simply left out is not cleared on existing sites
            "depends_on": "",
        },
        {
            "fieldname": "sumu_transaction_id",
            "label": "SUMU Transaction ID",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_fawtara_tab",
        },
        {
            "fieldname": "sumu_document_id",
            "label": "SUMU Document ID",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_transaction_id",
        },
        {
            "fieldname": "sumu_invoice_uuid",
            "label": "SUMU Invoice UUID",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_document_id",
        },
        {
            "fieldname": "sumu_delivery_status",
            "label": "SUMU Status",
            "in_list_view": 1,
            "in_standard_filter": 1,
            "fieldtype": "Select",
            "options": "not_sent\ndraft\nqueued\nsent\ndelivered\nfailed\nrejected\nskipped",
            "default": "not_sent",
            "read_only": 1,
            "insert_after": "sumu_invoice_uuid",
        },
        {
            "fieldname": "sumu_tax_report_status",
            "label": "Tax Report Status",
            "fieldtype": "Select",
            "options": "pending\nsubmitted\nacknowledged\nrejected\nfailed\nself_billing_required\ndisregarded\nskipped",
            "default": "pending",
            "read_only": 1,
            "insert_after": "sumu_delivery_status",
        },
        {
            "fieldname": "sumu_transaction_type",
            "label": "Transaction Type",
            "fieldtype": "Select",
            "options": "\nb2b\nb2c",
            "default": "",
            "allow_on_submit": 1,
            "insert_after": "sumu_tax_report_status",
            "description": "Empty: set automatically. B2B when the customer has a VAT number or Peppol ID, "
            "otherwise B2C (simplified invoice).",
        },
        {
            "fieldname": "sumu_issue_date",
            "label": "Issue Date (sent to SUMU)",
            "fieldtype": "Date",
            "read_only": 1,
            "insert_after": "sumu_transaction_type",
        },
        {
            "fieldname": "sumu_issue_time",
            "label": "Issue Time (Oman)",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_issue_date",
        },
        {
            "fieldname": "sumu_flag_export",
            "allow_on_submit": 1,
            "label": "Export Invoice",
            "fieldtype": "Check",
            "insert_after": "sumu_issue_time",
        },
        {
            "fieldname": "sumu_flag_ecommerce",
            "allow_on_submit": 1,
            "label": "E-Commerce",
            "fieldtype": "Check",
            "insert_after": "sumu_flag_export",
        },
        {
            "fieldname": "sumu_flag_prepayment",
            "allow_on_submit": 1,
            "label": "Prepayment Invoice",
            "fieldtype": "Check",
            "insert_after": "sumu_flag_ecommerce",
        },
        {
            "fieldname": "sumu_reason_for_issuance",
            "label": "Reason for Issuance (credit/debit note)",
            "fieldtype": "Select",
            "options": "\nCAN\nQTY\nVAL\nVAT\nOTH",
            "allow_on_submit": 1,
            "depends_on": "eval:doc.is_return || doc.is_debit_note",
            "insert_after": "sumu_flag_prepayment",
            "description": "CAN cancellation or return · QTY change in quantity · VAL change in value · "
            "VAT change in VAT treatment · OTH other",
        },
        {
            "fieldname": "sumu_correction_note",
            "label": "Correction Note",
            "fieldtype": "Small Text",
            "allow_on_submit": 1,
            "depends_on": "eval:doc.is_return || doc.is_debit_note",
            "insert_after": "sumu_reason_for_issuance",
            "description": "Optional explanation for the buyer, sent as the invoice note.",
        },
        {
            "fieldname": "sumu_last_error",
            "label": "Last SUMU Error",
            "fieldtype": "Small Text",
            "read_only": 1,
            "insert_after": "sumu_correction_note",
        },
        {
            "fieldname": "sumu_send_queued",
            "label": "Queued for SUMU Send",
            "fieldtype": "Check",
            "default": "0",
            "read_only": 1,
            "insert_after": "sumu_last_error",
        },
        {
            "fieldname": "sumu_buyer_refused",
            "label": "Buyer Refused",
            "fieldtype": "Check",
            "read_only": 1,
            "insert_after": "sumu_send_queued",
        },
        {
            "fieldname": "sumu_sent_at",
            "label": "SUMU Sent At",
            "fieldtype": "Datetime",
            "read_only": 1,
            "insert_after": "sumu_buyer_refused",
        },
        {
            "fieldname": "sumu_delivered_at",
            "label": "SUMU Delivered At",
            "fieldtype": "Datetime",
            "read_only": 1,
            "insert_after": "sumu_sent_at",
        },
        {
            "fieldname": "sumu_tax_reported_at",
            "label": "SUMU Tax Reported At",
            "fieldtype": "Datetime",
            "read_only": 1,
            "insert_after": "sumu_delivered_at",
        },
        {
            "fieldname": "sumu_last_sync_at",
            "label": "SUMU Last Sync",
            "fieldtype": "Datetime",
            "read_only": 1,
            "insert_after": "sumu_tax_reported_at",
        },
        {
            "fieldname": "sumu_documents_pending",
            "label": "SUMU Documents Pending",
            "fieldtype": "Check",
            "read_only": 1,
            "insert_after": "sumu_last_sync_at",
        },
        {
            "fieldname": "sumu_documents_error",
            "label": "SUMU Download Error",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_documents_pending",
        },
        {
            "fieldname": "sumu_draft_id",
            "label": "SUMU Draft Transaction",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_documents_error",
        },
        {
            "fieldname": "sumu_qr_code_tlv",
            "label": "Fawtara QR (TLV)",
            "fieldtype": "Small Text",
            "read_only": 1,
            "insert_after": "sumu_draft_id",
        },
        {
            "fieldname": "sumu_tax_report_type",
            "label": "Tax Report Type",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_qr_code_tlv",
        },
        {
            "fieldname": "sumu_tax_report_reason",
            "label": "Tax Report Reason",
            "fieldtype": "Small Text",
            "read_only": 1,
            "insert_after": "sumu_tax_report_type",
        },
        {
            "fieldname": "sumu_documents_attempts",
            "fieldtype": "Int",
            "hidden": 1,
            "read_only": 1,
            "default": "0",
            "insert_after": "sumu_tax_report_reason",
        },
        {
            "fieldname": "sumu_send_attempts",
            "fieldtype": "Int",
            "hidden": 1,
            "read_only": 1,
            "default": "0",
            "insert_after": "sumu_documents_attempts",
        },
        {
            "fieldname": "sumu_next_attempt_at",
            "fieldtype": "Datetime",
            "hidden": 1,
            "read_only": 1,
            "insert_after": "sumu_send_attempts",
        },
        {
            "fieldname": "sumu_pending_key",
            "fieldtype": "Data",
            "hidden": 1,
            "read_only": 1,
            "insert_after": "sumu_next_attempt_at",
        },
        {
            "fieldname": "sumu_pending_body",
            "fieldtype": "Long Text",
            "hidden": 1,
            "read_only": 1,
            "insert_after": "sumu_pending_key",
        },
        {
            "fieldname": "sumu_remote_updated_at",
            "fieldtype": "Data",
            "hidden": 1,
            "read_only": 1,
            "insert_after": "sumu_pending_body",
        },
        {
            "fieldname": "sumu_section_submissions",
            "label": "SUMU Activity",
            "fieldtype": "Section Break",
            "insert_after": "sumu_remote_updated_at",
            "collapsible": 1,
        },
        {
            "fieldname": "sumu_stages",
            "label": "Processing Stages",
            "fieldtype": "Table",
            "options": "SUMU Processing Stage",
            "read_only": 1,
            "cannot_add_rows": 1,
            "cannot_delete_rows": 1,
            "insert_after": "sumu_section_submissions",
        },
        {
            "fieldname": "sumu_last_response",
            "label": "Last SUMU Response (JSON)",
            "fieldtype": "Code",
            "options": "JSON",
            "read_only": 1,
            "insert_after": "sumu_stages",
        },
    ],
    "Purchase Invoice": [
        {
            "fieldname": "sumu_inbound_section",
            "label": "SUMU Inbound",
            "fieldtype": "Section Break",
            "insert_after": "remarks",
            "collapsible": 1,
        },
        {
            "fieldname": "sumu_inbound_transaction_id",
            "label": "Inbound Transaction ID",
            "fieldtype": "Data",
            "read_only": 1,
            "insert_after": "sumu_inbound_section",
        },
        {
            "fieldname": "sumu_inbound_document",
            "label": "SUMU Inbound Document",
            "fieldtype": "Link",
            "options": "SUMU Inbound Document",
            "read_only": 1,
            "insert_after": "sumu_inbound_transaction_id",
        },
    ],
    "Customer": [
        {
            "fieldname": "sumu_einvoice_tab",
            "label": "SUMU E-Invoicing",
            "fieldtype": "Tab Break",
            "insert_after": "supplier_numbers",
        },
        {
            "fieldname": "sumu_section",
            "label": "Peppol / Fawtara",
            "fieldtype": "Section Break",
            "collapsible": 0,
            "insert_after": "sumu_einvoice_tab",
            "description": "B2B customers need the VAT number (Tax ID), a Peppol ID and a full billing address: "
            "street, Address Line 2 (Area/District), Address Line 3 (Wilayat), city and postal code.",
        },
        {
            "fieldname": "sumu_cr_number",
            "label": "Commercial Registration (CR)",
            "fieldtype": "Data",
            "insert_after": "sumu_section",
        },
        {
            "fieldname": "sumu_peppol_id",
            "label": "Peppol Participant ID",
            "fieldtype": "Data",
            "insert_after": "sumu_cr_number",
        },
        {
            "fieldname": "sumu_address_line_2",
            "label": "Address Line 2",
            "fieldtype": "Data",
            "insert_after": "sumu_peppol_id",
        },
        {
            "fieldname": "sumu_address_line_3",
            "label": "Address Line 3 (Wilayat)",
            "fieldtype": "Data",
            "insert_after": "sumu_address_line_2",
        },
        {
            "fieldname": "sumu_peppol_registered",
            "label": "Registered on Peppol",
            "fieldtype": "Check",
            "read_only": 1,
            "insert_after": "sumu_address_line_3",
        },
        {
            "fieldname": "sumu_peppol_checked_on",
            "label": "Peppol Checked On",
            "fieldtype": "Datetime",
            "read_only": 1,
            "insert_after": "sumu_peppol_registered",
        },
    ],
    "Item": [
        {
            "fieldname": "sumu_einvoice_tab",
            "label": "SUMU E-Invoicing",
            "fieldtype": "Tab Break",
            "insert_after": "prices_html",
        },
        {
            "fieldname": "sumu_section",
            "label": "Oman Fawtara codes",
            "fieldtype": "Section Break",
            "collapsible": 0,
            "insert_after": "sumu_einvoice_tab",
        },
        {
            "fieldname": "sumu_item_type",
            "label": "Item Type",
            "fieldtype": "Select",
            "options": "GS\nSV",
            "default": "GS",
            "description": "GS = goods (needs an Oman HS code), SV = services (needs a service type).",
            "insert_after": "sumu_section",
        },
        {
            "fieldname": "sumu_hs_code",
            "label": "Oman HS Code",
            "fieldtype": "Link",
            "options": "SUMU HS Code",
            "insert_after": "sumu_item_type",
        },
        {
            "fieldname": "sumu_item_classification_code",
            "label": "HS Code (legacy text)",
            "fieldtype": "Data",
            "insert_after": "sumu_hs_code",
        },
        {
            "fieldname": "sumu_service_type",
            "label": "Oman Service Type",
            "fieldtype": "Link",
            "options": "SUMU Service Type",
            "insert_after": "sumu_item_classification_code",
            "description": "UNGM service category from SUMU (PINT-OM). Goods lines use 00000000 automatically.",
        },
        {
            "fieldname": "sumu_service_type_code",
            "label": "Service Type (legacy text)",
            "fieldtype": "Data",
            "insert_after": "sumu_service_type",
            "read_only": 1,
        },
        {
            "fieldname": "sumu_unit_code",
            "label": "UN/ECE Unit Code",
            "fieldtype": "Data",
            "insert_after": "sumu_service_type_code",
        },
        {
            "fieldname": "sumu_isic_code",
            "label": "Oman ISIC Code",
            "fieldtype": "Data",
            "insert_after": "sumu_unit_code",
        },
        {
            "fieldname": "sumu_country_of_origin",
            "label": "Country of Origin",
            "fieldtype": "Link",
            "options": "Country",
            "insert_after": "sumu_isic_code",
        },
    ],
}

# Values that belong to one SUMU submission must never be copied to a duplicate or an amendment.
_COPYABLE = {"sumu_transaction_type", "sumu_flag_export", "sumu_flag_ecommerce", "sumu_flag_prepayment"}
for _f in CUSTOM_FIELDS["Sales Invoice"]:
    if _f["fieldtype"] not in ("Tab Break", "Section Break", "Column Break"):
        _f["print_hide"] = 1
        if _f["fieldname"] not in _COPYABLE:
            _f["no_copy"] = 1


# --------------------------------------------------------------------------- layout
# Field order and sections, applied by rebuilding the insert_after chain.

CUSTOM_FIELDS["Company"].extend(
    [
        {
            "fieldname": "sumu_purchase_vat_account",
            "label": "VAT account for supplier e-invoices",
            "fieldtype": "Link",
            "options": "Account",
            "description": "Input VAT account used on Purchase Invoices created from supplier e-invoices. "
            "Empty: the company's 5% VAT account.",
        },
        {
            "fieldname": "sumu_connection_error",
            "label": "Last connection problem",
            "fieldtype": "Small Text",
            "read_only": 1,
        },
        {
            "fieldname": "sumu_connection_error_at",
            "label": "Connection problem since",
            "fieldtype": "Datetime",
            "read_only": 1,
        },
    ]
)


def _sec(name, label, collapsible=0, depends_on=None):
    f = {"fieldname": name, "label": label, "fieldtype": "Section Break", "collapsible": collapsible}
    if depends_on:
        f["depends_on"] = depends_on
    return f


def _col(name):
    return {"fieldname": name, "fieldtype": "Column Break"}


def _layout(doctype, anchor, order, extra):
    by_name = {f["fieldname"]: f for f in CUSTOM_FIELDS[doctype]}
    for f in extra:
        by_name.setdefault(f["fieldname"], f)
    prev = anchor
    fields = []
    for name in order:
        f = by_name[name]
        f["insert_after"] = prev
        prev = name
        fields.append(f)
    for name, f in by_name.items():  # anything not listed goes at the end
        if name not in order:
            f["insert_after"] = prev
            prev = name
            fields.append(f)
    CUSTOM_FIELDS[doctype] = fields


_layout(
    "Company",
    "dashboard_tab",
    [
        "sumu_einvoice_tab",
        "sumu_connection_section", "sumu_environment", "sumu_api_key", "sumu_data_consent",
        "sumu_taxpayer_section", "sumu_taxpayer_id", "sumu_peppol_id", "sumu_col_taxpayer",
        "sumu_peppol_status", "sumu_peppol_capabilities", "sumu_feed_last_run_at",
        "sumu_details_section", "sumu_cr_number", "sumu_country_subdivision", "sumu_col_details",
        "sumu_address_line_2", "sumu_address_line_3",
        "sumu_options_section", "sumu_auto_send", "sumu_charges_as", "sumu_payment_means_code",
        "sumu_purchase_vat_account",
        "sumu_advanced_section", "sumu_connection_error", "sumu_connection_error_at",
        "sumu_test_base_url", "sumu_live_base_url", "sumu_feed_cursor", "sumu_feed_offset",
    ],
    [
        _sec("sumu_connection_section", "Connection"),
        _sec("sumu_taxpayer_section", "Taxpayer at SUMU"),
        _col("sumu_col_taxpayer"),
        _sec("sumu_details_section", "Company details on the e-invoice"),
        _col("sumu_col_details"),
        _sec("sumu_options_section", "Options"),
        _sec("sumu_advanced_section", "Advanced", collapsible=1),
    ],
)

_layout(
    "Sales Invoice",
    "connections_tab",
    [
        "sumu_fawtara_tab",
        "sumu_panel_html",
        "sumu_status_section", "sumu_delivery_status", "sumu_tax_report_status", "sumu_transaction_id",
        "sumu_invoice_uuid", "sumu_col_status", "sumu_issue_date", "sumu_issue_time", "sumu_sent_at",
        "sumu_delivered_at", "sumu_tax_reported_at",
        "sumu_error_section", "sumu_last_error",
        "sumu_options_section", "sumu_transaction_type", "sumu_flag_export", "sumu_flag_ecommerce",
        "sumu_flag_prepayment", "sumu_col_options", "sumu_reason_for_issuance", "sumu_correction_note",
        "sumu_section_submissions", "sumu_draft_id", "sumu_send_queued", "sumu_buyer_refused", "sumu_last_sync_at",
        "sumu_col_technical", "sumu_documents_pending", "sumu_documents_error", "sumu_tax_report_type",
        "sumu_tax_report_reason", "sumu_qr_code_tlv", "sumu_stages_section", "sumu_stages", "sumu_last_response",
        "sumu_document_id", "sumu_documents_attempts", "sumu_send_attempts", "sumu_next_attempt_at",
        "sumu_pending_key", "sumu_pending_body", "sumu_remote_updated_at",
    ],
    [
        {"fieldname": "sumu_panel_html", "fieldtype": "HTML", "label": "SUMU panel"},
        _sec("sumu_status_section", "Status", depends_on="eval:doc.docstatus>0"),
        _col("sumu_col_status"),
        _sec("sumu_error_section", "", depends_on="eval:doc.sumu_last_error"),
        _sec("sumu_options_section", "Options"),
        _col("sumu_col_options"),
        _col("sumu_col_technical"),
        _sec("sumu_stages_section", "SUMU processing log", collapsible=1, depends_on="eval:doc.docstatus>0"),
    ],
)
_PANEL_FIELDS = {
    "sumu_status_section", "sumu_error_section",
}
for _f in CUSTOM_FIELDS["Sales Invoice"]:
    if _f["fieldname"] in _PANEL_FIELDS:
        _f["hidden"] = 1  # shown by the Fawtara panel instead; the fields stay for reports and filters
    if _f["fieldname"] == "sumu_options_section":
        _f.update(label="Options", depends_on="eval:!doc.sumu_transaction_id || doc.sumu_delivery_status=='draft'")
    if _f["fieldname"] == "sumu_section_submissions":
        _f.update(label="Technical details", collapsible=1, depends_on="eval:doc.docstatus>0")
    if _f["fieldname"] == "sumu_document_id":
        _f["hidden"] = 1
    if _f["fieldname"] == "sumu_last_error":
        _f["label"] = "Last SUMU message"
    if _f["fieldtype"] in ("Section Break", "Column Break"):
        _f["print_hide"] = 1
