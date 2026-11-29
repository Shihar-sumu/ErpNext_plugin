// SUMU setup on the Company form: a checklist card with one action per step.
(function () {
    function inject_css() {
        if (document.getElementById("sumu-setup-css")) return;
        const el = document.createElement("style");
        el.id = "sumu-setup-css";
        el.textContent = `
        .sumu-setup{border:1px solid var(--border-color);border-radius:12px;padding:14px 16px;margin:12px 0 4px;background:var(--card-bg)}
        .sumu-setup .hd{display:flex;align-items:center;gap:10px}
        .sumu-setup .brand{font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--text-muted);flex:1}
        .sumu-setup .count{font-size:12px;color:var(--text-muted)}
        .sumu-setup .bar{height:6px;border-radius:3px;background:var(--gray-200,#e5e7eb);margin:8px 0 6px;overflow:hidden}
        .sumu-setup .bar i{display:block;height:100%;background:var(--green-500,#16a34a)}
        .sumu-setup ul{list-style:none;padding:0;margin:0}
        .sumu-setup li{display:flex;align-items:center;gap:10px;padding:8px 0;border-top:1px solid var(--border-color);font-size:13px}
        .sumu-setup li:first-child{border-top:none}
        .sumu-setup .ic{width:20px;height:20px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:11px;flex:none;color:#fff}
        .sumu-setup .ic.ok{background:var(--green-500,#16a34a)} .sumu-setup .ic.no{background:var(--gray-300,#d1d5db);color:var(--text-color)}
        .sumu-setup .lb{font-weight:500;width:210px;flex:none}
        .sumu-setup .dt{flex:1;color:var(--text-muted);font-size:12.5px}`;
        document.head.appendChild(el);
    }

    function call(frm, method, args, freeze_message) {
        if (frm.is_dirty()) {
            frappe.msgprint(__("Save the company first: SUMU actions use the saved values."));
            return;
        }
        frappe.call({
            method: "erpnext_sumu_einvoice.utils.company." + method,
            args: Object.assign({ company: frm.doc.name }, args || {}),
            freeze: true,
            freeze_message: freeze_message || __("Talking to SUMU…"),
            callback: () => frm.reload_doc(),
            error: () => frm.reload_doc(),
        });
    }

    function open_peppol_dialog(frm) {
        const live = (frm.doc.sumu_peppol_capabilities || "").split(",").filter(Boolean);
        const caps = [
            ["billing_invoice", __("Billing invoice")],
            ["billing_credit_note", __("Billing credit note")],
            ["selfbilling_invoice", __("Self-billing invoice")],
            ["selfbilling_credit_note", __("Self-billing credit note")],
        ];
        const d = new frappe.ui.Dialog({
            title: __("Register on Peppol"),
            fields: [{ fieldtype: "HTML", options: `<p class="text-muted">${__("Choose what this company receives. Billing invoice and credit note are normal sales.")}</p>` }]
                .concat(caps.map(([key, label]) => ({
                    fieldname: key, fieldtype: "Check", label,
                    default: live.length ? (live.includes(key) ? 1 : 0) : (["billing_invoice", "billing_credit_note"].includes(key) ? 1 : 0),
                }))),
            primary_action_label: __("Register"),
            primary_action(values) {
                d.hide();
                call(frm, "sumu_register_peppol", { capabilities: caps.map(([k]) => k).filter((k) => values[k]) }, __("Publishing on Peppol…"));
            },
        });
        d.show();
    }

    function run_action(frm, action) {
        if (action === "register_peppol") return open_peppol_dialog(frm);
        const msgs = {
            sumu_test_connection: __("Checking the API key…"),
            sumu_sync_taxpayer: __("Reading the taxpayer from SUMU…"),
            sumu_onboard_taxpayer: __("Creating the taxpayer in SUMU…"),
            sumu_create_vat_templates: __("Creating VAT templates…"),
            sumu_sync_hs_codes: __("Starting…"),
            sumu_sync_service_types: __("Downloading service types…"),
        };
        call(frm, action, {}, msgs[action]);
    }

    function render(frm, data) {
        frm.$wrapper.find(".sumu-setup").remove();
        if (!data || !data.steps) return;
        inject_css();
        const esc = frappe.utils.escape_html;
        const pct = Math.round((100 * data.done) / data.total);
        let html = `<div class="sumu-setup"><div class="hd"><span class="brand">${__("SUMU e-invoicing setup")}</span>
            <span class="count">${__("{0} of {1} done", [data.done, data.total])}</span></div>
            <div class="bar"><i style="width:${pct}%"></i></div><ul>`;
        data.steps.forEach((s, i) => {
            const btns = [];
            if (s.action) btns.push(`<button class="btn btn-xs ${s.ok ? "btn-default" : "btn-primary"}" data-a="${s.action}">${esc(s.action_label)}</button>`);
            if (s.action2) btns.push(`<button class="btn btn-xs btn-default" data-a="${s.action2}">${esc(s.action2_label)}</button>`);
            if (s.route) btns.push(`<button class="btn btn-xs btn-primary" data-r="${i}">${esc(s.action_label)}</button>`);
            html += `<li><span class="ic ${s.ok ? "ok" : "no"}">${s.ok ? "✓" : i + 1}</span>
                <span class="lb">${esc(s.label)}</span><span class="dt">${esc(s.detail || "")}</span>${btns.join(" ")}</li>`;
        });
        html += `</ul></div>`;
        const $c = $(html);
        frm.$wrapper.find(".form-layout").first().before($c);
        $c.find("button[data-a]").on("click", (e) => run_action(frm, $(e.currentTarget).data("a")));
        $c.find("button[data-r]").on("click", (e) => frappe.set_route(...data.steps[$(e.currentTarget).data("r")].route));
    }

    const ADMIN_ROLES = ["System Manager", "Accounts Manager", "SUMU Manager"];

    frappe.ui.form.on("Company", {
        refresh(frm) {
            frm.$wrapper.find(".sumu-setup").remove();
            // SUMU setup is for admins only: other users get no checklist, no menu and no error popup
            if (frm.is_new() || !frappe.user.has_role(ADMIN_ROLES)) return;
            const g = __("SUMU");
            if (frm.doc.sumu_api_key || frm.doc.sumu_data_consent || frm.doc.sumu_taxpayer_id) {
                frappe.call({
                    method: "erpnext_sumu_einvoice.utils.ui.company_checklist",
                    args: { company: frm.doc.name },
                    callback: (r) => render(frm, r.message),
                });
            }
            frm.add_custom_button(__("Test Connection"), () => run_action(frm, "sumu_test_connection"), g);
            if (frm.doc.sumu_taxpayer_id) {
                frm.add_custom_button(__("Change Peppol Registration"), () => open_peppol_dialog(frm), g);
                frm.add_custom_button(__("Check SUMU Now"), () => call(frm, "sumu_poll_changes", {}, __("Reading changes from SUMU…")), g);
                frm.add_custom_button(__("Register Webhook"), () => call(frm, "sumu_register_webhook", {}, __("Registering the webhook…")), g);
                frm.add_custom_button(__("Update Code Lists"), () => {
                    call(frm, "sumu_sync_service_types", {}, __("Downloading service types…"));
                    frappe.call({ method: "erpnext_sumu_einvoice.utils.company.sumu_sync_hs_codes", args: { company: frm.doc.name } });
                }, g);
                if (frm.doc.sumu_peppol_status === "registered") {
                    frm.add_custom_button(__("Offboard from Peppol"), () => {
                        frappe.confirm(
                            __("Remove {0} from Peppol? It will stop receiving e-invoices from other companies.", [frm.doc.name]),
                            () => call(frm, "sumu_offboard_peppol", {}, __("Removing from Peppol…")),
                        );
                    }, g);
                }
            }
        },
    });
})();
