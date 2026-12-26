import json
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.aquaworld_ia.doctype.format_fiche.format_fiche import FormatFiche
from aquaworld_ia.documents_produit import formats as F, mise_en_page as M, structure as S


class TestFormat(unittest.TestCase):
	def test_aller_retour_sans_donnees_de_produit(self):
		valeurs = F.normaliser({"nom": "  Filtre ", "modele": "une_page", "plan": [" Usage "],
			"categories": [" Débit", "débit"], "regles": "Concis", "entete": "Officiel",
			"mise_en_page": {"qr_url": "https://exemple.invalid/a", "qr_legende": "Voir A", "qr_taille": 17,
				"photo_grande": "/files/a.jpg", "largeurs_photos": {"/files/a.jpg": 50}}})
		self.assertEqual(valeurs["mise_en_page"], M.normaliser({"modele": "une_page", "qr_taille": 17}))
		self.assertEqual(valeurs["plan"], [{"titre": "Usage", "sous": []}])
		self.assertEqual(valeurs["categories"], ["Débit"])
		self.assertEqual(F.valeurs_doc(frappe._dict(F.champs_doc(valeurs))), valeurs)

	def test_refus_et_valeurs_initiales(self):
		self.assertEqual(F.normaliser({"nom": "Test"})["categories"], list(S.CATEGORIES_DEFAUT))
		for v in ({"modele": "inconnu"}, {"actif": 2}, {"nom": " "}, {"plan": ["A", "A"]},
				{"mise_en_page": {"largeur_photo": 1}}, {"defaut": True}, {"categories": [{}]}):
			with self.subTest(v=v), self.assertRaises(ValueError):
				F.normaliser({"nom": "Test", **v})

	def test_controle_entete_et_refus_de_modification(self):
		doc = frappe._dict(F.champs_doc(F.normaliser({"nom": "F", "entete": "E"})))
		doc.update(is_new=Mock(return_value=True), flags=frappe._dict(nouveau_format=True))
		with patch("aquaworld_ia.documents_produit.entetes.instantane", side_effect=frappe.PermissionError), \
				self.assertRaises(frappe.PermissionError):
			FormatFiche.validate(doc)
		doc.is_new.return_value = False
		with patch.object(frappe, "throw", side_effect=ValueError), self.assertRaises(ValueError):
			FormatFiche.validate(doc)
