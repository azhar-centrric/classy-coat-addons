import frappe

# This site's company only has one registered place of business.
COMPANY_EMIRATE = {
    "Classy Coat Technical Services CO. L.L.C": "Dubai",
}


def execute(dry_run=False):
    """"VAT Emirate" (vat_emirate) on Sales Invoice is a fetch-from field
    (company_address.emirate) added by erpnext's UAE regional setup. None of
    these invoices have a company_address set, so it was never auto-populated,
    and the UAE VAT 201 report's "Standard Rated Supplies" (1a-1g) groups sales
    by this field - a blank value matches none of the 7 emirate rows, so the
    real sales are silently dropped from the report entirely, even though the
    invoices and their tax amounts are otherwise correct.

    Backfills it to this company's own emirate, since every invoice is issued
    from the same single place of business.
    """
    changed = 0
    for company, emirate in COMPANY_EMIRATE.items():
        names = frappe.db.sql_list(
            """
            select name from `tabSales Invoice`
            where docstatus = 1 and company = %(company)s and (vat_emirate is null or vat_emirate = '')
            """,
            {"company": company},
        )
        for name in names:
            changed += 1
            if dry_run:
                print(f"Sales Invoice {name}: vat_emirate '' -> {emirate}")
            else:
                frappe.db.set_value("Sales Invoice", name, "vat_emirate", emirate, update_modified=False)

    print(f"{'Would set' if dry_run else 'Set'} vat_emirate on {changed} Sales Invoice(s).")
