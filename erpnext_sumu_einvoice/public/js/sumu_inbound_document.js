// SUMU supplier e-invoice: one panel with status, supplier, amounts, files and the next step.
(function () {
    function css() {
        if (document.getElementById("sumu-inbound-css")) return;
        const el = document.createElement("style");
        el.id = "sumu-inbound-css";
        el.textContent = `
        .sumu-ib{border:1px solid var(--border-color);border-radius:12px;padding:18px 20px;background:var(--card-bg);margin-bottom:8px}
        .sumu-ib.red{border-color:var(--red-200,#fecaca);background:var(--red-50,#fef2f2)}
        .sumu-ib .brand{font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--text-muted)}
        .sumu-ib .hd{display:flex;align-items:center;gap:10px;margin-top:6px}
        .sumu-ib .dot{width:10px;height:10px;border-radius:50%;flex:none}
        .sumu-ib .dot.green{background:var(--green-500,#16a34a)} .sumu-ib .dot.blue{background:var(--blue-500,#2563eb)}
        .sumu-ib .dot.red{background:var(--red-500,#dc2626)} .sumu-ib .dot.gray{background:var(--gray-400,#9ca3af)}
        .sumu-ib .title{font-weight:600;font-size:14px;flex:1}
        .sumu-ib .steps{display:flex;align-items:center;margin:16px 2px 4px}
        .sumu-ib .st{display:flex;flex-direction:column;align-items:center;gap:4px;font-size:12px;color:var(--text-muted);min-width:90px}
        .sumu-ib .st .c{width:22px;height:22px;border-radius:50%;border:2px solid var(--gray-300,#d1d5db);display:flex;align-items:center;justify-content:center;font-size:12px}
        .sumu-ib .st.done{color:var(--text-color)} .sumu-ib .st.done .c{background:var(--green-500,#16a34a);border-color:var(--green-500,#16a34a);color:#fff}
        .sumu-ib .st .when{font-size:11px;color:var(--text-muted)}
        .sumu-ib .ln{flex:1;height:2px;background:var(--gray-300,#d1d5db);margin:0 4px 18px} .sumu-ib .ln.done{background:var(--green-500,#16a34a)}
        .sumu-ib .grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 28px;margin-top:14px}
        .sumu-ib .k{font-size:11.5px;color:var(--text-muted);margin-bottom:2px} .sumu-ib .v{font-size:13.5px}
        .sumu-ib .amt{font-size:15px;font-weight:600}
        .sumu-ib .msg{font-size:12.5px;color:var(--text-muted);margin-top:10px;white-space:pre-wrap}
        .sumu-ib .foot{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
        @media (max-width:768px){.sumu-ib .grid{grid-template-columns:1fr}}`;
        document.head.appendChild(el);
    }

    function call(frm, method, freeze_message, after) {
        frappe.call({
            method: "erpnext_sumu_einvoice.utils.inbound." + method,
            args: { name: frm.doc.name },
            freeze: true,
            freeze_message,
            callback: (r) => (after ? after(r) : frm.reload_doc()),
            error: () => frm.reload_doc(),
        });
    }

    function money(v, cur) {
        return v || v === 0 ? format_currency(v, cur) : "";
    }

    function render(frm, p) {
        const $w = frm.fields_dict.panel_html.$wrapper.empty();
        if (!p) return;
        css();
        const esc = frappe.utils.escape_html;
        let h = `<div class="sumu-ib ${p.colour === "red" ? "red" : ""}"><div class="brand">${__("Supplier e-invoice")}</div>
            <div class="hd"><span class="dot ${p.colour}"></span><span class="title">${esc(p.title)}</span><span class="act"></span></div><div class="steps">`;
        p.steps.forEach((s, i) => {
            if (i) h += `<div class="ln ${p.steps[i - 1].done && s.done ? "done" : ""}"></div>`;
            h += `<div class="st ${s.done ? "done" : ""}"><div class="c">${s.done ? "✓" : ""}</div><div>${esc(s.label)}</div>${s.at ? `<div class="when">${esc(s.at)}</div>` : ""}</div>`;
        });
        h += `</div>`;
        if (p.error) h += `<div class="msg">${esc(p.error)}</div>`;
        const supplier = [p.supplier_name, p.supplier_vat].filter(Boolean).map(esc).join(" · ");
        const amounts = p.total
            ? `<span class="amt">${money(p.total, p.currency)}</span>` + (p.net ? `<div class="k" style="margin-top:2px">${__("Net")} ${money(p.net, p.currency)} + ${__("VAT")} ${money(p.vat, p.currency)}</div>` : "")
            : "";
        h += `<div class="grid">
            <div><div class="k">${__("Supplier")}</div><div class="v">${supplier || "-"}${p.supplier ? ` · <a class="open-sup">${__("Open supplier")}</a>` : ""}</div></div>
            <div><div class="k">${__("Invoice")}</div><div class="v">${esc([p.invoice, p.type, p.issue_date].filter(Boolean).join(" · "))}</div></div>
            <div><div class="k">${__("Amount")}</div><div class="v">${amounts || "-"}</div></div>
            <div><div class="k">${__("Purchase Invoice")}</div><div class="v">${p.purchase_invoice ? `<a class="open-pi">${esc(p.purchase_invoice.name)}</a> · ${p.purchase_invoice.docstatus === 1 ? __("submitted") : __("draft")}` : __("not created yet")}</div></div>
        </div><div class="foot">`;
        [["pdf", __("PDF")], ["xml", __("Invoice XML")], ["tdd", __("Tax Data Document")]].forEach(([k, l]) => {
            if (p.files[k]) h += `<button class="btn btn-xs btn-default" data-f="${k}">${l}</button>`;
        });
        h += `</div></div>`;
        $w.html(h);
        const acts = {
            fetch: [__("Fetch from SUMU"), () => call(frm, "fetch_inbound_files", __("Downloading the documents…"))],
            create: [__("Create Purchase Invoice"), () => call(frm, "create_purchase_invoice", __("Creating a draft Purchase Invoice…"), (r) => {
                if (r.message) frappe.set_route("Form", "Purchase Invoice", r.message);
                else frm.reload_doc();
            })],
            open_pi: [__("Open Purchase Invoice"), () => frappe.set_route("Form", "Purchase Invoice", p.purchase_invoice.name)],
        };
        const a = acts[p.action];
        if (a) $(`<button class="btn btn-sm btn-primary">${a[0]}</button>`).on("click", a[1]).appendTo($w.find(".act"));
        $w.find("button[data-f]").on("click", (e) => window.open(p.files[$(e.currentTarget).data("f")], "_blank"));
        $w.find(".open-pi").on("click", () => frappe.set_route("Form", "Purchase Invoice", p.purchase_invoice.name));
        $w.find(".open-sup").on("click", () => frappe.set_route("Form", "Supplier", p.supplier));
    }

    frappe.ui.form.on("SUMU Inbound Document", {
        refresh(frm) {
            frm.disable_save();
            if (frm.is_new()) return;
            frm.add_custom_button(__("Fetch from SUMU again"), () => call(frm, "fetch_inbound_files", __("Downloading the documents…")));
            frappe.call({ method: "erpnext_sumu_einvoice.utils.ui.inbound_panel", args: { name: frm.doc.name } }).then((r) => render(frm, r.message));
        },
        company(frm) {
            if (frm.doc.company) frm.save();
        },
    });
})();
