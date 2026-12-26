import frappe
from frappe.model.document import Document


class RapportLotFiches(Document):
	def validate(self):
		if not self.flags.rapport_interne:
			raise frappe.PermissionError()
