"""Empreintes des fiches et compatibilité des instantanés existants."""

import unittest
from unittest.mock import patch

import frappe
from frappe.utils.file_manager import get_content_hash

from aquaworld_ia.documents_produit import contexte as C, structure as S


class TestFichier(unittest.TestCase):
	def test_doublons_dates_droits_et_octets(self):
		url = "/files/vue.png"
		blocs = [b"vue"]
		lignes = {nom: frappe._dict(file_url=url, name=nom, file_name=nom + ".png", content_hash=nom,
			file_size=3, modified=i, get_content=lambda: blocs[0]) for i, nom in enumerate("abc")}

		def liste(*args, **kw):
			ordre = kw.get("order_by")
			return sorted(lignes) if ordre == "name asc" else sorted(lignes, key=lambda n: -lignes[n].modified)

		doc = frappe._dict(images=[frappe._dict(image=url, article="", legende="Vue")])
		with patch.object(frappe, "get_all", liste), patch.object(frappe, "get_doc", lambda dt, n: lignes[n]), \
				patch.object(C, "_droit_de_lecture", lambda f: f.name != "a"):
			avant = C.images_contexte(doc)
			self.assertEqual(avant[0]["nom"], "b.png")
			self.assertEqual(avant[0]["hash"], get_content_hash(b"vue"))
			lignes["b"].modified = 9
			self.assertEqual(S.empreinte(avant), S.empreinte(C.images_contexte(doc)))
			blocs[0] = b"nouvelle vue"
			self.assertNotEqual(avant, C.images_contexte(doc))
