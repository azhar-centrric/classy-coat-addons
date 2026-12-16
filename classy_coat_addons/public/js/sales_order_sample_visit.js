frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) {
			return;
		}

		frm.add_custom_button("Assign Sample Visit", () => {
			if (!frm.doc.project) {
				frappe.msgprint("Link a Project to this Sales Order before assigning a Sample Visit.");
				return;
			}

			frappe.new_doc("Sample Visit", {
				sales_order: frm.doc.name,
			});
		});
	},
});
