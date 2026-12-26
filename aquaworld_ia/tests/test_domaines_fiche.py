"""Empreintes des fiches et compatibilité des instantanés existants."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import frappe
from frappe.utils.file_manager import get_content_hash

from aquaworld_ia.documents_produit import contexte as C, domaines as D, structure as S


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


class TestDomaines(unittest.TestCase):
	def setUp(self):
		self.ctx = dict(article=dict(name="M", description="texte"), variantes=[dict(name="V", item_name="V", attributs=[])],
			images=[dict(image="/files/vue.png", hash="octets", nom="vue.png", legende="Vue")],
			sources=[dict(fichier="/files/doc.pdf", hash="texte", nom="doc.pdf", pages="2")])
		self.c = S.normaliser(dict(titre="Fiche", sections=[dict(titre="Usage", texte="Eau", source="Article M")]), self.ctx)

	def test_classement_du_contexte_reel_et_des_champs_normalises(self):
		from aquaworld_ia.documents_produit import marques, mise_en_page, plan, variantes as V

		d = frappe._dict(article="M", images=[], sources=[], variantes=[], connaissances_generales=1,
			marque_document="Marque", logo_marque_avec_entete=1, entete="En-tête", plans={"fiche": ["Usage"]},
			mises_en_page={"fiche": {"hauteur_photo": 40}}, format_fiche="F")
		with patch.object(C, "article_lisible"), patch.object(C, "info_article", return_value=self.ctx["article"]), \
				patch.object(marques, "logo", return_value=dict(logo="url", logo_hash="octets")), \
				patch("aquaworld_ia.documents_produit.entetes.instantane", return_value={"nom": "En-tête"}), \
				patch("aquaworld_ia.documents_produit.formats.reference", return_value={"id": "F"}):
			ctx = mise_en_page.appliquer(plan.appliquer(C.contexte(d), d, V.GENRE), d, V.GENRE)
		for cas in (ctx, V.contexte_variante(ctx, self.ctx["variantes"][0], [], "M1", "spec")):
			self.assertFalse(set(S.contexte_version(cas)) - D.CLASSEMENT["contexte"].keys())
			self.assertEqual(set(D.empreintes(cas, self.c)), set(D.DOMAINES))
		self.assertFalse(self.c.keys() - D.CLASSEMENT["contenu"].keys())
		for ctx, contenu in [(dict(ctx, nouvelle_cle=1), self.c), (ctx, dict(self.c, nouvelle_cle=1)),
				(ctx, dict(self.c, sections=[dict(nouvelle_cle=1)]))]:
			with self.assertRaisesRegex(ValueError, "nouvelle_cle"):
				D.empreintes(ctx, contenu)

	def test_un_seul_domaine_par_modification(self):
		avant = D.empreintes(self.ctx, self.c)
		for chemin, domaine in [
			(("article", "description"), "technique"), (("variantes", 0, "item_name"), "technique"),
			(("sources", 0, "pages"), "sources"), (("sources", 0, "hash"), "sources"),
			(("images", 0, "image"), "photos"), (("images", 0, "hash"), "photos"),
			(("images", 0, "nom"), None), (("sources", 0, "nom"), None), (("logo",), "mise_en_page"),
			(("sections", 0, "source"), "sources"), (("sections", 0, "texte"), "technique"),
			(("sections", 0, "saut_page"), "mise_en_page"), (("legendes", 0), "photos")]:
			ctx, contenu = deepcopy((self.ctx, self.c))
			S.poser_chemin(contenu if chemin[0] in ("sections", "legendes") else ctx, chemin, "modifié")
			apres = D.empreintes(ctx, contenu)
			self.assertEqual([k for k in avant if avant[k] != apres[k]], [domaine] if domaine else [], chemin)
		ctx = dict(self.ctx, redaction_agent={"justifications": [{"endroit": "sections.0"}]})
		self.assertNotEqual(avant["sources"], D.empreintes(ctx, self.c)["sources"])
		ctx["variantes"] = self.ctx["variantes"] + [{"name": "W"}]
		self.assertEqual(D.modifications(ctx, dict(ctx, variantes=ctx["variantes"][::-1])), ["selection"])

	def test_ancienne_version_et_report(self):
		from aquaworld_ia.documents_produit import report

		v = frappe._dict(name="F", dossier="D", contexte_json=json.dumps(self.ctx), contenu_json=json.dumps(self.c),
			empreinte_context=S.empreinte(self.ctx), variante=None, version_mere=None, source_fr=None)
		attendu = D.lire(v)
		v.empreintes_domaines = json.dumps(attendu)
		self.assertEqual(D.lire(v), attendu)
		autre = deepcopy(self.ctx)
		autre["images"][0]["nom"] = "autre.png"
		self.assertTrue(D.a_jour(v, autre))
		autre["images"][0]["hash"] = "différent"
		self.assertFalse(D.a_jour(v, autre))
		transmis = report._version(report._extraire(v, report.VERSION), {}, {"F": "F2", "D": "D2"},
			{"/files/vue.png": "/files/autre.png", "/files/doc.pdf": "/files/doc.pdf"})
		self.assertNotEqual(transmis["empreintes_domaines"]["photos"], attendu["photos"])
		self.assertEqual(transmis["empreintes_domaines"], D.empreintes(transmis["contexte_json"], self.c))

	def test_ancienne_somme_file_ambiguë_exige_les_deux_lignes(self):
		url = "/files/vue.png"
		ancien = dict(nom="autre.png", hash="a"*32, image=url, legende="autre")
		nouveau = dict(nom="vue.png", hash="b"*32, image=url, legende="vue")
		ctx = dict(variante="V", images=[ancien])
		cible = dict(variante="V", images=[nouveau])
		lignes = [frappe._dict(file_name=r["nom"], content_hash=r["hash"]) for r in (ancien, nouveau)]
		with patch.object(frappe, "get_all", return_value=lignes):
			self.assertFalse(D.modifications(C.comparer_fichiers(ctx, cible, True), cible))
			self.assertTrue(D.modifications(C.comparer_fichiers(ctx, cible, False), cible))
			lignes.pop()
			self.assertTrue(D.modifications(C.comparer_fichiers(ctx, cible, True), cible))
		self.assertEqual(ancien["hash"], "a"*32)
