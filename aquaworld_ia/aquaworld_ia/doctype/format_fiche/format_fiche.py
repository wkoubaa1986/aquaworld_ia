import frappe
from frappe.model.document import Document

from aquaworld_ia.documents_produit import entetes, formats


class FormatFiche(Document):
	def autoname(self):
		self.name = f"{formats.nom_format(self.nom)} · v{self.version_format}"

	def validate(self):
		if not self.is_new() or not self.flags.nouveau_format:
			frappe.throw("Créez une nouvelle version depuis la bibliothèque de formats.")
		valeurs = formats.valeurs_doc(self)
		entetes.instantane(valeurs["entete"])
		self.update(formats.champs_doc(valeurs))

	def on_trash(self):
		frappe.throw("Conservez l’historique en créant une version inactive.")
