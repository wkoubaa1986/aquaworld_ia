import json
import unittest
from unittest.mock import Mock, patch

import frappe
import pymupdf

from aquaworld_ia.documents_produit import apercu as A, contexte as C, redaction, service, structure as S
from aquaworld_ia.documents_produit import traitement, variantes as V


class TestApercu(unittest.TestCase):
	def setUp(self):
		self.d = frappe._dict(article="A", images=[], variantes=[], sources=[], insert=Mock(), save=Mock())
		self.a = frappe._dict(name="A", item_name="Filtre", attributes=[])
		self.ctx = {"article": C.info_article(self.a), "variantes": [], "images": [], "sources": []}
		self.c = {"titre": "A — Filtre", "resume": "Produit", "points_cles": ["Compact"]}
		self.v = frappe._dict(name="F", dossier="D", type_document=V.GENRE, langue="fr", rtl=0, numero=1, statut="Brouillon",
			contexte_json=json.dumps(self.ctx), contenu_json=json.dumps(S.normaliser(self.c, self.ctx)))
		self.enterContext(patch.object(redaction, "ouvrir", return_value=(self.d, self.a)))
		self.enterContext(patch.object(redaction, "contexte_fiche", return_value=self.ctx))
		self.enterContext(patch.object(service, "document", return_value=self.v))
		self.enterContext(patch.object(service, "dossier", return_value=self.d))
		self.enterContext(patch.object(C, "article_lisible", return_value=self.a))
		self.enterContext(patch.object(traitement, "chat_json", side_effect=AssertionError))
		self.enterContext(patch.object(service, "nouvelle_version", side_effect=AssertionError))

	def tearDown(self):
		self.d.insert.assert_not_called()
		self.d.save.assert_not_called()

	def test_deux_vraies_compositions_et_empreinte_stable(self):
		infos, pages, total = A.apercu_fiche(code="A", contenu=self.c)
		self.assertEqual(total, 2)
		self.assertEqual([x["modele"] for x in infos["compositions"]], ["", "une_page"])
		for legende, b in pages:
			self.assertIn("p.1", legende)
			self.assertGreater(pymupdf.Pixmap(b).height, 900)
		self.assertEqual(infos["empreinte"], infos["compositions"][0]["empreinte"])
		enregistre = A.apercu_fiche(document="F", modele="actuel")[0]
		self.assertEqual(infos["empreinte"], enregistre["empreinte"])
		modifie = A.apercu_fiche(document="F", contenu=dict(self.c, points_a_verifier=["Contrôle"]), modele="actuel")[0]
		self.assertNotEqual(infos["empreinte"], modifie["empreinte"])
		self.d.mises_en_page = {"fiche": {"couleur": "#224433"}}
		change = A.apercu_fiche(document="F", modele="actuel")[0]
		self.assertNotEqual(change["empreinte"], enregistre["empreinte"])

	def test_variante_sans_mere_ni_dossier(self):
		self.a.update(name="V", variant_of="A")
		self.d.mises_en_page = {"fiche": {"modele": "une_page"}, "variante": {"hauteur_photo": 42}}
		with patch.object(A.medias, "photos", return_value={"V": []}):
			infos, pages, _ = A.apercu_fiche(code="V", contenu=dict(self.c, titre="V — Filtre"), modele="une_page")
			self.assertEqual(infos["code"], "V")
			self.assertEqual(infos["compositions"][0]["pages"], 1)
			self.assertTrue(next(pages)[1])
			self.assertEqual(infos["modele_dossier"], "")
			actuel = A.apercu_fiche(code="V", contenu=dict(self.c, titre="V — Filtre"), modele="actuel")[0]
			self.assertEqual(actuel["compositions"][0]["modele"], "")
			self.assertIsNotNone(actuel["empreinte"])

	def test_version_langue_et_pagination(self):
		self.v.langue, self.v.rtl = "ar", 1
		self.d.mises_en_page = {"fiche": {"modele": "une_page"}}
		infos, pages, total = A.apercu_fiche(document="F", debut=1)
		self.assertEqual(len(list(pages)), total - 1)
		self.assertEqual(infos["compositions"][1]["modele"], "")
		self.assertIn("langue", infos["compositions"][1]["alerte"])
		self.assertEqual(infos["empreinte"], infos["compositions"][1]["empreinte"])
		with self.assertRaisesRegex(ValueError, "changé"):
			A.apercu_fiche(document="F", modele="actuel", empreinte_attendue="périmée")

	def test_refus_sans_composition(self):
		with patch.object(A.service, "composer_apercu") as composer:
			for args in ({}, {"document": "F", "code": "V"}, {"code": "V"}, {"document": "F", "modele": "x"},
					{"document": "F", "debut": -1}, {"document": "F", "contenu": {}}):
				with self.assertRaises(ValueError):
					A.apercu_fiche(**args)
			self.v.type_document = S.TYPES[1]
			with self.assertRaises(ValueError):
				A.apercu_fiche(document="F")
			composer.assert_not_called()
		with patch.object(C, "fichier_lisible", side_effect=frappe.PermissionError), self.assertRaises(frappe.PermissionError):
			A.apercu_fiche(code="A", contenu=dict(self.c, sections=[{"image": "/private/files/x.png"}]))
