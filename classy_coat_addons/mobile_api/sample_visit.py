import frappe
from frappe import _


@frappe.whitelist()
def get_my_sample_visits(status=None):
	employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
	if not employee:
		frappe.throw(_("No Employee record linked to this user."))

	filters = {"assigned_employee": employee}
	if status:
		filters["status"] = status

	return frappe.get_all(
		"Sample Visit",
		filters=filters,
		fields=[
			"name",
			"sales_order",
			"customer",
			"project",
			"status",
			"scheduled_date",
			"visit_datetime",
			"color_code",
			"sample_photo",
			"remarks",
		],
		order_by="scheduled_date desc",
	)


@frappe.whitelist()
def complete_sample_visit(name, color_code=None, sample_photo=None, remarks=None):
	employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
	if not employee:
		frappe.throw(_("No Employee record linked to this user."))

	doc = frappe.get_doc("Sample Visit", name)
	if doc.assigned_employee != employee:
		frappe.throw(_("You are not assigned to this Sample Visit."))

	if color_code:
		doc.color_code = color_code
	if sample_photo:
		doc.sample_photo = sample_photo
	if remarks:
		doc.remarks = remarks

	doc.status = "Completed"
	doc.visit_datetime = frappe.utils.now_datetime()
	doc.save(ignore_permissions=True)

	return doc.as_dict()
