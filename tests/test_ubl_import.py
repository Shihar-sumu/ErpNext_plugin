# -*- coding: utf-8 -*-
from pathlib import Path

from erpnext_sumu_einvoice.utils.ubl_import import parse_ubl

FIXTURE = Path(__file__).parent / "data" / "pint_om_invoice.xml"


def test_parse_pint_om_invoice():
    parsed = parse_ubl(FIXTURE.read_bytes())
    assert parsed["invoice_number"] == "SUP-2026-0042"
    assert parsed["supplier_vat"] == "OM1100000001"
    assert parsed["is_pint_om"]
    assert len(parsed["lines"]) == 1
    assert parsed["lines"][0]["qty"] == 2.0
    assert parsed["lines"][0]["rate"] == 5.0