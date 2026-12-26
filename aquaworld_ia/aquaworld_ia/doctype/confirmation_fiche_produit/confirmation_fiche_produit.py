"""Journal du dossier. Seuls la reprise et le geste de confirmation peuvent l'alimenter."""

import frappe
from frappe.model.document import Document

_INTERNE = object()


class ConfirmationFicheProduit(Document):
	def validate(self):
		if not self.is_new() or self.flags.confirmation_interne is not _INTERNE:
			raise frappe.PermissionError("Utilisez la confirmation dans Documents produit.")

	def on_trash(self):
		raise frappe.PermissionError("Les confirmations restent dans l’historique du dossier.")
