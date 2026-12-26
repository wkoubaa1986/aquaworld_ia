from frappe.model.document import Document


class DossierProduit(Document):
	def validate(self):
		from aquaworld_ia.documents_produit.contexte import valider_dossier

		valider_dossier(self)
		if self.get("variante_modele"):
			from aquaworld_ia.documents_produit.variantes import lire_modele

			lire_modele(self)

	def after_delete(self):
		# La suppression individuelle reste interdite par ConfirmationFicheProduit.on_trash.
		import frappe
		from aquaworld_ia.documents_produit.confirmations import TABLE

		frappe.db.delete(TABLE, {"dossier": self.name})
		frappe.db.delete("Rapport Lot Fiches", {"dossier": self.name})
