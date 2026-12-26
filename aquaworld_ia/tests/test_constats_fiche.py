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
		self.ici = self.enterContext(patch("aquaworld_ia.documents_produit.contexte.produit_ici", return_value=False))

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
		r = self.verifier(ligne, points_cles=["100 bar"], sous_titre="RoHS", resume="72 W", gamme="13 modèles",
			caracteristiques=[{"nom": "Pression", "valeur": "42", "unite": "bar", "source": "Article M"}])
		self.assertEqual({x[2] for x in r}, {"789", "0", "100", "RoHS", "FDA", "72", "13", "42"})

	def test_noms_des_photos_sans_extension_ni_affirmation_ni_preuve(self):
		acc, pack = "SP-M-AJ-6-UA-SM-Acc", "SP-P-V-6-UA-SM-Pack"
		self.ctx["images"] = [{"nom": acc + ".jpg"}, {"image": "/files/" + pack + ".png"}]
		self.ctx["article"]["description"] = "Accessoires " + acc
		self.assertFalse(self.verifier(legendes=[acc, pack]))
		self.assertFalse(self.verifier(legendes=[acc + ".jpg", pack + ".png"]))
		self.assertEqual(self.verifier(legendes=[acc + " à 6 bar", pack], resume="6 bar"),
			{("nombre_absent", "legendes.0", "6"), ("nombre_absent", "resume", "6")})
		self.assertTrue(self.verifier(legendes=[acc.replace("6", "7"), pack]))

	def test_nom_de_photo_numerique_ne_masque_pas_une_mesure(self):
		self.ctx["images"] = [{"nom": "6.jpg", "legende": "6"}]
		self.assertFalse(self.verifier(legendes=["6"]))
		r = self.verifier(legendes=["6 bar"], resume="6 V",
			caracteristiques=[dict(nom="Pression", valeur="6", unite="bar", source="Article M")])
		self.assertEqual(r, {("nombre_absent", k, "6") for k in ("legendes.0", "resume", "caracteristiques.0")})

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

	def test_notre_propre_pdf_ne_prouve_rien(self):
		"""Relecture du 26/12/2026 : le PDF d'un brouillon de l'agent, mis en source, levait « nombre absent »."""
		self.ctx["sources"] = [{"fichier": "/private/files/fiche.pdf", "pages": "1", "article": ""}]
		self.ici.return_value = True
		c = S.normaliser(dict(titre="Filtre", sections=[dict(self.ligne, texte="11400 bar", source="S1 p.1")]), self.ctx)
		j = dict(endroit="sections.0", valeur="11400", source="S1 p.1", raison="Vu dans la fiche")
		with patch("aquaworld_ia.documents_produit.contexte.octets") as lire:
			r = K.examiner(c, self.ctx, justifications=[j])
			lire.assert_not_called()
		self.assertEqual([p["code"] for p in r["constats"]], ["source_interne", "nombre_absent"])
		self.assertFalse(r["leves"])

	def test_rubrique_des_specificites_hors_du_plan(self):
		"""La rubrique que le serveur ajoute lui-même à une variante n'est pas un écart au plan ; une autre, si."""
		from aquaworld_ia.documents_produit import variantes as V

		self.ctx["plan"] = plan.normaliser(["Usage"])
		sections = [dict(self.ligne, titre=V.TITRE_SPECIFICITES), self.ligne]
		codes = lambda s: {p["code"] for p in K.verifier(S.normaliser(dict(titre="Filtre", sections=s), self.ctx), self.ctx)}
		self.assertIn("plan", codes(sections))                       # la fiche du produit
		self.ctx["variante"] = "A"
		self.assertFalse(codes(sections) & {"plan", "ordre_plan"})
		self.assertIn("plan", codes([dict(self.ligne, titre="Intrus"), self.ligne]))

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

	def test_calcul_issu_du_dossier_seulement(self):
		for a, valeur in zip(self.ctx["variantes"], ("Simple 5 Stages", "UV 8 Stages")):
			a["attributs"] = [dict(nom="Filtration", valeur=valeur)]
		self.assertFalse(self.verifier(gamme="2 modèles de 5 à 8 étapes"))
		self.assertEqual(self.verifier(gamme="6 étapes"), {("nombre_absent", "gamme", "6")})
		self.assertEqual(self.verifier(resume="8 étapes"), {("nombre_absent", "resume", "8")})
		self.assertFalse(self.verifier(dict(self.ligne, texte="8 étapes", source="Calcul ERPNext")))
		self.assertTrue(self.verifier(dict(self.ligne, texte="8 étapes")))
		self.assertEqual(self.verifier(dict(self.ligne, texte="CE", source="Calcul ERPNext")),
			{("conformite_absente", "sections.0", "CE")})
		j = dict(endroit="resume", valeur="8", source="Calcul ERPNext", raison="Présumé")
		c = S.normaliser(dict(titre="Filtre", sections=[self.ligne], resume="8 W"), self.ctx)
		self.assertFalse(K.examiner(c, self.ctx, justifications=[j])["leves"])

	def test_references_fichiers_et_rangs_ne_sont_ni_valeurs_ni_preuves(self):
		for t in ("PJ_2026-03.pdf",
				"« Vue de la pompe 2026 03.jpg »", "Étape 3 : rincer", "3.", "31) Laver", "étape n° 4"):
			with self.subTest(t=t):
				self.assertFalse(K.nombres(t))
		self.assertEqual(K.nombres("Étape 3 : 5 étapes à 14 bar.\n2) -6,5 °C et 75GPD. 1/4"), {5, 14, -6.5, 75, 1, 4})
		self.assertEqual(K.nombres("1 234,5 L, 3.2 G, 125 mm, 24V, 350–500 W"), {1234.5, 3.2, 125, 24, 350, 500})
		self.ctx["variantes"].append(dict(name="AP-M-AJ-8-MAUA-SM", item_name="Filtre", attributs=[]))
		self.ctx["article"]["description"] = "Pompe-001.jpg et AP-M-AJ-8-MAUA-SM"
		self.assertFalse(self.verifier(dict(self.ligne, texte="Article AP-M-AJ-8-MAUA-SM")))
		self.assertEqual(self.verifier(dict(self.ligne, texte="Étape 3 : 8 étapes")),
			{("nombre_absent", "sections.0", "8")})

	def test_les_references_inconnues_restent_controlees(self):
		for t, attendus in (("ABC123", {123}), ("PFC-1812-75G", {1812, 75}), ("3012-400", {3012, 400}),
				("Moteur DC24V", {24}), ("Alimentation AC220V 50Hz", {220, 50}), ("Indice IP65", {65}),
				("Raccords PN16 DN20", {16, 20}), ("Lampe UV254 de 11W", {254, 11}),
				("Membrane 1812-75GPD", {1812, 75}), ("Débit 2000-250 L/h", {2000, 250}),
				("Filtre PP5 puis GAC10", {5, 10})):
			with self.subTest(t=t):
				self.assertEqual(K.nombres(t), attendus)
				self.ctx["article"]["description"] = ""
				self.assertEqual({int(p[2]) for p in self.verifier(dict(self.ligne, texte=t))}, attendus)
				self.ctx["article"]["description"] = t.lower()
				self.assertFalse(self.verifier(dict(self.ligne, texte=t)))
		self.ctx["article"]["description"] = "AC220V IP65"
		self.assertFalse(self.verifier(dict(self.ligne, texte="220 V")))
		self.assertEqual(self.verifier(dict(self.ligne, texte="IP68")), {("nombre_absent", "sections.0", "68")})
		for valeur in ("IP650", "IP65.jpg", "IP65 photo 2026.pdf"):
			self.ctx["article"]["description"] = "« " + valeur + " »"
			self.assertTrue(self.verifier(dict(self.ligne, texte="IP65")))
		self.ctx["variantes"][0]["description"] = "IP65"
		self.assertTrue(self.verifier(dict(self.ligne, texte="IP65", source="Article A", article="AB")))

	def test_identifiants_des_donnees_uniquement_et_des_deux_cotes(self):
		self.ctx["article"].update(supplier_part_no="ABC123", manufacturer_part_no="PFC-1812-75G")
		self.ctx["sources"] = [dict(nom="Source 312 version 4.abc", fichier="/files/a.abc")]
		self.ctx.update(dossier="DPR-2026-00015", document="DOC-P-2026-00013")
		texte = "ABC123 PFC-1812-75G DPR-2026-00015 DOC-P-2026-00013 Source 312 version 4.abc"
		self.assertFalse(self.verifier(dict(self.ligne, texte=texte)))
		self.ctx["article"]["description"] = texte
		self.assertFalse(K.donnees(self.ctx)["Article M"]["nombres"])
		self.assertTrue(self.verifier(dict(self.ligne, texte="75 GPD")))
		self.assertTrue(self.verifier(dict(self.ligne, texte="DOC-P-2026-00014")))
		self.assertTrue(self.verifier(dict(self.ligne, texte="ABC1234")))
