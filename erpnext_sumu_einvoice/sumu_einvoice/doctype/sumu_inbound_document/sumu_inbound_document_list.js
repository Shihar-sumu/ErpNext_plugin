frappe.listview_settings["SUMU Inbound Document"] = {
    add_fields: ["purchase_invoice", "has_xml", "error_message", "files_error", "company", "status"],
    get_indicator(doc) {
        if (doc.purchase_invoice) return [__("Bill created"), "green", "purchase_invoice,is,set"];
        if (doc.status === "error" || doc.error_message || !doc.company) return [__("Needs attention"), "red", "status,=,error"];
        if (doc.has_xml) return [__("Files ready"), "blue", "has_xml,=,1"];
        return [__("New"), "gray", "has_xml,=,0"];
    },
};
