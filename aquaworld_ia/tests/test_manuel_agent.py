import json
import unittest
from unittest.mock import Mock, patch

import frappe
import pymupdf

from aquaworld_ia.documents_produit import agent, apercu, constats, contexte as C, latex, redaction, service
from aquaworld_ia.documents_produit import structure as S, traitement, validation_agent, variantes as V

MANUEL = S.TYPES[1]


class TestManuel(unittest.TestCase):
	def setUp(self):
		self.d = frappe._dict(article="PRO", name="D", sources=[], images=[], variantes=[], consignes="Fermer la vanne.")
		self.a = frappe._dict(name="PRO", item_name="Modèle", attributes=[], description="Fermer la vanne.")
		self.ctx = {"article": C.info_article(self.a), "images": [], "sources": [], "variantes": [], "consignes": self.d.consignes}
		self.s = dict(titre="Sécurité", texte="Fermer la vanne.", source="Consignes")
		self.c = dict(titre="Manuel", sections=[self.s])
		self.docs = {}
		for module, nom, valeur in (
			(frappe, "session", frappe._dict(user="agent")), (frappe, "db", Mock()), (frappe, "get_doc", self.creer),
			(frappe, "has_permission", Mock()), (frappe, "get_all", self.liste), (frappe, "get_list", Mock(return_value=[])),
			(C, "article_lisible", Mock(return_value=self.a)), (C, "contexte", Mock(return_value=self.ctx)),
			(C, "produit_ici", Mock(return_value=False)),
			(service, "dossier", Mock(return_value=self.d)), (service, "categories_caracteristiques", Mock(return_value=[])),
			(service, "document", lambda nom, *a: self.docs[nom]), (service, "presentation_actuelle", lambda ctx, *a: ctx),
			(redaction, "ouvrir", Mock(return_value=(self.d, self.a))), (redaction.medias, "photos", lambda codes: {"PRO": []}),
			(validation_agent, "now_datetime", Mock(return_value="date")),
			(latex, "save_file", Mock(return_value=frappe._dict(file_url="/private/files/test.pdf"))),
			(V, "mere_courante", Mock(side_effect=AssertionError)), (V, "joindre_pdf_article", Mock(side_effect=AssertionError)),
			(V.O, "lire_manquantes", Mock(side_effect=AssertionError)), (traitement, "chat_json", Mock(side_effect=AssertionError)),
			(C, "chat_json_image", Mock(side_effect=AssertionError)),
		):
			self.enterContext(patch.object(module, nom, valeur))
		frappe.db.sql.side_effect = lambda *a, **k: [(len(self.docs),)]

	def liste(self, dt, filters, **kw):
		self.assertEqual(filters, dict(dossier="D", type_document=MANUEL, langue="fr", variante=["is", "not set"]))
		return list(self.docs.values())[::-1][:1]

	def creer(self, obj):
		v = frappe._dict(obj, name=f"DOC-{len(self.docs)}", flags=frappe._dict(), check_permission=Mock(),
			save=Mock(), add_comment=Mock())
		v.insert = lambda: self.docs.update({v.name: v})
		return v

	def codes(self):
		c = S.normaliser(self.c, self.ctx)
		return {p["code"] for p in constats.examiner(c, self.ctx, type_document=MANUEL)["constats"]}

	def test_dossier_et_exemples(self):
		self.d.plans = {"fiche": ["Usage"], "manuel": ["Entretien"]}
		self.d.mises_en_page = {"fiche": {"modele": "une_page"}}
		r = redaction.dossier_redaction("PRO", type_document=MANUEL)
		self.assertNotIn("variante", r["regles"])
		self.assertIn("manuel", r["regles"])
		self.assertEqual(r["plan"][0]["titre"], "Entretien")
		self.assertEqual(r["modele"], "")
		redaction.fiches_validees(type_document=MANUEL)
		self.assertEqual(frappe.get_list.call_args.kwargs["filters"], dict(type_document=MANUEL, statut="Validé"))
		with self.assertRaises(ValueError):
			redaction.fiches_validees(type_document=MANUEL, format_fiche="une_page")

	def test_source_obligatoire_et_pas_de_derogation(self):
		self.assertFalse(self.codes())
		self.s.update(source="Article PRO")
		self.assertEqual(self.codes(), {"manuel_fournisseur"})
		self.s.update(source="Consignes", texte="Ouvrir la vanne.")
		self.assertIn("securite", self.codes())
		for texte in ("Isoler le courant.", "Ne pas couper le courant.", "Doser le chlore.", "Maintenir la pression.",
				"Nettoyer la cartouche.", "Raccorder la prise.", "## Ne jamais fermer la vanne."):
			self.s.update(titre="Suite", texte=texte)
			self.assertIn("securite", self.codes())
		self.s.update(texte="Test de 12 W.")
		self.ctx["consignes"] = "Test de 12 V."
		self.assertIn("mesure", self.codes())
		self.c["resume"] = "Danger électrique."
		self.assertIn("consigne_sans_source", self.codes())

	def test_unite_et_modele_du_meme_nom(self):
		self.ctx["variantes"] = [{"name": "V", "item_name": "Bleu", "attributs": []}]
		self.ctx["consignes"] = self.s["texte"] = "La tension est de 230 V."
		self.assertFalse(self.codes())
		self.s.update(texte="Modèle V avec tension de 230 V.")
		self.assertIn("portee_etape", self.codes())

	def test_gamme_et_images(self):
		self.ctx["variantes"] = [{"name": "BLEU", "item_name": "Bleu", "attributs": []}]
		self.ctx["images"] = [{"image": "/files/bleu.png", "article": "BLEU"}]
		self.s.update(image="I1")
		self.assertIn("portee_etape", self.codes())
		self.s.update(article="BLEU")
		self.assertFalse(self.codes())
		self.s.update(article="", texte="Sur BLEU, fermer la vanne.", image="")
		self.assertIn("portee_etape", self.codes())
		for image in ("I2", "/files/autre.png", "S2 p.2"):
			self.s.update(image=image)
			with self.assertRaises(ValueError):
				agent.enregistrer("PRO", self.c, type_document=MANUEL)
		with self.assertRaises(ValueError):
			agent.enregistrer("PRO", variantes=[{"code": "BLEU"}], type_document=MANUEL)
		with self.assertRaises(ValueError):
			apercu.apercu_fiche(code="PRO", contenu=self.c, type_document=MANUEL, modele="une_page")
		self.a.variant_of = "M"
		with self.assertRaises(ValueError):
			apercu.apercu_fiche(code="V", contenu=self.c, type_document=MANUEL)

	def test_page_source_selectionnee_illustree_et_relue(self):
		with pymupdf.open() as pdf:
			pdf.new_page()
			pdf.new_page().insert_text((20, 40), self.s["texte"])
			pdf.new_page()
			octets = pdf.tobytes()
		self.enterContext(patch.object(C, "octets", return_value=octets))
		self.ctx["sources"] = [dict(fichier="/private/files/doc.pdf", nom="doc.pdf", pages="2-3")]
		self.s.update(source="S1 p.2", image="S1 p.2")
		self.assertFalse(self.codes())
		_, fichiers = latex.preparer(S.normaliser(self.c, self.ctx), self.ctx)
		self.assertGreater(pymupdf.Pixmap(fichiers["images/section-0.png"]).height, 500)
		self.s["source"] = "S1 p.3"
		self.assertTrue({"source_scannee", "manuel_fournisseur", "securite"} <= self.codes())
		self.s["image"] = "S1 p.1"
		with self.assertRaisesRegex(ValueError, "sélection"):
			agent.enregistrer("PRO", self.c, type_document=MANUEL)
		C.octets.side_effect = frappe.PermissionError()
		self.s["image"] = "S1 p.2"
		with self.assertRaises(frappe.PermissionError):
			agent.enregistrer("PRO", self.c, type_document=MANUEL)

	def test_premier_manuel_apercu_validation_rejeu_et_peremption(self):
		self.d.name = None
		self.d.insert = lambda: self.d.update(name="D")
		opts = dict(type_document=MANUEL)
		e = apercu.apercu_fiche(code="PRO", contenu=self.c, **opts)[0]["empreinte"]
		self.assertFalse(self.docs)
		doc = agent.enregistrer("PRO", self.c, appliquer=1, **opts)["document"]
		infos, images, total = apercu.apercu_fiche(document=doc, **opts)
		self.assertEqual((len(infos["compositions"]), total), (1, 1))
		self.assertIn("Manuel", next(images)[0])
		self.assertEqual(e, infos["empreinte"])
		self.assertFalse(infos["compositions"][0]["constats"])
		with self.assertRaises(ValueError):
			validation_agent.valider(doc, e)
		self.ctx["consignes"] = ""
		with self.assertRaisesRegex(ValueError, "changé"):
			validation_agent.valider(doc, e, **opts)
		latex.save_file.assert_not_called()
		self.ctx["consignes"] = self.d.consignes
		self.assertFalse(validation_agent.valider(doc, e, **opts)["joint"])
		self.assertEqual(redaction.exemple(doc, **opts)["type_document"], MANUEL)
		self.assertTrue(agent.enregistrer("PRO", self.c, appliquer=1, **opts)["identique"])
		self.s.update(texte="Ouvrir la vanne.")
		r = agent.enregistrer("PRO", self.c, appliquer=1, precedente=doc, **opts)
		self.assertTrue(r["constats"])
		with self.assertRaisesRegex(ValueError, "dernier"):
			validation_agent.valider(doc, e, **opts)
		frappe.db.commit.assert_not_called()
