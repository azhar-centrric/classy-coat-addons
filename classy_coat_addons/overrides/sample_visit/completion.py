import frappe


def ensure_photo_before_completion(doc, method=None):
	if doc.status == "Completed" and not doc.sample_photo:
		frappe.throw("Sample Photo is required before marking this Sample Visit as Completed.")
