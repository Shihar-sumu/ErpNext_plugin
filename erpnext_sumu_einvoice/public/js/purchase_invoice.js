// Purchase Invoice created from a SUMU supplier e-invoice: show where it came from.
frappe.ui.form.on("Purchase Invoice", {
    refresh(frm) {
        frm.$wrapper.find(".sumu-pi").remove();
        if (!frm.doc.sumu_inbound_document) return;
        const esc = frappe.utils.escape_html;
        const html = $(`<div class="sumu-pi" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:10px 0 2px;padding:0 var(--padding-md,15px);font-size:13px">
            <span class="indicator-pill blue"><span>${__("From SUMU e-invoice")}</span></span>
            <span>${esc(frm.doc.bill_no || "")} · ${esc(frm.doc.supplier_name || frm.doc.supplier || "")}</span>
            <a class="sumu-pi-open">${__("View original")}</a></div>`);
        frm.$wrapper.find(".form-layout").first().before(html);
        html.find(".sumu-pi-open").on("click", () => frappe.set_route("Form", "SUMU Inbound Document", frm.doc.sumu_inbound_document));
    },
});
