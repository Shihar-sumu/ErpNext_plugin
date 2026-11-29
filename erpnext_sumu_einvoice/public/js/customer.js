
function sumu_pills(frm, pills) {
    frm.$wrapper.find(".sumu-pills").remove();
    if (!pills || !pills.length) return;
    const esc = frappe.utils.escape_html;
    const html = `<div class="sumu-pills" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0 2px;padding:0 var(--padding-md,15px)">
        <span style="font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--text-muted)">${__("SUMU")}</span>
        ${pills.map((p) => `<span class="indicator-pill ${p.colour}"><span>${esc(p.label)}</span></span>`).join("")}</div>`;
    frm.$wrapper.find(".form-layout").first().before(html);
}
frappe.ui.form.on("Customer", {
    refresh(frm) {
        frm._sumu_saved_tax_id = frm.doc.tax_id || "";
        if (frm.is_new()) return;
        frappe.call({
            method: "erpnext_sumu_einvoice.utils.ui.customer_status",
            args: { customer: frm.doc.name },
            callback(r) {
                sumu_pills(frm, r.message || []);
            },
        });
        frm.add_custom_button(__("Check Peppol Registration"), () => {
            if (frm.is_dirty()) {
                frappe.msgprint(__("Save the customer first."));
                return;
            }
            frappe.call({
                method: "erpnext_sumu_einvoice.utils.customer.check_peppol_participant",
                args: { customer: frm.doc.name },
                freeze: true,
                freeze_message: __("Looking up the customer on Peppol…"),
                callback(r) {
                    const res = r.message || {};
                    frappe.msgprint({ title: __("Peppol"), message: res.message, indicator: res.indicator || "blue" });
                    frm.reload_doc();
                },
            });
        }, __("SUMU"));
    },
    tax_id(frm) {
        // Follow the VAT number unless the Peppol ID was typed by hand (i.e. isn't the old VAT-based one).
        const old_vat = (frm._sumu_saved_tax_id || "").replace(/\s/g, "").toUpperCase();
        const current = (frm.doc.sumu_peppol_id || "").trim();
        if (current && current !== "0248:" + old_vat) return;
        frappe.call({
            method: "erpnext_sumu_einvoice.utils.customer.derive_peppol_id_for_ui",
            args: { tax_id: frm.doc.tax_id || "" },
            callback(r) {
                frm.set_value("sumu_peppol_id", r.message || "");
            },
        });
    },
});
