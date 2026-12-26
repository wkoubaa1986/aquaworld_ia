import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import lots_fiches as L
from aquaworld_ia.tests import test_actualisation_fiche as mere


class Actualiser(unittest.TestCase):
	def setUp(self):
		self.t = mere.TestActualisation()
		self.t.setUp()
		self.addCleanup(self.t.doCleanups)
		self.enterContext(patch.object(frappe, "session", frappe._dict(user="auteur")))
		self.article = self.enterContext(patch.object(L.C, "article_lisible"))
		self.commentaire = self.enterContext(patch.object(L, "commenter"))

	def test_reprise_et_suite(self):
		self.t.ctx["mise_en_page"] = {"hauteur_photo": 40}
		r = L.actualiser_fiche(code="M", domaines=["presentation"])
		self.assertEqual(len(self.t.docs), 1)
		self.assertEqual(r["suivant"], "actualiser_fiche")
		self.assertEqual(r["bloquants"], 0)
		self.commentaire.assert_not_called()
		for _ in range(2):
			b = L.actualiser_fiche(**r["suite"]["arguments"])
			self.assertEqual(b["suivant"], "apercu_fiche")
		self.assertEqual(len(self.t.docs), 2)
		self.commentaire.assert_called_once()

	def test_donnees_seules_et_droits(self):
		self.t.ctx["article"]["description"] = "Pompe"
		self.t.ctx["mise_en_page"] = {"hauteur_photo": 40}
		r = L.actualiser_fiche(document="V0", domaines=["donnees"], appliquer=1)
		self.assertFalse(r["pret_a_valider"])
		self.assertEqual(r["suivant"], "dossier_redaction")
		self.assertEqual(r["redaction"]["arguments"]["precedente"], "V0")
		self.assertEqual(len(self.t.docs), 1)
		self.article.return_value.check_permission.side_effect = frappe.PermissionError()
		with self.assertRaises(frappe.PermissionError):
			L.actualiser_fiche(code="M", appliquer=1)
