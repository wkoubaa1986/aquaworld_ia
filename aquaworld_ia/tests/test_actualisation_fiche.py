import json
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import actualisation as A, domaines as D, service, structure as S, variantes as V


class TestActualisation(unittest.TestCase):
	def setUp(self):
		self.avant = dict(article=dict(name="M", description="Modèle 5 bar"), variantes=[], sources=[],
			images=[dict(image="/files/vue.jpg", nom="test", hash="a", legende="Vue", article="")],
			redaction_agent=dict(justifications=[], auteur="agent"))
		self.ctx = S.contexte_version(deepcopy(self.avant))
		self.contenu = S.normaliser(dict(titre="Filtre", sections=[dict(titre="Usage", texte="Eau", source="Article M")],
			caracteristiques=[dict(nom="Test", valeur="5", unite="bar", source="Article M")], legendes=["Détail"]), self.avant)
		self.d = frappe._dict(name="D", article="M")
		self.docs = []
		self.creer("D", V.GENRE, self.contenu, self.avant)
		for module, nom, f in ((frappe, "has_permission", Mock()), (service, "dossier", Mock(return_value=self.d)),
				(service, "document", lambda nom, *a: next(v for v in self.docs if v.name == nom)),
				(service, "nouvelle_version", self.creer), (V, "mere_courante", lambda nom: self.docs[-1]),
				(A.redaction, "ouvrir", lambda code: (self.d, frappe._dict())),
				(A.redaction, "contexte_fiche", lambda d: self.ctx)):
			self.enterContext(patch.object(module, nom, f))

	def creer(self, d, genre, c, ctx, *a, **kw):
		v = frappe._dict(name=f"V{len(self.docs)}", dossier=d, statut="Brouillon", type_document=genre, langue="fr",
			empreinte_context=S.empreinte(S.contexte_version(ctx)), numero=len(self.docs)+1,
			contexte_json=json.dumps(ctx), contenu_json=json.dumps(c))
		self.docs.append(v)
		return v

	def test_presentation_simulation_rejeu_et_controles(self):
		self.ctx["mise_en_page"] = {"hauteur_photo": 40}
		self.docs[0].statut = "Validé"
		self.assertFalse(A.actualiser_fiche("M")["constats"])
		self.assertEqual(len(self.docs), 1)
		r = A.actualiser_fiche(document="V0", appliquer=1)
		self.assertEqual(r["domaines_repris"], ["mise_en_page"])
		self.assertFalse(r["appel_ia"])
		self.assertTrue(r["actualisation"].startswith("Présentation"))
		self.assertEqual(self.docs[1].contenu_json, self.docs[0].contenu_json)
		self.assertEqual(self.docs[1].statut, "Brouillon")
		self.assertTrue(A.actualiser_fiche(document="V0", appliquer=1)["identique"])
		self.assertEqual(len(self.docs), 2)
		self.ctx["images"][0]["legende"] = "Pompe 500 bar"
		self.assertIn("nombre_absent", [p["code"] for p in A.actualiser_fiche("M")["constats"]])

	def test_choix_des_domaines_et_conservation(self):
		self.ctx.update(mise_en_page={"modele": "une_page"}, consignes="À relire")
		self.ctx["images"][0].update(hash="b", legende="Nouvelle")
		r = A.actualiser_fiche("M", domaines=["photos"], appliquer=1)
		self.assertEqual(r["domaines_restants"], ["technique", "photos", "mise_en_page"])
		self.assertEqual(json.loads(self.docs[-1].contenu_json)["legendes"], ["Détail"])
		r = A.actualiser_fiche("M", domaines=["legendes", "presentation"], appliquer=1)
		self.assertEqual(r["domaines_restants"], ["technique"])
		self.assertEqual(json.loads(self.docs[-1].contenu_json)["legendes"], ["Nouvelle"])
		self.assertNotIn("consignes", json.loads(self.docs[-1].contexte_json))
		self.assertTrue(A.actualiser_fiche("M", appliquer=1)["identique"])

	def test_diagnostic_et_lignes_concernees(self):
		self.ctx["article"]["description"] = "autre"
		self.ctx["sources"] = [dict(fichier="a", hash="f")]
		self.ctx["variantes"] = [dict(name="A"), dict(name="B")]
		contenu = dict(self.contenu, sections=[dict(source="S1 p.2"), dict(source="Consignes")], gamme="Gamme")
		r = A.diagnostic(self.avant, self.ctx, contenu)
		self.assertEqual(r["lignes_touchees"], ["sections.0", "caracteristiques.0", "gamme"])
		self.assertEqual(r["nombres_gamme"], [2])
		self.assertEqual(r["domaines_modifies"], ["technique", "sources", "selection"])
		self.assertTrue(r["appel_ia"])
		self.assertTrue(A.actualiser_fiche("M", appliquer=1)["identique"])
		self.assertEqual(len(self.docs), 1)

	def test_suivi_et_droits(self):
		for valeur in (True, 2, "0"):
			with self.assertRaises(ValueError):
				A.actualiser_fiche("M", appliquer=valeur)
		with self.assertRaises(ValueError):
			A.actualiser_fiche("M", domaines=["technique"])
		with patch.object(frappe, "has_permission", side_effect=frappe.PermissionError), self.assertRaises(frappe.PermissionError):
			A.actualiser_fiche("M", appliquer=1)
		with patch.object(frappe, "get_list", return_value=self.docs):
			for changement in ({"nom": "autre"}, {"hash": "nouvelle"}):
				self.ctx["images"][0].update(changement)
				lecture = frappe._dict(self.docs[0])
				service.actualisations(self.d, [lecture], {V.GENRE: self.ctx})
				self.assertEqual(lecture.a_actualiser, "hash" in changement)
				self.assertEqual(lecture.domaines_modifies, D.modifications(self.avant, self.ctx))

	def test_suivi_ancien_doublon_file_et_nouvelle_presentation(self):
		self.avant["sources"] = [dict(fichier="/files/doc.pdf", hash="a"*32, nom="doc.pdf")]
		v = self.creer("D", V.GENRE, self.contenu, self.avant)
		self.ctx.update(sources=[dict(fichier="/files/doc.pdf", hash="b"*32, nom="doc.pdf")],
			mise_en_page={"hauteur_photo": 40})
		lecture = frappe._dict(v)
		lignes = [frappe._dict(file_name="doc.pdf", content_hash=h*32) for h in ("a", "b")]
		with patch.object(frappe, "get_list", return_value=[v]), patch.object(frappe, "get_all", return_value=lignes):
			service.actualisations(self.d, [lecture], {V.GENRE: self.ctx})
		self.assertEqual(lecture.domaines_modifies, ["mise_en_page"])
		self.assertFalse(lecture.appel_ia)
