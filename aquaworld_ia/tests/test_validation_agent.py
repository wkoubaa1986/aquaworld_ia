import json
import unittest
from unittest.mock import Mock, patch

import frappe
import pymupdf

from aquaworld_ia.documents_produit import validation_agent as A, service, apercu, structure as S, variantes as V


class TestValidation(unittest.TestCase):
	def setUp(self):
		self.d = frappe._dict(article="M", name="D", variantes=[], images=[], sources=[])
		self.ctx = {"article": {"name": "M", "item_name": "Filtre", "attributs": []},
			"variantes": [], "images": [], "sources": []}
		self.c = S.normaliser(dict(titre="Filtre", sections=[dict(titre="Usage", texte="Eau", source="Article M")]), self.ctx)
		self.v = frappe._dict(name="F", dossier="D", langue="fr", statut="Brouillon", type_document=V.GENRE,
			rtl=0, numero=1, contenu_json=json.dumps(self.c), contexte_json=json.dumps(self.ctx),
			empreinte_context=S.empreinte(self.ctx), add_comment=Mock(), flags=frappe._dict(), save=Mock())
		self.m = self.v
		for module, nom, valeur in (
			(frappe, "session", frappe._dict(user="relecteur")), (frappe, "db", Mock()),
			(A, "now_datetime", lambda: "2026-12-26 12:00:00"),
			(A.C, "article_lisible", Mock()), (service, "document", lambda nom, *a: self.m if nom == "M" else self.v),
			(service, "dossier", Mock(return_value=self.d)), (service, "presentation_actuelle", lambda ctx, *a: ctx),
			(A.redaction, "contexte_fiche", lambda d: self.ctx), (V, "mere_courante", lambda d: self.m),
			(V, "dernieres_fiches", lambda d: {"V": self.v}), (V, "joindre_pdf_article", Mock(return_value="pdf")),
			(A.latex, "save_file", Mock(return_value=frappe._dict(file_url="/private/files/test.pdf"))),
		):
			self.enterContext(patch.object(module, nom, valeur))

	def test_apercu_reel_les_deux_modeles_et_rejeu(self):
		for modele in ("", "une_page"):
			with self.subTest(modele=modele):
				if modele:
					self.ctx["mise_en_page"] = {"modele": modele}
					self.d.mises_en_page = {"fiche": self.ctx["mise_en_page"]}
					self.v.contexte_json = json.dumps(self.ctx)
					self.v.empreinte_context = S.empreinte(self.ctx)
				self.v.statut = "Brouillon"
				self.v.add_comment.reset_mock()
				empreinte = apercu.apercu_fiche(document="F", modele="actuel")[0]["empreinte"]
				r = A.valider("F", empreinte)
				self.assertEqual((self.v.statut, r["pages"], r["compte"]), ("Validé", 1, "relecteur"))
				self.assertTrue(A.valider("F", empreinte)["deja_validee"])
				self.v.add_comment.assert_called_once()
				for champ in ("empreinte", "compte", "date", "agent"):
					self.assertIn(r[champ], self.v.add_comment.call_args.kwargs["text"])
				V.joindre_pdf_article.assert_not_called()
				frappe.db.commit.assert_not_called()

	def test_refus_avant_ecriture(self):
		for champ, valeur in (("langue", "en"), ("type_document", S.TYPES[1]), ("statut", "Autre")):
			with patch.dict(self.v, {champ: valeur}), self.assertRaises(ValueError):
				A.valider("F", "a" * 64)
		with patch.object(V, "mere_courante", return_value=frappe._dict(name="récente")), self.assertRaisesRegex(ValueError, "dernière"):
			A.valider("F", "a" * 64)
		with self.assertRaisesRegex(ValueError, "périmée"):
			A.valider("F", "a" * 64)
		self.v.contenu_json = json.dumps(dict(self.c, points_a_verifier=["Contrôle"]))
		with self.assertRaisesRegex(ValueError, "points"):
			A.valider("F", "a" * 64)
		A.latex.save_file.assert_not_called()
		self.v.save.assert_not_called()

	def test_recalcul_sur_pdf_definitif_meme_sans_trace_agent(self):
		self.c["resume"] = "Pompe 987 W"
		self.v.contenu_json = json.dumps(self.c)
		tex, fichiers = A.latex.preparer(self.c, self.ctx)
		e = apercu.empreinte_sources(self.c, self.ctx, tex, fichiers)
		with pymupdf.open() as pdf:
			pdf.new_page()
			self.enterContext(patch.object(A.latex, "compiler", return_value=(pdf.tobytes(), b"")))
		with self.assertRaisesRegex(ValueError, "Constats ouverts.*nombre_absent × 1.*appelez diagnostiquer_fiche"):
			A.valider("F", e)
		self.ctx["consignes"] = "987 W"
		with self.assertRaisesRegex(ValueError, "changé"):
			A.valider("F", e)
		A.latex.save_file.assert_not_called()

	def test_ordre_droits_et_piece_jointe(self):
		self.m = frappe._dict(name="M", statut="Brouillon", empreinte_context=S.empreinte(self.ctx))
		self.v.update(variante="V", version_mere="M")
		self.enterContext(patch.object(A, "_composer", return_value=("tex", b"pdf", b"zip")))
		with self.assertRaisesRegex(ValueError, "d’abord"):
			A.valider("F", "a" * 64)
		self.m.statut = "Validé"
		self.v.contexte_json = json.dumps({"fiche_variante": {"mere_validee": False}})
		with self.assertRaisesRegex(ValueError, "reprendre"):
			A.valider("F", "a" * 64)
		self.v.contexte_json = json.dumps(self.ctx)
		droit = A.C.article_lisible.return_value.check_permission
		droit.side_effect = frappe.PermissionError()
		with self.assertRaises(frappe.PermissionError):
			A.valider("F", "a" * 64)
		A.latex.save_file.assert_not_called()
		droit.side_effect = None
		self.enterContext(patch.object(A.gamme_agent, "oublier"))
		self.assertTrue(A.valider("F", "a" * 64)["joint"])
		V.joindre_pdf_article.assert_called_once_with(self.v)
		A.gamme_agent.oublier.assert_called_once_with("D", "V")
		droit.assert_called_with("write")

	def test_avertissement_rendu_et_note_par_les_deux_validations(self):
		self.ctx["redaction_agent"] = {"auteur": "agent"}
		self.v.contexte_json = json.dumps(self.ctx)
		p = A.constats.constat("confirmation_ancienne", "sections.0", "Source", "Ancienne", "Vérifier")
		self.enterContext(patch.object(A.constats, "recalculer", return_value=dict(constats=[p], leves=[])))
		with pymupdf.open() as pdf:
			pdf.new_page()
			self.enterContext(patch.object(A.latex, "compiler", return_value=(pdf.tobytes(), b"")))
		texte, images = A.latex.preparer(self.c, self.ctx)
		e = apercu.empreinte_sources(self.c, self.ctx, texte, images)
		r = A.valider("F", e)
		self.assertEqual(r["avertissements"], [p])
		self.assertIn("Ancienne", self.v.add_comment.call_args.kwargs["text"])
		self.v.add_comment.reset_mock()
		self.v.statut = "Brouillon"
		r = A.latex.generer_pdf(self.v, valider=True)
		self.assertEqual(r["avertissements"], [p])
		self.assertIn("Ancienne", self.v.add_comment.call_args.kwargs["text"])

	def test_ecran_conserve_le_perimetre_historique_hors_redaction_agent(self):
		from aquaworld_ia.documents_produit import confirmations as F

		self.c["sections"][0].update(source="Saisie manuelle", texte="Essai CE")
		self.v.contenu_json = json.dumps(self.c)
		p = F.preuve(self.v, "sections.0", self.c["sections"][0], "Saisie manuelle", "direction",
			"2020-04-04", "mesuré", "V")
		with patch.object(F, "actives", return_value=[p]), patch.object(A.latex, "composer", return_value=("", b"", b"")), \
				patch.object(A.latex, "enregistrer_pdf", return_value={}) as sauver:
			r = A.latex.generer_pdf(self.v, valider=True)
		sauver.assert_called_once()
		self.assertEqual(r["avertissements"][0]["code"], "confirmation_ancienne")
		self.assertIn("douze mois", self.v.add_comment.call_args.kwargs["text"])
