import frappe
from frappe.utils import flt

NOT_APPLICABLE_TEMPLATE = "UAE VAT Not Applicable - CC"
VAT_ACCOUNT = "VAT 5% - CC"

# These 5 Tally-migrated Purchase Invoices were each split into two
# "Tally accounting-only invoice line" rows during migration - one for the
# real VAT-bearing portion of the bill, one for a portion Tally itself never
# counted as taxable. backfill_uae_vat_item_tax_fields could only replicate
# ERPNext's own per-item tax engine, which for charge_type="Actual" rows
# (every Tally-migrated invoice) spreads the invoice's real VAT
# proportionally across ALL of its item rows by value share - so both rows
# ended up with a diluted, partial tax_rate/tax_amount instead of the real
# VAT landing entirely on the VAT-able row and zero on the other.
#
# Which row is VAT-able, and the invoice's real total VAT, was reconciled by
# the accounts team directly against Tally and given here - it can't be
# derived from anything already in ERPNext.
SPLITS = {
	"PUR/26/61": {"vat_net": 1087.50, "vat_amount": 54.38},
	"PUR/26/148": {"vat_net": 961.28, "vat_amount": 48.06},
	"PUR/26/199": {"vat_net": 804.62, "vat_amount": 40.23},
	"PUR/26/355": {"vat_net": 930.72, "vat_amount": 46.54},
	"PUR/26/456": {"vat_net": 851.24, "vat_amount": 42.56},
}


def execute(dry_run=False):
	ensure_not_applicable_template(dry_run)

	changed = 0
	for invoice, info in SPLITS.items():
		if fix_invoice(invoice, info, dry_run):
			changed += 1

	print(f"{'Would fix' if dry_run else 'Fixed'} {changed} of {len(SPLITS)} invoice(s).")


def ensure_not_applicable_template(dry_run):
	if frappe.db.exists("Item Tax Template", NOT_APPLICABLE_TEMPLATE):
		return
	if dry_run:
		print(f"Would create Item Tax Template {NOT_APPLICABLE_TEMPLATE}")
		return
	company = frappe.db.get_value("Account", VAT_ACCOUNT, "company")
	tmpl = frappe.get_doc(
		{
			"doctype": "Item Tax Template",
			"title": "UAE VAT Not Applicable",
			"company": company,
			"taxes": [{"tax_type": VAT_ACCOUNT, "tax_rate": 0, "not_applicable": 1}],
		}
	)
	tmpl.insert(ignore_permissions=True)


def fix_invoice(invoice, info, dry_run):
	rows = frappe.db.sql(
		"""
		select name, base_net_amount, tax_rate, tax_amount, item_tax_template
		from `tabPurchase Invoice Item`
		where parent = %s
		order by idx
		""",
		(invoice,),
		as_dict=True,
	)
	if len(rows) != 2:
		print(f"{invoice}: expected 2 item rows, found {len(rows)} - skipping")
		return False

	vat_row = next((r for r in rows if abs(flt(r.base_net_amount) - info["vat_net"]) < 0.01), None)
	other_row = next((r for r in rows if vat_row and r.name != vat_row.name), None)
	if not vat_row or not other_row:
		print(f"{invoice}: item amounts don't match the expected split - skipping")
		return False

	vat_amount = flt(info["vat_amount"], 2)
	vat_rate = flt((vat_amount / vat_row.base_net_amount) * 100, 2) if vat_row.base_net_amount else 0.0

	if dry_run:
		print(
			f"{invoice}: would set {vat_row.name} tax_rate {vat_row.tax_rate} -> {vat_rate}, "
			f"tax_amount {vat_row.tax_amount} -> {vat_amount}; "
			f"would set {other_row.name} tax_rate {other_row.tax_rate} -> 0, "
			f"tax_amount {other_row.tax_amount} -> 0, item_tax_template -> {NOT_APPLICABLE_TEMPLATE}"
		)
		return True

	frappe.db.set_value(
		"Purchase Invoice Item",
		vat_row.name,
		{
			"tax_rate": vat_rate,
			"tax_amount": vat_amount,
			"total_amount": flt(vat_row.base_net_amount + vat_amount, 2),
		},
		update_modified=False,
	)
	frappe.db.set_value(
		"Purchase Invoice Item",
		other_row.name,
		{
			"tax_rate": 0,
			"tax_amount": 0,
			"total_amount": other_row.base_net_amount,
			"item_tax_template": NOT_APPLICABLE_TEMPLATE,
		},
		update_modified=False,
	)
	return True
