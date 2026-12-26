import copy
import json
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import agent, apercu, latex, redaction, service, structure as S
from aquaworld_ia.documents_produit import traduction_agent as T, traitement, validation_agent, variantes as V


class TestTraductionAgent(unittest.TestCase):
	def setUp(self):
		self.d = frappe._dict(article="PRO", name="D", sources=[], images=[], variantes=[])
		self.ctx = dict(article=dict(name="PRO", item_name="Produit"), variantes=[], images=[], sources=[])
		self.fr = S.normaliser(dict(titre="Manuel PRO", sections=[
			dict(titre="Sécurité", texte="Attention ! Ne jamais ouvrir.", source="Consignes"),
			dict(titre="Description", texte="## Mesures\nEssai X-45 de 2 bar et 3 V.", source="Article PRO",
				tableau=[["Volume"], ["5 L"]])], caracteristiques=[
				dict(nom="Longueur", valeur="5", unite="mm", source="Article PRO")]), self.ctx)
		self.en = copy.deepcopy(self.fr)
		self.en["titre"] = "PRO Guide"
		self.en["sections"][0]["titre"] = "Safety"
		self.en["sections"][1]["texte"] = "## Measurements\nTest X-45 at 2 bar and 3 V."
		self.en["caracteristiques"][0]["nom"] = "Length"
		self.source = frappe._dict(name="FR", dossier="D", langue="fr", statut="Validé", type_document=S.TYPES[1],
			empreinte_context=S.empreinte(self.ctx), contexte_json=json.dumps(self.ctx), contenu_json=json.dumps(self.fr))
		self.docs = {"FR": self.source}
		for module, nom, valeur in (
			(frappe, "session", frappe._dict(user="auteur")), (frappe, "db", Mock()), (frappe, "get_doc", self.creer),
			(frappe, "has_permission", Mock()), (frappe, "get_all", self.liste),
			(service, "dossier", Mock(return_value=self.d)), (service, "document", lambda nom, *a: self.docs[nom]),
			(service, "presentation_actuelle", lambda ctx, *a: ctx),
			(redaction, "ouvrir", Mock(return_value=(self.d, frappe._dict(name="PRO")))),
			(redaction, "contexte_document", Mock(return_value=self.ctx)), (V, "mere_courante", Mock(return_value=self.source)),
			(validation_agent, "now_datetime", Mock(return_value="date")),
			(latex, "save_file", Mock(return_value=frappe._dict(file_url="/private/files/test.pdf"))),
			(V, "joindre_pdf_article", Mock(side_effect=AssertionError)), (traitement, "traduire", Mock(side_effect=AssertionError)),
			(traitement, "chat_json", Mock(side_effect=AssertionError)), (V.O, "lire_manquantes", Mock(side_effect=AssertionError)),
		):
			self.enterContext(patch.object(module, nom, valeur))
		frappe.db.sql.return_value = [(0,)]
		frappe.db.get_value.return_value = None

	def creer(self, obj):
		v = frappe._dict(obj, name=f"DOC-{len(self.docs)}", flags=frappe._dict(), check_permission=Mock(),
			save=Mock(), add_comment=Mock())
		v.insert = lambda: self.docs.update({v.name: v})
		return v

	def liste(self, dt, filters, **kw):
		return [v for v in reversed(list(self.docs.values())) if v.langue == filters["langue"]][:1]

	def test_contrat_de_traduction_et_alertes(self):
		self.assertEqual(T.verifier(self.en, self.fr, self.ctx), self.en)
		for chemin, valeur in [
			(("sections", 0, "source"), "Article PRO"), (("sections", 0, "texte"), "Attention ! Ouvrir."),
			(("sections", 0, "texte"), "Safe"), (("sections", 1, "tableau", 1, 0), "5 ml"),
			(("sections", 1, "texte"), "## Metrics\nTest Y-45 at 2 bar and 3 V."),
			(("sections", 1, "texte"), "## Metrics\nTest X-45 at 3 bar and 2 V."),
			(("sections", 1, "texte"), "Metrics\nTest X-45 at 2 bar and 3 V."),
			(("titre",), "Guide"), (("sections",), []), (("caracteristiques", 0, "unite"), "cm"),
			(("sections", 0, "article"), "PRO"), (("libelles", "version"), ""),
		]:
			mauvais = copy.deepcopy(self.en)
			S.poser_chemin(mauvais, chemin, valeur)
			with self.subTest(chemin=chemin, valeur=valeur), self.assertRaises(ValueError):
				T.verifier(mauvais, self.fr, self.ctx)

	def test_reference_courte_dans_un_mot(self):
		self.ctx["article"]["name"] = "M"
		self.fr["titre"] = "Mise en service de M"
		self.en["titre"] = "Commissioning M"
		T.verifier(self.en, self.fr, self.ctx)
		self.en["titre"] = "Commissioning"
		with self.assertRaisesRegex(ValueError, "référence"):
			T.verifier(self.en, self.fr, self.ctx)

	def test_source_validee_et_de_la_meme_gamme(self):
		for champ, valeur in (("statut", "Brouillon"), ("langue", "en"), ("dossier", "AUTRE"),
				("type_document", S.TYPES[0]), ("empreinte_context", "ancienne"), ("variante", "V")):
			with patch.dict(self.source, {champ: valeur}), self.assertRaises(ValueError):
				agent.enregistrer("PRO", self.en, source_fr="FR", langue="en", type_document=S.TYPES[1], appliquer=1)
		for langue in ("", "fr", "fr-ca", "1", True, ["ar"]):
			with self.assertRaises(ValueError):
				agent.enregistrer("PRO", self.en, source_fr="FR", langue=langue, type_document=S.TYPES[1])
		self.assertEqual(len(self.docs), 1)

	def test_variante_traduite_liee_a_la_mere_sans_remplacer_le_pdf_article(self):
		ctx = dict(self.ctx, variante="V")
		self.source.update(type_document=S.TYPES[0], variante="V", version_mere="MERE", empreinte_variante="E",
			contexte_json=json.dumps(ctx), empreinte_context=S.empreinte(ctx))
		mere = self.docs["MERE"] = frappe._dict(name="MERE", statut="Validé", empreinte_context=S.empreinte(self.ctx))
		self.enterContext(patch.object(service.C, "article_lisible"))
		self.enterContext(patch.object(redaction, "contexte_fiche", return_value=self.ctx))
		self.enterContext(patch.object(V, "plan", return_value=dict(mere=mere, lignes={"V": {"empreinte": "E"}})))
		v = self.docs[agent.enregistrer("PRO", self.en, source_fr="FR", langue="en", appliquer=1)["document"]]
		self.assertEqual((v.variante, v.version_mere, v.empreinte_variante), ("V", "MERE", "E"))
		self.assertFalse(T.recalculer(v)["constats"])
		with patch.object(validation_agent, "_composer", return_value=("tex", b"pdf", b"zip")), patch.object(
				latex, "enregistrer_pdf", return_value={"pdf": "test", "pages": 1}):
			self.assertFalse(validation_agent.valider(v.name, "a" * 64)["joint"])
		V.joindre_pdf_article.assert_not_called()
		mere.empreinte_context = "ancienne"
		with self.assertRaisesRegex(ValueError, "Actualisez"):
			T.recalculer(v)

	def test_arabe_et_validation_sur_pdf_reel(self):
		for genre in S.TYPES:
			self.docs = {"FR": self.source}
			self.source.type_document = genre
			ar = copy.deepcopy(self.fr)
			ar.update(titre="دليل PRO")
			ar["sections"][0]["titre"] = "السلامة"
			args = dict(code="PRO", source_fr="FR", langue="ar", contenu=ar, type_document=genre)
			r = agent.enregistrer(**args)
			self.assertTrue(r["rtl"])
			avant = apercu.apercu_fiche(**args, modele="actuel")[0]
			self.assertFalse(avant["compositions"][0]["constats"])
			self.assertEqual(len(self.docs), 1)
			v = self.docs[agent.enregistrer(**args, appliquer=1)["document"]]
			self.assertEqual((v.source_fr, v.langue, v.rtl), ("FR", "ar", 1))
			self.assertTrue(agent.enregistrer(**args, appliquer=1)["identique"])
			infos, images, total = apercu.apercu_fiche(document=v.name, modele="actuel", type_document=genre)
			self.assertTrue(next(images)[1])
			self.assertEqual(infos["langue"], "ar")
			self.assertEqual(infos["empreinte"], avant["empreinte"])
			self.assertFalse(infos["compositions"][0]["constats"])
			self.assertEqual(validation_agent.valider(v.name, infos["empreinte"], genre)["statut"], "Validé")
			self.assertIn("Noto Naskh Arabic", latex.save_file.call_args_list[-2].args[1].decode())
			with patch.dict(self.source, statut="Brouillon"), self.assertRaisesRegex(ValueError, "validée"):
				T.recalculer(v)
			with patch.dict(v, rtl=0), self.assertRaisesRegex(ValueError, "lecture"):
				T.recalculer(v)
		frappe.db.commit.assert_not_called()
