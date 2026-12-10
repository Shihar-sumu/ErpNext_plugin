"""Puts "SUMU Inbound Documents" in ERPNext's Buying sidebar, right after Purchase Invoice.

The Buying sidebar is ERPNext's, so its files are never edited. The entry is added the way a site
admin would add it, through the layer each Frappe version keeps for site changes:

- Frappe 16 with `Custom Sidebar` (16.60 and later): the site layer, read and saved with Frappe's
  own sidebar functions, so the admin's own changes to the Buying sidebar are kept. It is added once;
  an admin who removes it is not overruled on the next update.
- Earlier Frappe 16 (`Workspace Sidebar`): one row is inserted into the Buying sidebar record. An
  ERPNext update can reload that record from ERPNext's file, so the row is put back after every
  migrate. Written straight to the table so nothing is exported into ERPNext's app folder.
- Frappe 15 has no such sidebar (its sidebar lists workspaces); nothing is changed there.

A failure here never stops an install or a migrate: it is logged and the sidebar stays as it was.
"""

import frappe

MODULE = "Buying"
DOCTYPE = "SUMU Inbound Document"
LABEL = "SUMU Inbound Documents"
ANCHOR = "Purchase Invoice"
DONE_FLAG = "sumu_buying_sidebar_added"


def add_to_buying_sidebar():
    try:
        if frappe.db.exists("DocType", "Custom Sidebar"):
            _add_site_layer_item()
        elif frappe.db.exists("DocType", "Workspace Sidebar") and frappe.db.exists("Workspace Sidebar", MODULE):
            _add_workspace_sidebar_item()
    except Exception:
        frappe.log_error(title="SUMU: Buying sidebar entry")


def remove_from_buying_sidebar():
    try:
        if frappe.db.exists("DocType", "Custom Sidebar"):
            _remove_site_layer_item()
        if frappe.db.exists("DocType", "Workspace Sidebar Item"):
            frappe.db.delete(
                "Workspace Sidebar Item",
                {"parenttype": "Workspace Sidebar", "parent": MODULE, "link_to": DOCTYPE},
            )
        frappe.db.set_default(DONE_FLAG, None)
        frappe.clear_cache()
    except Exception:
        frappe.log_error(title="SUMU: Buying sidebar entry")


def _item():
    return {
        "type": "Link",
        "label": LABEL,
        "link_type": "DocType",
        "link_to": DOCTYPE,
        "icon": "inbox",
        "child": 0,
        "indent": 0,
        "collapsible": 1,
    }


def _after_anchor(rows, get):
    """Index just after Purchase Invoice, or the end when the sidebar has none."""
    for n, row in enumerate(rows):
        if get(row, "link_type") == "DocType" and get(row, "link_to") == ANCHOR:
            return n + 1
    return len(rows)


# --- Frappe 16 with Custom Sidebar ---------------------------------------------------------------


def _add_site_layer_item():
    from frappe.desk.doctype.custom_sidebar import custom_sidebar as cs

    if frappe.db.get_default(DONE_FLAG):
        return  # added before; if an admin removed it since, that is their choice
    items = cs.layer_arrangement(MODULE, None)
    if not any(i.get("link_to") == DOCTYPE for i in items):
        items.insert(_after_anchor(items, lambda r, k: r.get(k)), {**_item(), "added": 1, "hidden": 0})
        cs._save_customization(MODULE, items, user=None)
    frappe.db.set_default(DONE_FLAG, "1")


def _remove_site_layer_item():
    from frappe.desk.doctype.custom_sidebar import custom_sidebar as cs

    layer = cs.get_customization(MODULE, None)
    if not layer:
        return
    items = cs.layer_arrangement(MODULE, None)
    kept = [i for i in items if not (i.get("added") and i.get("link_to") == DOCTYPE)]
    if len(kept) != len(items):
        cs._save_customization(MODULE, kept, user=None)


# --- Earlier Frappe 16 with Workspace Sidebar -----------------------------------------------------


def _add_workspace_sidebar_item():
    rows = frappe.get_all(
        "Workspace Sidebar Item",
        filters={"parenttype": "Workspace Sidebar", "parent": MODULE, "parentfield": "items"},
        fields=["name", "idx", "link_type", "link_to"],
        order_by="idx asc",
    )
    if any(r.link_to == DOCTYPE for r in rows):
        return
    position = _after_anchor(rows, lambda r, k: r.get(k))
    idx = (rows[position - 1].idx + 1) if position else 1
    for row in rows[position:]:
        frappe.db.set_value("Workspace Sidebar Item", row.name, "idx", row.idx + 1, update_modified=False)

    fields = set(frappe.get_meta("Workspace Sidebar Item").get_valid_columns())
    doc = frappe.get_doc(
        {
            "doctype": "Workspace Sidebar Item",
            "parenttype": "Workspace Sidebar",
            "parent": MODULE,
            "parentfield": "items",
            "idx": idx,
            **{k: v for k, v in _item().items() if k in fields},
        }
    )
    doc.db_insert()
    frappe.clear_cache()
