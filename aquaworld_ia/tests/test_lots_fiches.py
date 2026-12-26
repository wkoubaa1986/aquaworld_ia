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


class Synchroniser(unittest.TestCase):
	def setUp(self):
		from aquaworld_ia.tests import test_synchronisation_fiches as sync

		self.t = sync.TestSynchronisation()
		self.t.setUp()
		self.addCleanup(self.t.doCleanups)
		self.t.nouvelle()
		self.commenter = self.enterContext(patch.object(L, "commenter"))
		self.enterContext(patch.object(frappe, "session", frappe._dict(user="auteur")))
		self.enterContext(patch.object(frappe, "get_doc", return_value=Mock(name="R")))
		self.enterContext(patch.object(L.R, "conserver"))
		self.enterContext(patch.object(L.constats, "recalculer", return_value={"constats": []}))

	def test_simulation_sans_ecriture_rejeu_et_reprise(self):
		r = L.synchroniser_variantes("M", [])
		self.assertEqual(r["classes"], {"rattachement": 3})
		self.assertEqual(r["suivant"], L.SYNC)
		self.commenter.assert_not_called()
		frappe.get_doc.assert_not_called()
		with patch.object(L.Y.service, "nouvelle_version", side_effect=lambda *a, **kw:
				self.t.creer(*a, **kw) if kw["variante"] != "B" else self.refuser()):
			r = L.synchroniser_variantes(**r["suite"]["arguments"])
		self.assertEqual(r["succes"], ["A", "C"])
		self.assertEqual(r["echecs"][0]["code"], "B")
		r = L.synchroniser_variantes("M", appliquer=1)
		self.assertEqual(r["succes"], ["B"])
		r = L.synchroniser_variantes("M", appliquer=1)
		self.assertEqual(r["classes"], {"a_jour": 3})
		self.assertEqual(r["suivant"], "valider_fiches_lot")
		self.assertEqual(r["suite"]["arguments"]["toutes"], 1)

	def refuser(self):
		raise frappe.PermissionError()

	def test_file_longue_et_verrou(self):
		with patch.object(L, "SEUIL_SYNC", 2), patch.object(L.service, "programmer", return_value="token") as file:
			r = L.synchroniser_variantes("M", appliquer=1)
			self.assertEqual(r["suivant"], "suivre_lot_fiches")
			file.assert_called_once()
			self.commenter.assert_not_called()
		with patch.object(L.R, "occupe", return_value=True), patch.object(L.R, "dernier", return_value=None):
			with self.assertRaisesRegex(ValueError, "traitement"):
				L.synchroniser_variantes("M", appliquer=1)
