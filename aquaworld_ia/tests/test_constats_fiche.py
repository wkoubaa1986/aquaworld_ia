import unittest
from unittest.mock import patch

from aquaworld_ia.documents_produit import constats as K, formats, plan, structure as S


class TestConstats(unittest.TestCase):
	def setUp(self):
		self.ctx = {"article": {"name": "M", "description": "10,5 bar. ISO 9001"},
			"variantes": [{"name": "A", "item_name": "Bleu", "attributs": [], "description": "45 W"},
				{"name": "AB", "item_name": "Vert", "attributs": [], "description": "72 W NSF"}],
			"images": [], "sources": [], "consignes": "Capacité 120 L. CE"}
		self.ligne = dict(titre="Usage", texte="Eau", source="Article M")

	def verifier(self, ligne=None, **champs):
		c = S.normaliser(dict(titre="Filtre", sections=[self.ligne if ligne is None else ligne], **champs), self.ctx)
		r = K.verifier(c, self.ctx)
		for p in r:
			self.assertTrue(all(k in p for k in ("code", "endroit", "valeur", "raison", "solution")))
		return {(p["code"], p["endroit"], p["valeur"]) for p in r}

	def test_portee_et_reference_exacte(self):
		r = self.verifier(dict(self.ligne, texte="72 W NSF", source="Article AB", article="A"))
		self.assertEqual({x[0] for x in r}, {"portee_source", "nombre_absent", "conformite_absente"})
		self.assertFalse(self.verifier(dict(self.ligne, texte="72 W NSF", source="Article AB", article="AB")))
		self.assertTrue(self.verifier(dict(self.ligne, source="Article M inventé")))
		self.assertTrue(self.verifier(dict(self.ligne, source="Article A")))
		self.assertTrue(self.verifier(dict(self.ligne, source="Article M ; intrus")))
		self.assertFalse(self.verifier(dict(self.ligne, texte="ISO 9001 à 10.5 bar")))

	def test_elements_hors_texte(self):
		self.ctx["images"] = [{"legende": "FDA"}]
		ligne = dict(self.ligne, tableau=[["Débit"], ["789"]], graphe={"categories": ["A"], "series": [{"valeurs": [0]}]})
		r = self.verifier(ligne, points_cles=["100 bar"], sous_titre="RoHS", resume="72 W", gamme="2 modèles",
			caracteristiques=[{"nom": "Pression", "valeur": "42", "unite": "bar", "source": "Article M"}])
		self.assertEqual({x[2] for x in r}, {"789", "0", "100", "RoHS", "FDA", "72", "2", "42"})

	def test_consigne_et_plan(self):
		self.assertFalse(self.verifier(dict(self.ligne, source="Consignes", texte="120 L")))
		self.assertIn(("conformite_absente", "sections.0", "CE"),
			self.verifier(dict(self.ligne, source="Consignes", texte="CE")))
		self.ctx["plan"] = plan.normaliser(["Usage", "Installation"])
		self.assertEqual({x[0] for x in self.verifier()}, {"plan"})

	def test_format_et_pages(self):
		f = dict(formats.normaliser({"nom": "Court", "modele": "une_page", "categories": ["Pompe"]}), id="Court")
		self.ctx.update(format_fiche={"id": f["id"]}, mise_en_page=f["mise_en_page"])
		with patch.object(formats, "lire", return_value=f):
			c = S.normaliser({"titre": "Filtre", "sections": [self.ligne]}, self.ctx)
			self.assertFalse(K.verifier(c, self.ctx))
			self.assertEqual(K.verifier(c, self.ctx, pages=2)[0]["code"], "format")
			self.assertTrue(self.verifier(caracteristiques=[dict(nom="Filtre", categorie="Hors", source="Article M")]))
