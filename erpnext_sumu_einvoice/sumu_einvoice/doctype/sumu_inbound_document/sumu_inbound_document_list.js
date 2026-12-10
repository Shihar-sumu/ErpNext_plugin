frappe.listview_settings["SUMU Inbound Document"] = {
    add_fields: ["purchase_invoice", "has_xml", "error_message", "files_error", "company", "status"],
    get_indicator(doc) {
        if (doc.purchase_invoice) return [__("Bill created"), "green", "purchase_invoice,is,set"];
        if (doc.status === "error" || doc.error_message || !doc.company) return [__("Needs attention"), "red", "status,=,error"];
        if (doc.has_xml) return [__("Files ready"), "blue", "has_xml,=,1"];
        return [__("New"), "gray", "has_xml,=,0"];
    },
    // Received documents only come from SUMU, so the list syncs instead of offering "new".
    // The list hides its primary slot for a type nobody creates, so this is a custom button.
    onload(listview) {
        if (listview.sumu_sync_button) return;
        listview.sumu_sync_button = listview.page.add_button(__("Sync from SUMU"), () => sync_from_sumu(listview), {
            btn_class: "btn-primary",
            icon: "refresh",
        });
    },
};

function sync_from_sumu(listview) {
    frappe.call({
        method: "erpnext_sumu_einvoice.utils.inbound_sync.sync_inbound",
        freeze: true,
        freeze_message: __("Checking SUMU for new documents…"),
        callback(r) {
            const res = r.message || {};
            if ((res.failed || []).length) {
                frappe.msgprint({
                    title: __("SUMU"),
                    indicator: "orange",
                    message: __("Some companies could not be checked:") + "<br>" + res.failed.map(frappe.utils.escape_html).join("<br>"),
                });
            }
            frappe.show_alert({
                message: res.new
                    ? __("{0} new document(s) received from SUMU.", [res.new])
                    : __("No new documents from SUMU."),
                indicator: res.new ? "green" : "blue",
            });
            listview.refresh();
        },
    });
}
