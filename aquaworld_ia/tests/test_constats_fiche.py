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

	def test_justification_document_et_page_reellement_relus(self):
		import pymupdf

		self.ctx["sources"] = [{"fichier": "doc", "pages": "2-3", "article": ""}]
		with pymupdf.open() as pdf:
			pdf.new_page().insert_text((20, 40), "500 L")
			pdf.new_page().insert_text((20, 40), "Pression 16 bar")
			pdf.new_page()
			octets = pdf.tobytes()
		c = S.normaliser(dict(titre="Filtre", sections=[self.ligne], resume="16 bar"), self.ctx)
		j = dict(endroit="resume", valeur="16", source="S1 p.2", raison="Pression nominale")
		with patch("aquaworld_ia.documents_produit.contexte.octets", return_value=octets) as lire:
			cache = {}
			for _ in range(2):
				r = K.examiner(c, self.ctx, justifications=[j], cache=cache)
				self.assertFalse(r["constats"])
				self.assertEqual(r["leves"][0]["justification"], j["raison"])
			lire.assert_called_once()
			for source in ("Article A", "S1 p.1", "S1 p.3", "S1 p.4", "S1 p.20", "S1 p.2 + 16"):
				self.assertTrue(K.examiner(c, self.ctx, justifications=[dict(j, source=source)])["constats"])
			self.ctx["sources"][0]["article"] = "A"
			self.assertTrue(K.examiner(c, self.ctx, justifications=[j])["constats"])
			self.ctx["sources"][0]["article"] = ""
			for page in (1, 2, 3):
				c["sections"][0].update(source=f"S1 p.{page}", texte="16 bar")
				resultat = K.verifier(c, self.ctx)
				self.assertEqual([p["code"] for p in resultat if p["endroit"] == "sections.0"],
					{1: ["source_inconnue", "nombre_absent"], 2: [], 3: ["source_scannee", "nombre_absent"]}[page])
				if page == 3:
					self.assertIn("16 de S1 p.3", resultat[-1]["solution"])

	def test_justification_par_consigne_et_fausse_resolution(self):
		c = S.normaliser(dict(titre="Filtre", sections=[dict(self.ligne, texte="120 L CE")],
			points_a_verifier=[], points_resolus=["120 confirmé"], constats=[]), self.ctx)
		j = dict(endroit="sections.0", valeur="120", source="Consignes", raison="Volume communiqué")
		self.assertEqual(len(K.verifier(c, self.ctx)), 2)
		for mauvaise in (dict(j, source="Article M"), dict(j, valeur="12"), dict(j, endroit="resume")):
			self.assertFalse(K.examiner(c, self.ctx, justifications=[mauvaise])["leves"])
		r = K.examiner(c, self.ctx, justifications=[j, dict(j, valeur="CE")])
		self.assertEqual([p["code"] for p in r["constats"]], ["conformite_absente"])
		self.assertEqual([p["valeur"] for p in r["leves"]], ["120"])

	def test_source_image_inexploitable_comme_preuve(self):
		self.ctx["sources"] = [{"article": "A", "fichier": "photo"}]
		r = self.verifier(dict(self.ligne, texte="99 W", source="S1 photo", article="A"))
		self.assertEqual({e[0] for e in r}, {"source_scannee", "nombre_absent"})
