import frappe
from frappe.utils import flt

# Same account(s) carrying real VAT on this company's invoices.
STANDARD_VAT_ACCOUNTS = ("VAT 5% - CC",)


def execute(dry_run=False):
    """Makes the stock "UAE VAT 201" report (erpnext/regional/report/uae_vat_201)
    compute correctly for this company, by fixing the underlying documents
    instead of the report's own code - so the report itself is never touched
    and can't be overwritten by a future erpnext update.

    Two separate document-level gaps, both from the Tally migration:

    1. 34 Sales Invoices contain nothing but a "Balance brought forward" line
       (no item_code - these are customer opening-balance carryforwards, not
       real sales). The report counts any non-exempt/non-zero-rated item as a
       standard-rated supply, so these were inflating the Amount column despite
       correctly having no VAT. Flagging them is_exempt=1 (same field the report
       already filters on) excludes them, matching what they actually are.

    2. "Standard Rated Expenses" (input VAT) reads a manual field,
       recoverable_standard_rated_expenses, that was left blank on all but 1 of
       ~490 Purchase Invoices that actually carry real VAT. This fills it in
       with the real VAT 5% charged on each invoice (sign-adjusted for any
       Deduct-type rows), so the report's existing formula picks it up.

    Neither change touches anything that posts to the ledger - is_exempt only
    affects this report's own classification, and recoverable_standard_rated_
    expenses is a reporting-only field, not read by GL posting.
    """
    sales_changed = backfill_balance_forward_exemption(dry_run)
    purchase_changed = backfill_recoverable_standard_rated_expenses(dry_run)
    print(
        f"{'Would mark' if dry_run else 'Marked'} {sales_changed} Sales Invoice Item row(s) exempt; "
        f"{'would set' if dry_run else 'set'} recoverable_standard_rated_expenses on {purchase_changed} Purchase Invoice(s)."
    )


def backfill_balance_forward_exemption(dry_run):
    rows = frappe.db.sql(
        """
        select i.name, i.parent, i.is_exempt
        from `tabSales Invoice Item` i
        inner join `tabSales Invoice` s on i.parent = s.name
        where s.docstatus = 1 and i.item_code is null and i.is_exempt != 1
        """,
        as_dict=True,
    )

    for row in rows:
        if dry_run:
            print(f"Sales Invoice Item {row.parent} / {row.name}: is_exempt {row.is_exempt} -> 1")
        else:
            frappe.db.set_value("Sales Invoice Item", row.name, "is_exempt", 1, update_modified=False)

    return len(rows)


def backfill_recoverable_standard_rated_expenses(dry_run):
    rows = frappe.db.sql(
        """
        select pi.name, pi.recoverable_standard_rated_expenses as current_value,
            sum(case when t.add_deduct_tax = 'Deduct' then -t.tax_amount else t.tax_amount end) as real_vat
        from `tabPurchase Invoice` pi
        inner join `tabPurchase Taxes and Charges` t on t.parent = pi.name
        where pi.docstatus = 1 and t.account_head in %(accounts)s
        group by pi.name
        """,
        {"accounts": STANDARD_VAT_ACCOUNTS},
        as_dict=True,
    )

    changed = 0
    for row in rows:
        real_vat = flt(row.real_vat, 2)
        if flt(row.current_value, 2) == real_vat:
            continue
        changed += 1
        if dry_run:
            print(f"Purchase Invoice {row.name}: recoverable_standard_rated_expenses {row.current_value} -> {real_vat}")
        else:
            frappe.db.set_value(
                "Purchase Invoice", row.name, "recoverable_standard_rated_expenses", real_vat, update_modified=False
            )

    return changed
