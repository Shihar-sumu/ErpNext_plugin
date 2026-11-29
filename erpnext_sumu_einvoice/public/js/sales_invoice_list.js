// SUMU column in the Sales Invoice list (keeps ERPNext's own payment indicator).
(function () {
    const settings = (frappe.listview_settings["Sales Invoice"] = frappe.listview_settings["Sales Invoice"] || {});
    settings.add_fields = (settings.add_fields || []).concat(["sumu_delivery_status", "sumu_tax_report_status", "sumu_transaction_id", "sumu_last_error"]);
    const colours = { delivered: "green", skipped: "green", queued: "blue", sent: "blue", draft: "orange", failed: "red", rejected: "red", not_sent: "gray" };
    settings.formatters = Object.assign(settings.formatters || {}, {
        sumu_delivery_status(value, df, doc) {
            if (!doc || doc.docstatus !== 1) return "";
            let v = value || "not_sent";
            let colour = colours[v] || "gray";
            let label = __(v.replace(/_/g, " "));
            if (["rejected", "failed", "disregarded"].includes(doc.sumu_tax_report_status) && doc.sumu_transaction_id) {
                colour = "red";
                label = __("tax {0}", [__(doc.sumu_tax_report_status)]);
            } else if (v === "not_sent" && doc.sumu_last_error) {
                colour = "red";
                label = __("needs attention");
            } else if (doc.sumu_tax_report_status === "acknowledged") {
                label += " · " + __("reported");
            }
            return `<span class="indicator-pill ${colour} filterable" data-filter="sumu_delivery_status,=,${v}"><span>${label}</span></span>`;
        },
    });
})();
