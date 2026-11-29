# -*- coding: utf-8 -*-
"""Sales Invoice -> SUMU create-invoice payload, and the checks that run before a send.

Amounts come from what ERPNext booked (``net_rate`` / ``net_amount``): those already include line
discounts and the share of an invoice-level discount, and exclude VAT when prices are VAT-inclusive.
So the e-invoice always carries the same figures as the books.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import cint, flt, get_system_timezone, get_time, getdate

from erpnext_sumu_einvoice.sumu.mapping import (
    CHARGE_REASON_DEFAULT,
    CHARGE_REASON_FREIGHT,
    CORRECTION_INVOICE_CODES,
    DEFAULT_UNIT_CODE,
    FREIGHT_WORDS,
    ISSUANCE_REASONS,
    ITEM_TYPE_TO_SUMU,
    OMAN_VAT_RE,
    UNIT_CODE_FALLBACKS,
    fallback_tax_category,
)

OMAN_TZ = ZoneInfo("Asia/Muscat")
OMAN_STANDARD_VAT_RATE = 5
TOTALS_TOLERANCE = 0.011
# SUMU issues an invoice only within this many minutes of its issue time (Oman time); later it is kept
# as a draft. B2B and B2G are real time (1 hour), B2C has 24 hours.
LATE_LIMIT_MIN = {"b2b": 60, "b2c": 24 * 60}
NOTE_MAX = 1000
DEFAULT_REMARKS = ("no remarks",)


class SumuCheckError(frappe.ValidationError):
    """Raised by pre-send checks; ``problems`` lists every issue found."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("\n".join(problems))


# --------------------------------------------------------------------------- time


def issue_datetime_oman(doc):
    """ERPNext posting date + time (system time zone) as an aware datetime in Oman time."""
    posting_date = getdate(doc.posting_date)
    posting_time = get_time(doc.posting_time or "00:00:00")
    naive = datetime.combine(posting_date, posting_time).replace(microsecond=0)
    system_tz = ZoneInfo(get_system_timezone() or "Asia/Muscat")
    return naive.replace(tzinfo=system_tz).astimezone(OMAN_TZ)


def now_oman():
    return datetime.now(OMAN_TZ).replace(microsecond=0)


def minutes_since_issue(doc):
    return (now_oman() - issue_datetime_oman(doc)).total_seconds() / 60.0


# --------------------------------------------------------------------------- parties


def clean_vat(value):
    return re.sub(r"\s", "", value or "").upper()


def omani_vat(value):
    vat = clean_vat(value)
    return vat if OMAN_VAT_RE.match(vat) else None


def resolve_transaction_type(doc, customer=None):
    """b2b when the buyer has a VAT number or a Peppol ID, else b2c. A value set by the user wins."""
    chosen = doc.get("sumu_transaction_type")
    if chosen in ("b2b", "b2c"):
        return chosen
    customer = customer or frappe.get_cached_doc("Customer", doc.customer)
    if clean_vat(customer.get("tax_id")) or (customer.get("sumu_peppol_id") or "").strip():
        return "b2b"
    return "b2c"


def transaction_type_flags(doc, tx_type=None):
    flags = list("00000000000000000000")
    if (tx_type or resolve_transaction_type(doc)) == "b2b":
        flags[0] = "1"
    else:
        flags[1] = "1"
    if doc.get("sumu_flag_export"):
        flags[6] = "1"
    if doc.get("sumu_flag_ecommerce"):
        flags[11] = "1"
    if doc.get("sumu_flag_prepayment"):
        flags[14] = "1"
    return "".join(flags)


def _country_code(value):
    if not value:
        return "OM"
    if len(value) == 2:
        return value.upper()
    return (frappe.db.get_value("Country", value, "code") or value).upper()


def address_payload(addr):
    if not addr:
        return {}
    payload = {
        "street": addr.get("address_line1"),
        "address_line_2": addr.get("sumu_address_line_2") or addr.get("address_line2"),
        "address_line_3": addr.get("sumu_address_line_3"),
        "city": addr.get("city"),
        "postal_code": addr.get("pincode"),
        "state": addr.get("state"),
        "country": _country_code(addr.get("country")),
    }
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in payload.items() if v not in (None, "", False)}


def customer_address_doc(doc):
    name = doc.get("customer_address")
    if not name:
        rows = frappe.get_all(
            "Dynamic Link",
            filters={"link_doctype": "Customer", "link_name": doc.customer, "parenttype": "Address"},
            pluck="parent",
        )
        if rows:
            primary = frappe.get_all(
                "Address",
                filters={"name": ["in", rows], "disabled": 0},
                fields=["name"],
                order_by="is_primary_address desc, modified desc",
                limit=1,
            )
            name = primary[0].name if primary else None
    return frappe.get_doc("Address", name) if name else None


def counterparty_from_customer(doc, tx_type=None):
    customer = frappe.get_cached_doc("Customer", doc.customer)
    tx_type = tx_type or resolve_transaction_type(doc, customer)
    vat = omani_vat(customer.get("tax_id"))
    payload = {"name": customer.customer_name, "vat_number": vat}
    addr = customer_address_doc(doc)
    address = address_payload(addr) if addr else {}
    if addr is not None or customer.get("sumu_address_line_2") or customer.get("sumu_address_line_3"):
        if not address.get("address_line_2") and customer.get("sumu_address_line_2"):
            address["address_line_2"] = customer.sumu_address_line_2.strip()
        if not address.get("address_line_3") and customer.get("sumu_address_line_3"):
            address["address_line_3"] = customer.sumu_address_line_3.strip()
    if address:
        payload["address"] = address
    if customer.get("sumu_peppol_id"):
        payload["peppol_id"] = customer.sumu_peppol_id.strip()
    if customer.get("sumu_cr_number"):
        payload["cr_number"] = customer.sumu_cr_number.strip()
        payload["buyer_id_scheme"] = "CR"
    elif customer.get("tax_id") and not vat and tx_type == "b2b":
        payload["cr_number"] = customer.tax_id.strip()
        payload["buyer_id_scheme"] = "TIN"
    if customer.get("email_id"):
        payload["email"] = customer.email_id
    if customer.get("mobile_no"):
        payload["phone"] = customer.mobile_no
    return {k: v for k, v in payload.items() if v not in (None, "", {})}


# --------------------------------------------------------------------------- taxes


def _is_vat_account(account_head):
    return frappe.get_cached_value("Account", account_head, "account_type") == "Tax"


def _parse_item_tax_rate_json(item_tax_rate):
    if not item_tax_rate:
        return {}
    if isinstance(item_tax_rate, dict):
        return item_tax_rate
    return frappe.parse_json(item_tax_rate) or {}


def _vat_rows(doc):
    return [row for row in (doc.get("taxes") or []) if _is_vat_account(row.account_head) and row.charge_type != "Actual"]


def _sumu_tax_meta(account_head):
    return (
        frappe.db.get_value(
            "Account",
            account_head,
            ["sumu_tax_category_code", "sumu_tax_exemption_reason_code", "sumu_tax_exemption_reason_text"],
            as_dict=True,
        )
        or {}
    )


def _line_vat(row, doc):
    """(account, rate) of the single VAT that applies to an item row, or (None, None)."""
    rates = [
        (acc, flt(rate))
        for acc, rate in _parse_item_tax_rate_json(row.get("item_tax_rate")).items()
        if _is_vat_account(acc)
    ]
    if not rates:
        vat_rows = _vat_rows(doc)
        if len(vat_rows) == 1:
            rates = [(vat_rows[0].account_head, flt(vat_rows[0].rate))]
        elif len(vat_rows) > 1:
            raise SumuCheckError(
                [
                    _("The invoice has more than one VAT row ({0}). Use one Oman VAT rate per line.").format(
                        ", ".join(r.account_head for r in vat_rows)
                    )
                ]
            )
    if not rates:
        return None, None
    if len(rates) > 1:
        raise SumuCheckError(
            [_("Line {0} has more than one VAT. Use a single VAT rate per line.").format(row.item_name or row.item_code)]
        )
    return rates[0]


def tax_for_item_row(row, doc):
    """(category, percent, reason_code, reason_text) for one item row."""
    account_head, rate = _line_vat(row, doc)
    if not account_head:
        raise SumuCheckError(
            [
                _(
                    "Line {0} has no VAT. Add the VAT row (Sales Taxes and Charges) or use a VAT account whose "  # nosemgrep
                    "SUMU Tax Category is Z (zero-rated), E (exempt) or O (outside scope)."
                ).format(row.item_name or row.item_code)
            ]
        )
    meta = _sumu_tax_meta(account_head)
    code = meta.get("sumu_tax_category_code") or fallback_tax_category(rate)
    if code == "S" and flt(rate, 2) != OMAN_STANDARD_VAT_RATE:
        raise SumuCheckError(
            [
                _("Line {0} is standard-rated but uses {1}% on {2}. Oman standard VAT is {3}%.").format(
                    row.item_name or row.item_code, rate, account_head, OMAN_STANDARD_VAT_RATE
                )
            ]
        )
    if code in ("Z", "E", "O") and flt(rate):
        raise SumuCheckError(
            [
                _("VAT account {0} charges {1}% but its SUMU Tax Category is {2} (0%). Set the category to S "  # nosemgrep
                  "on the account, or use a 0% account.").format(account_head, rate, code)
            ]
        )
    if code in ("Z", "E") and not meta.get("sumu_tax_exemption_reason_code"):
        raise SumuCheckError(
            [_("VAT account {0} (category {1}) needs a SUMU Exemption / Zero-rating Reason.").format(account_head, code)]
        )
    percent = flt(rate) if code == "S" else 0
    reason_code = meta.get("sumu_tax_exemption_reason_code") if code in ("Z", "E", "O") else None
    reason_text = meta.get("sumu_tax_exemption_reason_text") if code in ("Z", "E", "O") else None
    return code, percent, reason_code, reason_text


# --------------------------------------------------------------------------- lines and charges


def _round3(value):
    return round(flt(value) + 0.0, 3)


def line_payload(row, doc):
    code, percent, reason_code, reason_text = tax_for_item_row(row, doc)
    item = frappe.get_cached_doc("Item", row.item_code) if row.item_code else None
    qty = abs(flt(row.qty)) or 1.0
    net_amount = abs(flt(row.net_amount))
    unit_price = _round3(net_amount / qty)
    uom = row.uom or (item and item.stock_uom) or "Unit"
    unit_code = (item and (item.get("sumu_unit_code") or "").strip()) or UNIT_CODE_FALLBACKS.get(uom, DEFAULT_UNIT_CODE)
    line = {
        "item_name": (row.item_name or row.item_code or "Item")[:255],
        "quantity": qty,
        "unit_code": unit_code,
        "unit_price": unit_price,
        "tax_category_code": code,
        "tax_percent": percent,
    }
    if reason_code:
        line["tax_exemption_reason_code"] = reason_code
    if reason_text:
        line["tax_exemption_reason_text"] = reason_text

    # Show the list price and discount when they reconcile exactly with the net price.
    list_price = abs(flt(row.price_list_rate))
    if (
        list_price
        and not cint(doc.get("is_return"))
        and not any(cint(t.get("included_in_print_rate")) for t in (doc.get("taxes") or []))
        and not flt(doc.get("discount_amount"))
        and _round3(list_price) > unit_price
    ):
        line["gross_price"] = _round3(list_price)
        line["price_discount"] = _round3(_round3(list_price) - unit_price)

    kind = ITEM_TYPE_TO_SUMU.get((item and item.get("sumu_item_type")) or "GS", "G")
    line["item_type"] = kind
    if item:
        hs = (item.get("sumu_hs_code") or item.get("sumu_item_classification_code") or "").strip()
        if hs and kind == "G":
            line["item_classification_code"] = hs
            line["item_classification_scheme_id"] = "HS"
        svc = None
        if item.get("sumu_service_type"):
            svc = frappe.db.get_value("SUMU Service Type", item.sumu_service_type, "code")
        svc = svc or (item.get("sumu_service_type_code") or "").strip() or None
        if kind == "S" and svc:
            line["service_type_code"] = svc
        elif kind == "G":
            line["service_type_code"] = "00000000"
        if item.get("sumu_isic_code"):
            line["industrial_classification_code"] = item.sumu_isic_code.strip()
        if item.get("sumu_country_of_origin"):
            line["country_of_origin"] = frappe.db.get_value("Country", item.sumu_country_of_origin, "code")
    else:
        line["service_type_code"] = "00000000"
    return line


def _charge_reason(account_head):
    code = (frappe.db.get_value("Account", account_head, "sumu_charge_reason_code") or "").strip()
    if code:
        return code
    name = (account_head or "").lower()
    return CHARGE_REASON_FREIGHT if any(w in name for w in FREIGHT_WORDS) else CHARGE_REASON_DEFAULT


def charge_as_line(charge):
    """A document charge sent as a service line (same amount and VAT, so totals don't change)."""
    return {
        "item_name": charge["reason"],
        "quantity": 1.0,
        "unit_code": "C62",
        "unit_price": charge["amount"],
        "tax_category_code": charge["tax_category_code"],
        "tax_percent": charge["tax_percent"],
        "item_type": "S",
        "service_type_code": "00000000",
    }


def charges_payload(doc, lines):
    """'Actual' rows on non-VAT accounts (freight, handling...) as document-level charges."""
    charge_rows = [
        row
        for row in (doc.get("taxes") or [])
        if row.charge_type == "Actual" and not _is_vat_account(row.account_head) and flt(row.tax_amount)
    ]
    if not charge_rows:
        return [], []
    problems = []
    vat_total = abs(sum(flt(r.tax_amount_after_discount_amount or r.tax_amount) for r in _vat_rows(doc)))
    lines_vat = sum(flt(l["quantity"]) * flt(l["unit_price"]) * flt(l["tax_percent"]) / 100.0 for l in lines)
    s_lines = [l for l in lines if l["tax_category_code"] == "S"]
    category = "S" if s_lines else (lines[0]["tax_category_code"] if lines else "O")
    percent = OMAN_STANDARD_VAT_RATE if category == "S" else 0
    charges = []
    for row in charge_rows:
        amount = _round3(abs(flt(row.tax_amount)))
        charges.append(
            {
                "is_charge": True,
                "amount": amount,
                "reason": (row.description or row.account_head or "Charge")[:255],
                "reason_code": _charge_reason(row.account_head),
                "tax_category_code": category,
                "tax_percent": percent,
            }
        )
    if category == "S":
        charges_vat = sum(c["amount"] * percent / 100.0 for c in charges)
        if abs(vat_total - lines_vat) <= TOTALS_TOLERANCE and charges_vat > TOTALS_TOLERANCE:
            problems.append(
                _(
                    "{0} {1} has no VAT on this invoice. On an Oman e-invoice a charge is taxed like the goods "
                    "(5%). Make the VAT row apply to it (e.g. charge type 'On Previous Row Total' after the "
                    "charge row) or add it as an item line."
                ).format(", ".join(r.account_head for r in charge_rows), _round3(sum(c["amount"] for c in charges)))
            )
    return charges, problems


# --------------------------------------------------------------------------- invoice


def invoice_type_code(doc):
    if cint(doc.get("is_return")):
        return "381"
    if cint(doc.get("is_debit_note")):
        return "383"
    if doc.get("sumu_flag_prepayment"):
        return "386"
    return "380"


def _shipping_or_customer_address(doc):
    if doc.get("shipping_address_name"):
        return frappe.db.get_value("Address", doc.shipping_address_name, ["name", "country"], as_dict=True)
    addr = customer_address_doc(doc)
    return {"name": addr.name, "country": addr.country} if addr else None


def delivery_payload(doc, problems):
    if doc.get("sumu_flag_export"):
        partner_address = _shipping_or_customer_address(doc)
        country = _country_code((partner_address or {}).get("country")) if partner_address else None
        if not country or country == "OM":
            problems.append(_("Export invoice: set a shipping or customer address with a country outside Oman."))
            return None
        return {"country": country}
    if doc.get("sumu_flag_ecommerce") or doc.get("shipping_address_name"):
        partner_address = _shipping_or_customer_address(doc)
        if partner_address:
            block = address_payload(frappe.get_doc("Address", partner_address["name"]))
            if block:
                return block
    return None


def payment_payload(doc):
    if cint(doc.get("is_return")) or cint(doc.get("is_debit_note")):
        return None
    means_code = frappe.db.get_value("Company", doc.company, "sumu_payment_means_code") or "30"
    payload = {"means_code": means_code}
    bank = frappe.get_all(
        "Bank Account",
        filters={"company": doc.company, "is_default": 1, "is_company_account": 1},
        fields=["bank_account_no", "iban", "account_name", "bank"],
        limit=1,
    )
    if bank and means_code not in ("10", "48"):
        row = bank[0]
        account_id = re.sub(r"\s", "", row.iban or row.bank_account_no or "")
        if account_id:
            payload["account_id"] = account_id[:50]
        payload["account_name"] = (row.account_name or doc.company or "")[:255]
        if row.bank:
            bic = frappe.db.get_value("Bank", row.bank, "swift_number")
            if bic:
                payload["bic"] = bic[:20]
    if doc.get("po_no"):
        payload["reference"] = doc.po_no[:255]
    return {k: v for k, v in payload.items() if v}


def _note(doc):
    parts = []
    if doc.get("sumu_correction_note"):
        parts.append(str(doc.sumu_correction_note))
    remarks = re.sub(r"<[^>]+>", " ", str(doc.get("remarks") or "")).strip()
    if remarks and remarks.lower() not in DEFAULT_REMARKS:
        parts.append(remarks)
    note = re.sub(r"\s+", " ", " ".join(parts)).strip()
    return note[:NOTE_MAX] or None


def site_id():
    sid = frappe.db.get_default("sumu_site_id")
    if not sid:
        sid = frappe.generate_hash(length=10)
        frappe.db.set_default("sumu_site_id", sid)
    return sid


def idempotency_key(doc, attempt_no=1):
    return f"erpnext-{site_id()}-{doc.name}-{int(attempt_no)}"


def build_sales_invoice_payload(doc, collect_problems=None):
    """Build the create-invoice body. Problems found while building are added to
    ``collect_problems`` (a list) when given, otherwise raised together as SumuCheckError."""
    problems = [] if collect_problems is None else collect_problems
    company = frappe.get_doc("Company", doc.company)
    if not company.get("sumu_taxpayer_id"):
        raise SumuCheckError([_("Company {0} is not linked to a SUMU taxpayer (Onboard or Sync Taxpayer).").format(company.name)])
    customer = frappe.get_cached_doc("Customer", doc.customer)
    tx_type = resolve_transaction_type(doc, customer)
    inv_code = invoice_type_code(doc)
    issue = issue_datetime_oman(doc)

    lines = []
    for row in doc.items:
        try:
            lines.append(line_payload(row, doc))
        except SumuCheckError as exc:
            problems.extend(exc.problems)
    payload = {
        "sender_id": company.sumu_taxpayer_id,
        "invoice_type_code": inv_code,
        "invoice_transaction_type": transaction_type_flags(doc, tx_type),
        "invoice_number": doc.name,
        "issue_date": issue.strftime("%Y-%m-%d"),
        "issue_time": issue.strftime("%H:%M:%S"),
        "invoice_currency_code": doc.currency,
        "buyer": counterparty_from_customer(doc, tx_type),
        "items": lines,
    }
    charges, charge_problems = charges_payload(doc, lines)
    problems.extend(charge_problems)
    if charges:
        if (company.get("sumu_charges_as") or "Item line") == "Item line":
            lines.extend(charge_as_line(c) for c in charges)
        else:
            payload["allowance_charges"] = charges
    if doc.currency != "OMR":
        payload["tax_currency_code"] = "OMR"
        payload["exchange_rate"] = f"{flt(doc.conversion_rate, 7):.7f}"
    if doc.get("due_date") and inv_code not in ("381",):
        payload["payment_due_date"] = str(getdate(doc.due_date))
    if doc.get("po_no"):
        payload["buyer_reference"] = doc.po_no[:255]
    delivery = delivery_payload(doc, problems)
    if delivery:
        payload["delivery"] = delivery
    payment = payment_payload(doc)
    if payment:
        payload["payment"] = payment
    note = _note(doc)
    if note:
        payload["invoice_note"] = note

    if inv_code in CORRECTION_INVOICE_CODES:
        original = doc.get("return_against")
        if not original:
            problems.append(_("A credit or debit note must reference the original invoice (Return Against)."))
        else:
            origin = frappe.db.get_value(
                "Sales Invoice",
                original,
                ["name", "posting_date", "sumu_invoice_uuid", "sumu_issue_date", "sumu_transaction_id", "sumu_draft_id"],
                as_dict=True,
            )
            if not origin or not origin.sumu_invoice_uuid:
                problems.append(
                    _("The original invoice {0} has not been issued through SUMU, so it can't be corrected yet.").format(
                        original
                    )
                )
            else:
                payload["previous_invoice_reference"] = origin.name
                payload["previous_invoice_issue_date"] = str(getdate(origin.sumu_issue_date or origin.posting_date))
                payload["previous_invoice_uuid"] = origin.sumu_invoice_uuid
        reason = doc.get("sumu_reason_for_issuance")
        if reason not in ISSUANCE_REASONS:
            problems.append(
                _("Choose a Reason for Issuance on the Fawtara tab (CAN, QTY, VAL, VAT or OTH).")
            )
        else:
            payload["reason_for_issuance"] = reason

    if collect_problems is None and problems:
        raise SumuCheckError(problems)
    return payload


# --------------------------------------------------------------------------- checks


def _missing_address_parts(address):
    labels = {
        "street": _("street (Address Line 1)"),
        "address_line_2": _("Address Line 2 (Area/District)"),
        "address_line_3": _("Address Line 3 (Wilayat)"),
        "city": _("City"),
        "postal_code": _("Postal Code"),
    }
    return [label for key, label in labels.items() if not (address or {}).get(key)]


def expected_totals(payload):
    net = sum(flt(l["quantity"]) * flt(l["unit_price"]) for l in payload.get("items") or [])
    net += sum(flt(c["amount"]) for c in payload.get("allowance_charges") or [] if c.get("is_charge"))
    vat = sum(flt(l["quantity"]) * flt(l["unit_price"]) * flt(l["tax_percent"]) / 100.0 for l in payload.get("items") or [])
    vat += sum(flt(c["amount"]) * flt(c["tax_percent"]) / 100.0 for c in payload.get("allowance_charges") or [] if c.get("is_charge"))
    return round(net, 3), round(vat, 3)


def books_totals(doc):
    vat = abs(sum(flt(r.tax_amount_after_discount_amount or r.tax_amount) for r in _vat_rows(doc)))
    charges = abs(
        sum(
            flt(r.tax_amount)
            for r in (doc.get("taxes") or [])
            if r.charge_type == "Actual" and not _is_vat_account(r.account_head)
        )
    )
    net = abs(flt(doc.net_total)) + charges
    return round(net, 3), round(vat, 3)


def presend_check(doc):
    """Everything that would make SUMU refuse the invoice, found before any API call.

    Returns ``(problems, payload)``; ``payload`` is None when it could not be built."""
    problems = []
    if doc.docstatus != 1:
        problems.append(_("Submit the Sales Invoice first."))
    if cint(doc.get("is_consolidated")):
        problems.append(_("POS consolidated invoices are not sent to SUMU: send the individual POS invoices instead."))
    company = frappe.get_doc("Company", doc.company)
    if not company.get("sumu_data_consent"):
        problems.append(_("Tick 'Allow sending data to SUMU' on company {0}.").format(company.name))
    customer = frappe.get_cached_doc("Customer", doc.customer)
    tx_type = resolve_transaction_type(doc, customer)

    try:
        payload = build_sales_invoice_payload(doc, collect_problems=problems)
    except SumuCheckError as exc:
        return problems + exc.problems, None

    buyer = payload.get("buyer") or {}
    if tx_type == "b2b":
        if not buyer.get("vat_number") and not buyer.get("peppol_id"):
            problems.append(
                _("Customer {0} has no Oman VAT number (Tax ID) or Peppol ID. A sale to an individual is B2C: "
                  "set Transaction Type to b2c on the Fawtara tab.").format(customer.name)
            )
        missing = _missing_address_parts(buyer.get("address"))
        if missing:
            problems.append(
                _("Customer {0} needs a full billing address for a B2B invoice. Missing: {1}.").format(
                    customer.name, ", ".join(missing)
                )
            )

    for row in doc.items:
        if not row.item_code:
            continue
        item = frappe.get_cached_doc("Item", row.item_code)
        kind = ITEM_TYPE_TO_SUMU.get(item.get("sumu_item_type") or "GS", "G")
        if kind == "G":
            hs = (item.get("sumu_hs_code") or item.get("sumu_item_classification_code") or "").strip()
            if not re.fullmatch(r"\d{12}", hs or ""):
                problems.append(
                    _("Item {0}: set a 12-digit Oman HS Code (SUMU E-Invoicing tab of the item).").format(item.name)
                )
            elif not hs_code_published(hs):
                problems.append(
                    _("Item {0}: HS code {1} is not on Oman's published list. Choose a code from the list "
                      "(SUMU E-Invoicing tab of the item).").format(item.name, hs)
                )
        else:
            svc = item.get("sumu_service_type") or (item.get("sumu_service_type_code") or "").strip()
            if not svc:
                problems.append(_("Item {0}: set the Oman Service Type (SUMU E-Invoicing tab).").format(item.name))

    if not problems:
        sent_net, sent_vat = expected_totals(payload)
        book_net, book_vat = books_totals(doc)
        if abs(sent_net - book_net) > TOTALS_TOLERANCE or abs(sent_vat - book_vat) > TOTALS_TOLERANCE:
            problems.append(
                _("The e-invoice totals would differ from the books (net {0} vs {1}, VAT {2} vs {3}). "
                  "Check discounts and charges on this invoice.").format(sent_net, book_net, sent_vat, book_vat)
            )
    # keep order, drop duplicates
    seen = set()
    return [p for p in problems if not (p in seen or seen.add(p))], payload


def hs_code_published(code):
    """True when the code is on SUMU's published Oman HS list. If the list hasn't been downloaded yet
    (Sync HS Codes), SUMU's own validation decides, so the code is accepted here."""
    if not frappe.db.count("SUMU HS Code"):
        return True
    return bool(frappe.db.exists("SUMU HS Code", {"code": code, "is_active": 1}))


def late_problem(doc, tx_type=None):
    """A message when the invoice's issue time is already past SUMU's submission window, else None.
    Such an invoice would only be kept as a draft at SUMU."""
    tx_type = tx_type or resolve_transaction_type(doc)
    limit = LATE_LIMIT_MIN.get(tx_type, 60)
    minutes = minutes_since_issue(doc)
    if minutes <= limit:
        return None
    hours = minutes / 60.0
    age = _("{0} hours").format(round(hours, 1)) if hours >= 1.5 else _("{0} minutes").format(int(minutes))
    window = _("1 hour") if tx_type == "b2b" else _("24 hours")
    return _(
        "The posting date and time are {0} ago, past SUMU's {1} limit for {2} invoices, so SUMU would keep it "
        "as a draft. Untick Edit Posting Date and Time (or set the current time) and save."
    ).format(age, window, tx_type.upper())


def invoice_warnings(doc):
    """Things that don't stop the e-invoice but that the user should know before submitting."""
    warnings = []
    if not doc.get("customer"):
        return warnings
    customer = frappe.get_cached_doc("Customer", doc.customer)
    if resolve_transaction_type(doc, customer) == "b2c" and customer.get("customer_type") == "Company":
        warnings.append(
            _("Customer {0} is a company but has no VAT number, so this goes as a B2C simplified invoice. "
              "If the customer is VAT-registered, add its VAT number (Tax ID) first.").format(customer.name)
        )
    return warnings


def presend_problems(doc):
    return presend_check(doc)[0]


def assert_ready(doc):
    """Return the payload, or raise SumuCheckError listing every problem."""
    problems, payload = presend_check(doc)
    if problems:
        raise SumuCheckError(problems)
    return payload


def now_oman_time():
    """Kept for backwards compatibility with old callers."""
    return now_oman().strftime("%H:%M:%S")
