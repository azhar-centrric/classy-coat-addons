import frappe
from frappe import _
from frappe.utils import flt

from erpnext import get_region
from erpnext.regional.report.uae_vat_201.uae_vat_201 import (
	append_data,
	append_vat_on_sales,
	get_columns as get_default_columns,
	get_conditions,
	get_reverse_charge_recoverable_tax,
	get_reverse_charge_recoverable_total,
	get_reverse_charge_tax,
	get_reverse_charge_total,
)

# This is a Classy Coat specific copy of ERPNext's standard "UAE VAT 201" report
# (erpnext/regional/report/uae_vat_201). Every row of the standard report is
# reused unchanged by importing its own functions above - nothing about the
# default calculation is duplicated or re-implemented here.
#
# It adds two things the standard report can't do:
#
# 1. The account team sometimes books real VAT through a Journal Entry instead
#    of a Sales/Purchase Invoice (e.g. money-exchange bureau charges). The
#    standard report only ever reads Sales Invoice / Purchase Invoice, so that
#    VAT is invisible to it. This report also picks up Journal Entries posted
#    to the VAT account(s), while excluding entries whose other side is a
#    bank/cash account - those are VAT settlement payments to the tax
#    authority, not new sales/purchase VAT, and must not be counted as either.
#
# 2. The standard report's "Standard Rated Expenses" row (box 9) reads a
#    whole-invoice VAT field, so (a) a Purchase Invoice return (debit note)
#    is silently dropped instead of netted off, since its VAT field is
#    negative, and (b) a bill that mixes VAT and non-VAT items on one invoice
#    would have its Amount column overstated, since that field doesn't
#    distinguish which items were actually taxed. This report instead builds
#    box 9 straight from Purchase Invoice Item (same item-level approach the
#    standard report already uses for the sales side's boxes 1a-1g), counting
#    only item rows that actually carry VAT. That fixes both problems: returns
#    net off naturally (their item rows are already negative), and a mixed
#    bill only contributes the value of its VAT-bearing lines.

DEFAULT_VAT_ACCOUNTS = ("VAT 5% - CC",)
STANDARD_VAT_RATE = 5


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_company_region(filters)
	columns = get_columns()
	data = get_data(filters)
	return columns, data


def validate_company_region(filters):
	if filters.get("company") and get_region(filters.get("company")) != "United Arab Emirates":
		frappe.throw(
			_(
				"The company {0} is not in United Arab Emirates. UAE VAT 201-CC report is only available for companies in United Arab Emirates."
			).format(frappe.bold(filters.get("company")))
		)


def get_columns():
	return get_default_columns()


def get_data(filters):
	data = []
	je_output_vat, je_input_vat = get_journal_entry_vat(filters)

	emirates, amounts_by_emirate = append_vat_on_sales(data, filters)
	append_sales_journal_entry_row(data, je_output_vat)
	output_total = append_output_vat_total(data, amounts_by_emirate, je_output_vat, filters)

	standard_rated_expenses_totals = append_vat_on_expenses(data, filters)
	append_purchase_journal_entry_row(data, je_input_vat)
	input_total = append_input_vat_total(data, standard_rated_expenses_totals, je_input_vat, filters)

	append_net_vat_total(data, output_total, input_total)

	return data


def append_sales_journal_entry_row(data, je_output_vat):
	append_data(
		data,
		"",
		_("Sales VAT via Journal Entry (excluding settlement payments)"),
		frappe.format(vat_amount_to_net(je_output_vat), "Currency"),
		frappe.format(je_output_vat, "Currency"),
	)


def append_purchase_journal_entry_row(data, je_input_vat):
	append_data(
		data,
		"",
		_("Purchase VAT via Journal Entry (excluding settlement payments)"),
		frappe.format(vat_amount_to_net(je_input_vat), "Currency"),
		frappe.format(je_input_vat, "Currency"),
	)


def vat_amount_to_net(vat_amount):
	"""A Journal Entry only posts the VAT amount itself, with no item lines to
	read a taxable value from. Since this company's only VAT rate is 5%, the
	taxable value behind it is derived as vat_amount / 5%."""
	return flt(flt(vat_amount) / (STANDARD_VAT_RATE / 100), 2) if vat_amount else 0


def append_output_vat_total(data, amounts_by_emirate, je_output_vat, filters):
	standard_rated_amount = sum(flt(row["raw_amount"]) for row in amounts_by_emirate.values())
	standard_rated_vat = sum(flt(row["raw_vat_amount"]) for row in amounts_by_emirate.values())
	amount_total = standard_rated_amount + flt(get_reverse_charge_total(filters)) + vat_amount_to_net(je_output_vat)
	total = standard_rated_vat + flt(get_reverse_charge_tax(filters)) + je_output_vat
	row = {
		"no": "",
		"legend": _("Total Output VAT (incl. Journal Entries)"),
		"amount": frappe.format(amount_total, "Currency"),
		"vat_amount": frappe.format(total, "Currency"),
		"bold": 1,
	}
	data.append(row)
	data.append({"no": "", "legend": "", "amount": "", "vat_amount": ""})
	return total


def append_input_vat_total(data, standard_rated_expenses_totals, je_input_vat, filters):
	standard_rated_total, standard_rated_tax = standard_rated_expenses_totals
	amount_total = (
		flt(standard_rated_total) + flt(get_reverse_charge_recoverable_total(filters)) + vat_amount_to_net(je_input_vat)
	)
	total = flt(standard_rated_tax) + flt(get_reverse_charge_recoverable_tax(filters)) + je_input_vat
	row = {
		"no": "",
		"legend": _("Total Input VAT (incl. Journal Entries)"),
		"amount": frappe.format(amount_total, "Currency"),
		"vat_amount": frappe.format(total, "Currency"),
		"bold": 1,
	}
	data.append(row)
	return total


def append_net_vat_total(data, output_total, input_total):
	net = flt(output_total) - flt(input_total)
	legend = _("Net VAT Payable to FTA") if net >= 0 else _("Net VAT Refundable")
	data.append({"no": "", "legend": "", "amount": "", "vat_amount": ""})
	data.append(
		{
			"no": "",
			"legend": legend,
			"amount": "",
			"vat_amount": frappe.format(abs(net), "Currency"),
			"bold": 1,
		}
	)


def append_vat_on_expenses(data, filters):
	"""Same as the standard report's row 9/10, except row 9 is built item-wise
	(see note 2 at the top of this file) instead of from a whole-invoice field,
	so Purchase Invoice returns net off and mixed VAT/non-VAT bills are
	allocated correctly."""
	append_data(data, "", _("VAT on Expenses and All Other Inputs"), "", "")
	standard_rated_total, standard_rated_tax = get_standard_rated_expenses_item_totals(filters)
	append_data(
		data,
		"9",
		_("Standard Rated Expenses"),
		frappe.format(standard_rated_total, "Currency"),
		frappe.format(standard_rated_tax, "Currency"),
	)
	append_data(
		data,
		"10",
		_("Supplies subject to the reverse charge provision"),
		frappe.format(get_reverse_charge_recoverable_total(filters), "Currency"),
		frappe.format(get_reverse_charge_recoverable_tax(filters), "Currency"),
	)
	append_data(data, "", "", "", "")
	return standard_rated_total, standard_rated_tax


def get_standard_rated_expenses_item_totals(filters):
	"""Item-wise Amount and VAT for box 9: only Purchase Invoice Item rows that
	actually carry VAT (tax_rate > 0) are counted, so a return's negative rows
	net off naturally and a mixed VAT/non-VAT bill only contributes its taxed
	lines - mirroring how the standard report already computes boxes 1a-1g on
	the sales side (get_total_emiratewise)."""
	conditions = get_conditions(filters)
	rows = frappe.db.sql(
		f"""
		select sum(i.base_net_amount) as total, sum(i.tax_amount) as tax
		from `tabPurchase Invoice Item` i
		inner join `tabPurchase Invoice` p on i.parent = p.name
		where p.docstatus = 1 and i.tax_rate > 0
			{conditions}
		""",
		filters,
		as_dict=True,
	)
	if not rows:
		return 0, 0
	return flt(rows[0].total), flt(rows[0].tax)


def get_journal_entry_vat(filters):
	"""Net VAT booked through Journal Entry only, split into output (credit) and
	input (debit), excluding settlement payments and opening balances."""
	rows = get_qualifying_gl_entries(filters, voucher_type="Journal Entry")
	output = sum(flt(row.credit) for row in rows)
	input_ = sum(flt(row.debit) for row in rows)
	return output, input_


def get_qualifying_gl_entries(filters, voucher_type):
	company = filters.get("company")
	accounts = get_vat_accounts(company)
	bank_cash_accounts = set(get_bank_cash_accounts(company))

	params = {"company": company, "accounts": accounts}
	conditions = ""
	if filters.get("from_date"):
		conditions += " and posting_date >= %(from_date)s"
		params["from_date"] = filters["from_date"]
	if filters.get("to_date"):
		conditions += " and posting_date <= %(to_date)s"
		params["to_date"] = filters["to_date"]
	if voucher_type:
		conditions += " and voucher_type = %(voucher_type)s"
		params["voucher_type"] = voucher_type

	rows = frappe.db.sql(
		f"""
		select voucher_type, voucher_no, against, debit, credit
		from `tabGL Entry`
		where company = %(company)s and account in %(accounts)s
			and ifnull(is_cancelled, 0) = 0 and voucher_type != 'Opening Entry'
			{conditions}
		""",
		params,
		as_dict=True,
	)

	return [row for row in rows if not get_against_accounts(row) & bank_cash_accounts]


def get_against_accounts(row):
	return {account.strip() for account in (row.against or "").split(",")}


def get_vat_accounts(company):
	configured = frappe.db.sql_list(
		"select account from `tabUAE VAT Account` where parent = %(company)s", {"company": company}
	)
	return configured or list(DEFAULT_VAT_ACCOUNTS)


def get_bank_cash_accounts(company):
	return frappe.db.sql_list(
		"select name from `tabAccount` where company = %(company)s and account_type in ('Bank', 'Cash')",
		{"company": company},
	)
