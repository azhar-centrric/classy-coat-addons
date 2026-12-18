import frappe
from frappe.utils import flt

# (doctype, its Taxes and Charges child table) - same regional bug affects both.
DOCTYPES = (
    ("Sales Invoice", "Sales Taxes and Charges"),
    ("Purchase Invoice", "Purchase Taxes and Charges"),
)

# Only these account heads are real VAT. Some invoices also carry other
# charge_type="Actual" rows on the same tax table (DISCOUNT - CC, Discount
# Received - CC, Round Off - CC) - those are not tax and must not be folded
# into tax_amount alongside the real VAT.
STANDARD_VAT_ACCOUNTS = ("VAT 5% - CC",)


def execute(dry_run=False):
    """ERPNext's UAE regional tax calculation (erpnext.regional.united_arab_emirates.
    utils.update_itemised_tax_data) derives each invoice item's tax_rate/
    tax_amount from the tax row's own `rate` field. For charge_type="Actual" rows
    (used on every Tally-migrated invoice, on both the sales and purchase side,
    and on down-payment invoices) that rate is always 0, so it silently wrote 0
    into these fields even though real tax was charged - understating anything
    that reads them, such as the UAE VAT 201 report. The tax engine's own
    per-line breakup (doc._item_wise_tax_details, built by
    calculate_taxes_and_totals) already has the correct, proportionally-
    distributed amount for each line; this backfills tax_rate/tax_amount/
    total_amount from that, without resaving the submitted invoices or touching
    anything that posts to the ledger (GL entries are already correct, they come
    from the Taxes and Charges table, not these fields).

    Note: erpnext.controllers.taxes_and_totals.get_itemised_tax() pools its
    breakup by item_code, which silently miscounts invoices that use the same
    item on more than one line (the whole invoice's tax ends up repeated on each
    of those lines). We instead read doc._item_wise_tax_details directly and key
    by the item row's own name, so each line gets only its own share.

    Also note: some invoices carry a Discount (or Round Off) row alongside the
    VAT row, both charge_type="Actual". doc._item_wise_tax_details has one
    entry per tax row per item, so without filtering by account_head, an
    invoice's discount would get summed straight into the same tax_amount as
    its VAT - e.g. VAT 5% - CC +1,500 and DISCOUNT - CC -10,800 on the same
    line nets to -9,300, corrupting the UAE VAT 201 report's VAT figure for
    that period. Only STANDARD_VAT_ACCOUNTS rows are counted as tax.
    """
    total_changed_items = 0
    total_changed_invoices = 0

    for doctype, tax_table in DOCTYPES:
        changed_items, changed_invoices = backfill_doctype(doctype, tax_table, dry_run)
        total_changed_items += changed_items
        total_changed_invoices += changed_invoices

    print(
        f"{'Would fix' if dry_run else 'Fixed'} {total_changed_items} item row(s) "
        f"across {total_changed_invoices} invoice(s)."
    )


def backfill_doctype(doctype, tax_table, dry_run):
    names = frappe.db.sql_list(
        f"""
        select distinct d.name
        from `tab{doctype}` d
        join `tab{tax_table}` t on t.parent = d.name
        where d.docstatus = 1 and t.charge_type = 'Actual'
        """
    )

    changed_items = 0
    changed_invoices = 0

    for name in names:
        doc = frappe.get_doc(doctype, name)
        original = {
            item.name: (flt(item.tax_rate), flt(item.tax_amount), flt(item.total_amount)) for item in doc.items
        }

        doc.calculate_taxes_and_totals()

        tax_amount_by_row = {}
        for entry in doc.get("_item_wise_tax_details") or []:
            if entry.tax.account_head not in STANDARD_VAT_ACCOUNTS:
                continue
            row_name = entry.item.name
            tax_amount_by_row[row_name] = tax_amount_by_row.get(row_name, 0.0) + flt(entry.amount)

        invoice_changed = False
        for item in doc.items:
            correct_tax_amount = flt(tax_amount_by_row.get(item.name, 0.0), item.precision("tax_amount"))
            correct_tax_rate = (
                flt((correct_tax_amount / item.net_amount) * 100, item.precision("tax_rate"))
                if item.net_amount
                else 0.0
            )
            correct_total_amount = flt(item.net_amount + correct_tax_amount, item.precision("total_amount"))
            orig_rate, orig_amount, orig_total = original[item.name]

            if (
                correct_tax_rate != orig_rate
                or correct_tax_amount != orig_amount
                or correct_total_amount != orig_total
            ):
                changed_items += 1
                invoice_changed = True
                if dry_run:
                    print(
                        f"{doctype} {name} / {item.name} ({item.item_code or item.item_name}): "
                        f"tax_rate {orig_rate} -> {correct_tax_rate}, "
                        f"tax_amount {orig_amount} -> {correct_tax_amount}"
                    )
                else:
                    frappe.db.set_value(
                        item.doctype,
                        item.name,
                        {
                            "tax_rate": correct_tax_rate,
                            "tax_amount": correct_tax_amount,
                            "total_amount": correct_total_amount,
                        },
                        update_modified=False,
                    )

        if invoice_changed:
            changed_invoices += 1

    return changed_items, changed_invoices
