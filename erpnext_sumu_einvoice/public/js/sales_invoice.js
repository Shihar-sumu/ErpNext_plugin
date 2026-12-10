// SUMU e-invoicing on the Sales Invoice form: one status card, one main action.
(function () {
    const GROUP = __("SUMU");

    function inject_css() {
        if (document.getElementById("sumu-card-css")) return;
        const css = `
        .sumu-card{border:1px solid var(--border-color);border-radius:12px;padding:14px 16px;margin:12px 0 4px;background:var(--card-bg);}
        .sumu-card .sumu-head,.sumu-panel .sumu-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
        .sumu-card .sumu-brand,.sumu-panel .sumu-brand{font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--text-muted)}
        .sumu-card .sumu-title,.sumu-panel .sumu-title{font-weight:600;font-size:14px;color:var(--text-color);flex:1;min-width:200px}
        .sumu-card .sumu-dot,.sumu-panel .sumu-dot{width:10px;height:10px;border-radius:50%;display:inline-block;flex:none}
        .sumu-dot.green{background:var(--green-500,#16a34a)} .sumu-dot.blue{background:var(--blue-500,#2563eb)}
        .sumu-dot.orange{background:var(--orange-500,#ea580c)} .sumu-dot.red{background:var(--red-500,#dc2626)} .sumu-dot.gray{background:var(--gray-400,#9ca3af)}
        .sumu-card.red{border-color:var(--red-200,#fecaca);background:var(--red-50,#fef2f2)}
        .sumu-card.orange{border-color:var(--orange-200,#fed7aa);background:var(--orange-50,#fff7ed)}
        .sumu-steps{display:flex;align-items:center;margin:14px 2px 6px}
        .sumu-step{display:flex;flex-direction:column;align-items:center;gap:4px;font-size:12px;color:var(--text-muted);min-width:70px}
        .sumu-step .c{width:22px;height:22px;border-radius:50%;border:2px solid var(--gray-300,#d1d5db);display:flex;align-items:center;justify-content:center;font-size:12px;background:var(--card-bg)}
        .sumu-step.done .c{background:var(--green-500,#16a34a);border-color:var(--green-500,#16a34a);color:#fff}
        .sumu-step.failed .c{background:var(--red-500,#dc2626);border-color:var(--red-500,#dc2626);color:#fff}
        .sumu-step.done{color:var(--text-color)}
        .sumu-line{flex:1;height:2px;background:var(--gray-300,#d1d5db);margin:0 4px 18px}
        .sumu-line.done{background:var(--green-500,#16a34a)}
        .sumu-meta{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--text-muted);margin-top:6px}
        .sumu-meta a{font-weight:500;cursor:pointer}
        .sumu-problems{list-style:none;padding:0;margin:10px 0 0}
        .sumu-problems li{display:flex;gap:10px;align-items:flex-start;padding:7px 0;border-top:1px solid var(--border-color);font-size:13px}
        .sumu-problems li:first-child{border-top:none}
        .sumu-problems .x{color:var(--red-500,#dc2626);font-weight:700;flex:none}
        .sumu-problems .t{flex:1}
        .sumu-msg{font-size:12.5px;color:var(--text-muted);margin-top:8px;white-space:pre-wrap}
        .sumu-panel{border:1px solid var(--border-color);border-radius:12px;padding:18px 20px;background:var(--card-bg);margin-bottom:8px}
        .sumu-panel .sumu-step .when{font-size:11px;color:var(--text-muted)}
        .sumu-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 28px;margin-top:16px}
        .sumu-kv .k{font-size:11.5px;color:var(--text-muted);margin-bottom:2px}
        .sumu-kv .v{font-size:13.5px;color:var(--text-color);display:flex;align-items:center;gap:6px;word-break:break-all}
        .sumu-copy{cursor:pointer;color:var(--text-muted);font-size:12px}
        .sumu-tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:14px}
        .sumu-files{display:flex;gap:8px;flex-wrap:wrap}
        @media (max-width:768px){.sumu-grid{grid-template-columns:1fr}}`;
        const el = document.createElement("style");
        el.id = "sumu-card-css";
        el.textContent = css;
        document.head.appendChild(el);
    }

    function call(frm, method, freeze_message, title) {
        if (frm.is_dirty()) {
            frappe.msgprint(__("Save the invoice first."));
            return Promise.resolve();
        }
        // Send only the name: the server loads the current invoice, so a stale form can't conflict.
        return frappe
            .call({
                method: "run_doc_method",
                args: { dt: frm.doctype, dn: frm.docname, method },
                freeze: true,
                freeze_message,
            })
            .then((r) => {
                const res = (r && r.message) || {};
                if (res.message) {
                    frappe.msgprint({
                        title: title || __("SUMU"),
                        message: String(res.message).replace(/\n/g, "<br>"),
                        indicator: res.indicator || "blue",
                    });
                }
                frm.reload_doc();
                return res;
            })
            .catch(() => frm.reload_doc());
    }

    function show_record(frm) {
        frappe
            .call({ method: "run_doc_method", args: { dt: frm.doctype, dn: frm.docname, method: "sumu_show_response" }, freeze: true })
            .then((r) => {
                new frappe.ui.Dialog({
                    title: __("SUMU transaction"),
                    size: "large",
                    fields: [{ fieldtype: "Code", fieldname: "body", options: "JSON", read_only: 1, default: r.message }],
                }).show();
            });
    }

    function do_fix(frm, fix) {
        if (fix.action === "now_time") {
            // today's date first (ERPNext asks for a confirmation when the box is unticked on an older date);
            // set_value lets ERPNext recalculate the due date from the payment terms
            const today = frappe.datetime.get_today();
            return frm.set_value("posting_date", today)
                .then(() => frm.set_value("posting_time", frappe.datetime.now_time()))
                .then(() => frm.set_value("set_posting_time", 0))
                .then(() => new Promise((r) => setTimeout(r, 800)))
                .then(() => {
                    if (frm.doc.due_date && frm.doc.due_date < today) return frm.set_value("due_date", today);
                })
                .then(() => frm.save());
        }
        if (fix.action === "new_address") {
            // same mechanism as the customer's own "New Address" button: the address gets linked to it
            frappe.dynamic_link = { doc: { doctype: "Customer", name: fix.customer }, fieldname: "name", doctype: "Customer" };
            return frappe.new_doc("Address", { address_title: fix.customer, address_type: "Billing", country: "Oman" });
        }
        if (fix.route) {
            const route = fix.route.slice();
            if (route[2] === null) route[2] = frm.doc.company;
            const p = frappe.set_route(...route);
            if (fix.field) {
                Promise.resolve(p).then(() => setTimeout(() => {
                    // the form just opened, from Frappe's form registry (not the deprecated global)
                    const target = (frappe.views.formview[route[1]] || {}).frm;
                    if (target && target.fields_dict[fix.field]) target.scroll_to_field(fix.field);
                }, 900));
            }
        } else if (fix.field) {
            frm.scroll_to_field(fix.field);
        }
    }

    function cancel_and_amend(frm) {
        // Frappe asks "Permanently cancel?" itself; then the amended copy opens
        frm.savecancel(null, () => {
            frm.amend_doc();
            frappe.show_alert({
                message: __("Amended copy: it gets the current date and time when you save. Save and submit it to send it to SUMU."),
                indicator: "blue",
            }, 10);
        });
    }

    // --- status without realtime: re-read the card for a while (a broken socket must not leave it stale)
    function stop_polling(frm) {
        (frm._sumu_timers || []).forEach((t) => clearTimeout(t));
        frm._sumu_timers = [];
    }

    function start_polling(frm, card) {
        stop_polling(frm);
        if (!card || !card.polling || frm.doc.docstatus !== 1) return;
        const key = JSON.stringify([card.title, card.transaction_id]);
        const sending = !card.transaction_id;
        // while sending: re-read the invoice; once sent: ask SUMU (quietly) for the delivery/report status
        const delays = sending ? [4, 8, 12, 20, 30, 45] : [20, 60, 150];
        delays.forEach((sec) => {
            frm._sumu_timers.push(setTimeout(() => {
                if (window.cur_frm !== frm || frm.is_dirty()) return;
                const read = sending
                    ? Promise.resolve()
                    : frappe.call({ method: "run_doc_method", args: { dt: frm.doctype, dn: frm.docname, method: "sumu_sync_status" } }).catch(() => {});
                read.then(() => frappe.call({ method: "erpnext_sumu_einvoice.utils.ui.invoice_card", args: { name: frm.docname } }))
                    .then((r) => {
                        const c = r && r.message;
                        if (c && JSON.stringify([c.title, c.transaction_id]) !== key) frm.reload_doc();
                    });
            }, sec * 1000));
        });
    }

    function sumu_pdf_file(frm) {
        return (frm.get_files() || []).find((f) => /^SUMU-invoice-.*\.pdf$/i.test(f.file_name || ""));
    }

    function setup_email(frm) {
        // E-mail the official SUMU PDF (with the Fawtara QR) instead of ERPNext's own print, once it exists.
        const pdf = sumu_pdf_file(frm);
        if (!pdf || frm._sumu_email_set) return;
        frm._sumu_email_set = true;
        const original = frm.email_doc.bind(frm);
        frm.email_doc = function (message, opts) {
            const composer = original(message, opts);
            const pick = () => {
                if (!composer.dialog) return setTimeout(pick, 150);
                const f = composer.dialog.fields_dict;
                f.attach_document_print && f.attach_document_print.set_value(0);
                if (composer.selected_attachments !== undefined || composer.render_attachment_rows) {
                    composer.selected_attachments = composer.selected_attachments || new Set();
                    composer.selected_attachments.add(pdf.name);
                    composer.render_attachment_rows && composer.render_attachment_rows();
                }
                // older Frappe: one checkbox per attachment
                $(f.select_attachments && f.select_attachments.wrapper)
                    .find(`input[data-file-name="${pdf.name}"]`).prop("checked", true);
            };
            setTimeout(pick, 200);
            return composer;
        };
    }

    function render(frm, card) {
        frm.$wrapper.find(".sumu-card").remove();
        inject_css();
        if (!card || !card.show) return render_panel(frm, card);
        if (frm.doc.docstatus === 0 && !card.problems.length) return render_panel(frm, card); // clean draft: no card
        const esc = frappe.utils.escape_html;
        const colour = card.colour || "gray";
        let html = `<div class="sumu-card ${["red", "orange"].includes(colour) ? colour : ""}">
            <div class="sumu-head"><span class="sumu-brand">${__("SUMU e-invoice")}</span></div>
            <div class="sumu-head" style="margin-top:6px"><span class="sumu-dot ${colour}"></span>
            <span class="sumu-title">${esc(card.title)}</span><span class="sumu-action"></span></div>`;
        const items = (card.problems || []).map((p) => Object.assign({ mark: "✕" }, p))
            .concat((card.warnings || []).map((w) => Object.assign({ mark: "!" }, w)));
        if (items.length) {
            html += `<ul class="sumu-problems">`;
            items.forEach((p, i) => {
                html += `<li><span class="x"${p.mark === "!" ? ' style="color:var(--orange-500,#ea580c)"' : ""}>${p.mark}</span><span class="t">${esc(p.text)}</span>${
                    p.fix ? `<button class="btn btn-xs btn-default sumu-fix" data-i="${i}">${esc(p.fix.label)}</button>` : ""
                }</li>`;
            });
            html += `</ul>`;
        } else if (card.error && ["orange", "red"].includes(colour)) {
            html += `<div class="sumu-msg">${esc(card.error)}</div>`;
            if (card.error_fix) html += `<div style="margin-top:8px"><button class="btn btn-xs btn-default sumu-error-fix">${esc(card.error_fix.label)}</button></div>`;
        }
        if (card.transaction_id && frm.doc.docstatus === 1) {
            html += `<div class="sumu-meta"><a class="sumu-open-tab">${__("Fawtara details")} →</a></div>`;
        }
        html += `</div>`;

        const $card = $(html);
        frm.$wrapper.find(".form-layout").first().before($card);

        const actions = {
            send: [__("Send to SUMU"), "btn-primary", () => call(frm, "sumu_send", __("Sending to SUMU…"), __("Send to SUMU"))],
            refresh: [__("Refresh"), "btn-default", () => call(frm, "sumu_sync_status", __("Reading from SUMU…"), __("SUMU status"))],
            refresh_page: [__("Refresh"), "btn-default", () => frm.reload_doc()],
            amend: [__("Cancel & amend"), "btn-primary", () => cancel_and_amend(frm)],
        };
        const a = actions[card.action];
        if (a && frm.doc.docstatus === 1) {
            $(`<button class="btn btn-sm ${a[1]}">${a[0]}</button>`).on("click", a[2]).appendTo($card.find(".sumu-action"));
        }
        $card.find(".sumu-fix").on("click", (e) => do_fix(frm, items[$(e.currentTarget).data("i")].fix));
        $card.find(".sumu-error-fix").on("click", () => do_fix(frm, card.error_fix));
        $card.find(".sumu-open-tab").on("click", () => frm.scroll_to_field("sumu_panel_html"));
        render_panel(frm, card);
    }

    function kv(label, value, copy) {
        if (!value) return "";
        const esc = frappe.utils.escape_html;
        const c = copy ? `<span class="sumu-copy" data-copy="${esc(copy)}" title="${__("Copy")}">⧉</span>` : "";
        return `<div class="sumu-kv"><div class="k">${esc(label)}</div><div class="v">${value}${c}</div></div>`;
    }

    function render_panel(frm, card) {
        const field = frm.fields_dict.sumu_panel_html;
        if (!field) return;
        const $w = field.$wrapper.empty();
        if (!card || !card.show) return;
        const esc = frappe.utils.escape_html;
        const d = card.details || {};
        const colour = card.colour || "gray";
        if (frm.doc.docstatus === 0) {
            $w.html(`<div class="sumu-panel"><div class="sumu-head"><span class="sumu-dot ${colour}"></span>
                <span class="sumu-title">${esc(card.title)}</span></div>
                <div class="sumu-msg">${__("Choose the options below if they apply. B2B or B2C is set automatically from the customer.")}</div></div>`);
            return;
        }
        let html = `<div class="sumu-panel"><div class="sumu-head"><span class="sumu-brand" style="flex:1">${__("Fawtara e-invoice")}</span></div>
            <div class="sumu-head" style="margin-top:6px"><span class="sumu-dot ${colour}"></span>
            <span class="sumu-title">${esc(card.title)}</span><span class="sumu-panel-action"></span></div>`;
        if (card.steps) {
            html += `<div class="sumu-steps">`;
            card.steps.forEach((st, i) => {
                const cls = st.failed ? "failed" : st.done ? "done" : "";
                const mark = st.failed ? "✕" : st.done ? "✓" : "";
                if (i) html += `<div class="sumu-line ${card.steps[i - 1].done && (st.done || st.failed) ? "done" : ""}"></div>`;
                const when = (card.times || [])[i];
                html += `<div class="sumu-step ${cls}"><div class="c">${mark}</div><div>${esc(st.label)}</div>${when ? `<div class="when">${esc(when)}</div>` : ""}</div>`;
            });
            html += `</div>`;
        }
        if ((card.detail || card.error) && ["orange", "red"].includes(colour)) html += `<div class="sumu-msg">${esc(card.detail || card.error)}</div>`;
        if (d.tax_report_reason) html += `<div class="sumu-msg">${esc(d.tax_report_reason)}</div>`;
        const short = (v) => (v ? esc(v.slice(0, 8)) + "…" : "");
        const type = (card.transaction_type === "b2c" ? __("B2C · Simplified") : __("B2B")) + " · " + esc(d.invoice_type || "");
        html += `<div class="sumu-grid">
            ${kv(__("Invoice type"), type)}
            ${kv(__("Issue date and time (Oman)"), d.issue_date ? esc(d.issue_date + "  " + (d.issue_time || "")) : "")}
            ${kv(__("SUMU transaction"), short(card.transaction_id), card.transaction_id)}
            ${kv(__("Invoice UUID"), short(d.uuid), d.uuid)}
            ${kv(__("Draft at SUMU"), short(d.draft_id), d.draft_id)}
            ${kv(__("Buyer"), esc(d.buyer || ""))}
            ${kv(__("Reason for issuance"), esc(d.reason || ""))}
            ${kv(__("Last checked with SUMU"), esc(d.last_sync || ""))}
        </div>`;
        const files = card.files || {};
        const fl = [["pdf", __("PDF")], ["xml", __("Invoice XML")], ["tdd", __("Tax Data Document")]]
            .filter(([k]) => files[k]).map(([k, l]) => `<button class="btn btn-xs btn-default" data-f="${k}">${l}</button>`);
        const tags = (d.flags || []).map((f) => `<span class="indicator-pill blue"><span>${esc(f)}</span></span>`);
        if (fl.length || tags.length || card.transaction_id) {
            html += `<div class="sumu-tags">${tags.join("")}<span style="flex:1"></span><div class="sumu-files">${fl.join("")}
                ${card.transaction_id ? `<button class="btn btn-xs btn-default sumu-details">${__("SUMU record")}</button>` : ""}
                <button class="btn btn-xs btn-default sumu-log">${__("Attempts")} (${d.attempts || 0})</button></div></div>`;
        }
        html += `</div>`;
        $w.html(html);
        const btn = $w.find(".sumu-panel-action");
        if (card.action === "refresh") $(`<button class="btn btn-sm btn-default">${__("Refresh")}</button>`).on("click", () => call(frm, "sumu_sync_status", __("Reading from SUMU…"), __("SUMU status"))).appendTo(btn);
        if (card.action === "send") $(`<button class="btn btn-sm btn-primary">${__("Send to SUMU")}</button>`).on("click", () => call(frm, "sumu_send", __("Sending to SUMU…"), __("Send to SUMU"))).appendTo(btn);
        if (card.action === "amend") $(`<button class="btn btn-sm btn-primary">${__("Cancel & amend")}</button>`).on("click", () => cancel_and_amend(frm)).appendTo(btn);
        $w.find("button[data-f]").on("click", (e) => window.open(files[$(e.currentTarget).data("f")], "_blank"));
        $w.find(".sumu-details").on("click", () => show_record(frm));
        $w.find(".sumu-log").on("click", () => frappe.set_route("List", "SUMU Submission Attempt", { sales_invoice: frm.doc.name }));
        $w.find(".sumu-copy").on("click", (e) => frappe.utils.copy_to_clipboard($(e.currentTarget).data("copy")));
    }

    function load_card(frm) {
        if (frm.is_new()) {
            frm.$wrapper.find(".sumu-card").remove();
            return;
        }
        frappe
            .call({ method: "erpnext_sumu_einvoice.utils.ui.invoice_card", args: { name: frm.docname } })
            .then((r) => {
                render(frm, r.message);
                start_polling(frm, r.message);
            });
    }

    frappe.realtime.on("sumu_update", (data) => {
        const frm = window.cur_frm;
        if (frm && frm.doctype === "Sales Invoice" && data && data.name === frm.docname && !frm.is_dirty()) {
            frm.reload_doc();
        }
    });

    frappe.ui.form.on("Sales Invoice", {
        refresh(frm) {
            const doc = frm.doc;
            const sent = !!doc.sumu_transaction_id && doc.sumu_delivery_status !== "draft";
            ["sumu_transaction_type", "sumu_flag_export", "sumu_flag_ecommerce", "sumu_flag_prepayment",
             "sumu_reason_for_issuance", "sumu_correction_note"].forEach((f) => frm.set_df_property(f, "read_only", sent ? 1 : 0));
            stop_polling(frm);
            load_card(frm);
            if (doc.docstatus !== 1) return;
            setup_email(frm);
            const pdf = sumu_pdf_file(frm);
            if (pdf) {
                frm.add_custom_button(__("Print e-invoice (SUMU PDF)"), () => window.open(pdf.file_url, "_blank"), GROUP);
            }
            if (!sent) {
                frm.add_custom_button(__("Check with SUMU"), () =>
                    call(frm, "sumu_validate_payload", __("Checking with SUMU…"), __("SUMU check")), GROUP);
            }
            if (doc.sumu_tax_report_status === "failed") {
                frm.add_custom_button(__("Resubmit Tax Report"), () =>
                    call(frm, "sumu_resubmit_tax_report", __("Resubmitting…"), __("Tax report")), GROUP);
            }
            frm.add_custom_button(__("Submission Log"), () =>
                frappe.set_route("List", "SUMU Submission Attempt", { sales_invoice: doc.name }), GROUP);
            frm.add_custom_button(__("Check Buyer on Peppol"), () =>
                call(frm, "sumu_check_participant", __("Looking up the buyer…"), __("Peppol")), GROUP);
        },
    });
})();
