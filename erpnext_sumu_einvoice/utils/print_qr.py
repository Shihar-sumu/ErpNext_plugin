# -*- coding: utf-8 -*-
"""The Fawtara QR code for ERPNext print formats.

SUMU puts the QR only in its own PDF (the API doesn't return the QR text), so the QR image is taken
from the SUMU PDF attached to the invoice. Use it in any Sales Invoice print format:

    {{ sumu_fawtara_qr(doc) }}

It prints nothing until the invoice has been issued and SUMU's PDF has been downloaded.
"""
import base64
import io

import frappe
from markupsafe import Markup

CACHE_SECONDS = 7 * 24 * 3600


def _sumu_pdf(invoice_name):
    rows = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": "Sales Invoice",
            "attached_to_name": invoice_name,
            "file_name": ["like", "SUMU-invoice-%.pdf"],
        },
        fields=["name"],
        order_by="creation desc",
        limit=1,
    )
    return rows[0].name if rows else None


def qr_png_base64(invoice_name):
    """Base64 PNG of the QR in the attached SUMU PDF, or None."""
    file_name = _sumu_pdf(invoice_name)
    if not file_name:
        return None
    cache_key = f"sumu_qr_png:{file_name}"
    cached = frappe.cache.get_value(cache_key)
    if cached:
        return cached
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(frappe.get_doc("File", file_name).get_content()))
        best = None
        for page in reader.pages:
            for image in page.images:
                img = image.image
                w, h = img.size
                # the QR is the square image; take the largest square one
                if w == h and w >= 64 and (best is None or w > best.size[0]):
                    best = img
        if best is None:
            return None
        buf = io.BytesIO()
        best.convert("RGB").save(buf, format="PNG")
        data = base64.b64encode(buf.getvalue()).decode()
    except Exception:
        frappe.log_error(title=f"SUMU QR for print: {invoice_name}")
        return None
    frappe.cache.set_value(cache_key, data, expires_in_sec=CACHE_SECONDS)
    return data


def sumu_fawtara_qr(doc, size=110):
    """Jinja: an <img> of the Fawtara QR for this invoice, or an empty string."""
    name = doc.get("name") if hasattr(doc, "get") else doc
    if not name:
        return ""
    data = qr_png_base64(name)
    if not data:
        return ""
    return Markup(
        f'<img src="data:image/png;base64,{data}" alt="Fawtara QR" '
        f'style="width:{int(size)}px;height:{int(size)}px;image-rendering:pixelated">'
    )
