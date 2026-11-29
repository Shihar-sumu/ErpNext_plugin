
function sumu_pills(frm, pills) {
    frm.$wrapper.find(".sumu-pills").remove();
    if (!pills || !pills.length) return;
    const esc = frappe.utils.escape_html;
    const html = `<div class="sumu-pills" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0 2px;padding:0 var(--padding-md,15px)">
        <span style="font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--text-muted)">${__("SUMU")}</span>
        ${pills.map((p) => `<span class="indicator-pill ${p.colour}"><span>${esc(p.label)}</span></span>`).join("")}</div>`;
    frm.$wrapper.find(".form-layout").first().before(html);
}
frappe.ui.form.on("Item", {
    setup(frm) {
        frm.set_query("sumu_hs_code", () => ({ filters: { is_active: 1 } }));
        frm.set_query("sumu_service_type", () => ({ filters: { is_active: 1 } }));
    },
    refresh(frm) {
        const is_svc = frm.doc.sumu_item_type === "SV";
        frm.toggle_display(["sumu_service_type"], is_svc);
        frm.toggle_display(["sumu_hs_code", "sumu_item_classification_code"], !is_svc);
        frm.toggle_display("sumu_service_type_code", false);
        frm.$wrapper.find(".sumu-pills").remove();
        if (frm.is_new() || !frm.doc.is_sales_item) return;
        const hs = (frm.doc.sumu_hs_code || frm.doc.sumu_item_classification_code || "").trim();
        if (is_svc) {
            sumu_pills(frm, [frm.doc.sumu_service_type
                ? { label: __("Service type {0} ✓", [frm.doc.sumu_service_type]), colour: "green" }
                : { label: __("Service type missing"), colour: "red" }]);
        } else if (!/^\d{12}$/.test(hs)) {
            sumu_pills(frm, [{ label: hs ? __("HS code {0} is not 12 digits", [hs]) : __("HS code missing"), colour: "red" }]);
        } else {
            frappe.call({
                method: "erpnext_sumu_einvoice.utils.item.hs_code_status",
                args: { code: hs },
                callback(r) {
                    const ok = r.message && r.message.published;
                    sumu_pills(frm, [ok
                        ? { label: __("HS code {0} ✓", [hs]), colour: "green" }
                        : { label: __("HS code {0} is not on Oman's published list", [hs]), colour: "red" }]);
                },
            });
        }
    },
    sumu_item_type(frm) {
        frm.trigger("refresh");
    },
    sumu_hs_code(frm) {
        if (frm.doc.sumu_hs_code) frm.set_value("sumu_item_classification_code", frm.doc.sumu_hs_code);
    },
});
