import json
import unittest
from unittest.mock import patch

import frappe

from aquaworld_ia.documents_produit import constats as K, heritage, service, structure as S, variantes as V


class SourcesHeritees(unittest.TestCase):
	def setUp(self):
		ctx = dict(article=dict(name="M"), variantes=[dict(name=a, item_name="Filtre", attributs=[]) for a in "AB"], images=[], sources=[])
		self.ctx = V.contexte_variante(ctx, ctx["variantes"][0], [], "M2", "spec")
		self.m = S.normaliser(dict(titre="Filtre", sections=[
			dict(titre="Pose", texte="PP 5 µm", source="Article M"),
			dict(titre="Pose", texte="ISO 77", source="Article B", article="B")]), ctx)
		self.mere = frappe._dict(name="M2", dossier="D", type_document=V.GENRE, langue="fr", statut="Validé",
			contexte_json=json.dumps(ctx))
		self.ancienne = frappe._dict(self.mere, name="DOC-P-1")
		self.enterContext(patch.object(service, "document", lambda n: self.mere if n == "M2" else self.ancienne))

	def verifier(self, ref, texte, titre="Pose"):
		self.mere.contenu_json = json.dumps(self.m)
		self.c = S.normaliser(dict(titre="Filtre", sections=[
			dict(titre=titre, texte=texte, article="A", source=ref)]), self.ctx)
		return K.examiner(self.c, self.ctx, dossier="D")["constats"]

	def test_meme_dossier_et_portee(self):
		for ref in ("DOC-P-1", "M2", V.SOURCE_PRODUIT):
			self.assertFalse(self.verifier(ref + " ; Article A", "Pose verticale, PP 5 µm"))
			points = self.verifier(ref + " ; Article A", "ISO 77")
			self.assertIn("conformite_absente", {p["code"] for p in points})
			self.assertIn("77", {p["valeur"] for p in points})
		self.ancienne.dossier = "autre"
		self.assertIn("source_inconnue", {p["code"] for p in self.verifier("DOC-P-1", "PP 5 µm")})
		self.mere.statut = "Brouillon"
		self.assertIn("source_inconnue", {p["code"] for p in self.verifier(V.SOURCE_PRODUIT, "PP 5 µm")})

	def test_sigle_identique_sans_extension(self):
		self.m["sections"][0]["texte"] = "Pompe NSF"
		self.assertFalse(self.verifier(V.SOURCE_PRODUIT, "Pompe NSF"))
		self.assertIn("conformite_absente", {p["code"] for p in self.verifier(V.SOURCE_PRODUIT, "Produit NSF")})

	def test_nombres_gardes_et_ajoutes(self):
		self.assertFalse(self.verifier("Article A", "Pose de PP 5 µm"))
		for source in ("Article A", "Article A ; Fiche du produit"):
			points = self.verifier(source, "PP 5 µm et 8 µm")
			self.assertEqual([p["valeur"] for p in points if p["code"] == "nombre_absent"], ["8"])
			self.assertIn("contradiction_mere", {p["code"] for p in points})
		self.assertIn("nombre_absent", {p["code"] for p in self.verifier("Article A", "PP 5 µm", "Autre")})

	def test_reference_stable_a_la_synchronisation(self):
		self.verifier("DOC-P-1 ; Article A", "PP 5 µm")
		nouveau, _ = heritage.reprendre(self.c, self.ctx, "M2", self.m, self.m, dossier="D")
		self.assertEqual(nouveau["sections"][0]["source"], "Fiche du produit ; Article A")

	def test_connaissances_sans_preuve(self):
		ref = V.SOURCE_CONNAISSANCES
		points = self.verifier(ref, "Conseil", "Option")
		self.assertFalse(K.trier(points)[0])
		self.assertIn("connaissances générales", K.note(points))
		self.assertEqual(K.avertissements_ecran("D", self.c, self.ctx), points)
		points = self.verifier(ref, "CE, NSF, RoHS, 5 µm")
		self.assertEqual([p["valeur"] for p in points if p["code"] == "conformite_absente"], ["CE", "NSF", "RoHS"])
		self.assertIn("nombre_absent", {p["code"] for p in points})
		self.assertEqual(K._sources("sections.0", ref, "M", "M", {}, {}, [])[1][0]["code"], "source_inconnue")
