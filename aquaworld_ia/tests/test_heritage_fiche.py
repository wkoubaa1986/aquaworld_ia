"""Preuves héritées et adaptations. Aucune confiance dans un verdict ou une source fournis par le client."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import frappe

from aquaworld_ia.documents_produit import confirmations as F, constats as K, diagnostic, service, structure as S
from aquaworld_ia.documents_produit import variantes as V


class TestHeritage(unittest.TestCase):
	def setUp(self):
		self.v = dict(name="A", item_name="Filtre", attributs=[dict(nom="Couleur", valeur="bleue")],
			description="Pression maximale 8 bar")
		self.ctx = dict(article=dict(name="M", description="Pression 5 bar"), variantes=[self.v], images=[],
			consignes="Débit de 45 litres", sources=[])
		self.m = S.normaliser(dict(titre="Filtre", sections=[dict(titre="Usage", texte="Eau", source="Article M")],
			caracteristiques=[dict(nom="Pression", valeur="5", unite="bar", source="Article M")]), self.ctx)
		self.mere = frappe._dict(name="M1", langue="fr", statut="Validé", dossier="D", type_document=V.GENRE)
		self.variante = frappe._dict(name="A1", variante="A", langue="fr", statut="Brouillon", dossier="D",
			version_mere="M1", type_document=V.GENRE)
		self.cv = V.contexte_variante(self.ctx, self.v, [], "M1", "spec")
		self.cv["fiche_variante"]["mere_validee"] = True
		self.preuves = []
		self.enterContext(patch.object(service, "document", return_value=self.mere))
		self.enterContext(patch.object(F, "actives", return_value=self.preuves))

	def examiner(self, c):
		self.mere.update(contexte_json=json.dumps(self.ctx), contenu_json=json.dumps(self.m))
		return K.examiner(c, self.cv, dossier="D")

	def test_reprise_justifiee_apres_deplacement_et_refus_si_source_changee(self):
		self.m["sections"][0]["texte"] = "Débit de 45 litres"
		self.ctx["redaction_agent"] = dict(justifications=[
			dict(endroit="sections.0", valeur="45", source="Consignes", raison="Débit annoncé")])
		c = deepcopy(self.m)
		c["sections"].insert(0, dict(titre="Configuration", texte="Bleue", source="Article A", article="A"))
		bilan = self.examiner(c)
		self.assertFalse(bilan["constats"])
		self.assertEqual(bilan["leves"][0]["endroit"], "sections.1")
		for changement in (dict(source="Article A"), dict(texte="Autre débit de 45 litres"), dict(titre="Autre")):
			autre = deepcopy(c)
			autre["sections"][1].update(changement)
			self.assertIn("nombre_absent", [p["code"] for p in self.examiner(autre)["constats"]])
		self.mere.statut = "Brouillon"
		self.assertIn("nombre_absent", [p["code"] for p in self.examiner(c)["constats"]])

	def test_preuve_active_seulement_et_portee_du_sigle(self):
		row = self.m["sections"][0]
		row.update(texte="Module NSF", source="Saisie manuelle")
		p = F.preuve(self.mere, "sections.0", row, row["source"], "test", "2026-12-26", "test", "écran")
		p.update(genre=F.CONFORMITE, sigle="NSF", objet="Composant", composant="Module")
		self.preuves.append(p)
		self.assertFalse(self.examiner(self.m)["constats"])
		autre = deepcopy(self.m)
		autre["sections"][0].update(texte="Produit NSF", article="A")
		self.assertIn("conformite_absente", [c["code"] for c in self.examiner(autre)["constats"]])
		p.update(article="B")
		self.assertIn("conformite_absente", [c["code"] for c in self.examiner(self.m)["constats"]])
		p.update(article="", etat=F.REMPLACE)
		self.assertIn("conformite_absente", [c["code"] for c in self.examiner(self.m)["constats"]])

	def test_priorite_et_proposition_de_confirmation(self):
		c = deepcopy(self.m)
		row = c["caracteristiques"][0]
		row.update(valeur="8", article="A")
		p = next(p for p in self.examiner(c)["constats"] if p["code"] == "contradiction_mere")
		self.assertEqual(p["gravite"], "bloquant")
		proposition, = F.propositions(self.variante, c, [p])
		issues = list(diagnostic.issues(self.variante, self.cv, p, proposition))
		self.assertEqual({i["action"] for i in issues}, {"citer", "confirmer", "ligne_mere", "relire", "corriger"})
		self.assertEqual(next(i for i in issues if i["action"] == "ligne_mere")["arguments"]["document"], "M1")
		self.assertEqual(proposition["article"], "A")
		row["source"] = "Article A"
		self.assertFalse(self.examiner(c)["constats"])
		row["valeur"] = "9"
		self.assertIn("contradiction_mere", [p["code"] for p in self.examiner(c)["constats"]])
		row["source"] = "Saisie manuelle"
		preuve = F.preuve(self.variante, "caracteristiques.0", row, row["source"], "test", "2026-12-26", "test", "écran")
		self.preuves.append(preuve)
		self.assertFalse(self.examiner(c)["constats"])
		preuve["article"] = ""
		self.assertEqual([p["code"] for p in self.examiner(c)["constats"]], ["contradiction_mere"])

	def test_valeur_textuelle_et_ajout_non_justifie(self):
		self.m["caracteristiques"][0].update(nom="Couleur", valeur="verte", unite="")
		c = deepcopy(self.m)
		c["caracteristiques"][0].update(valeur="bleue", source="Article A")
		self.assertFalse(self.examiner(c)["constats"])
		c["caracteristiques"][0].update(valeur="rouge")
		self.assertIn("contradiction_mere", [p["code"] for p in self.examiner(c)["constats"]])
		c["caracteristiques"][0].update(nom="Filtration", source="Article M")
		self.assertEqual([p["code"] for p in self.examiner(c)["constats"]], ["portee_source"])
