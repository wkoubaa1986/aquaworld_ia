import inspect
import json
import unittest
from unittest.mock import Mock, patch

import frappe
import pymupdf

from aquaworld_ia.documents_produit import confirmations as F, constats as K, diagnostic as D, latex, redaction, service, structure as S, variantes as V


class TestDiagnostic(unittest.TestCase):
	def setUp(self):
		self.d = frappe._dict(name="D", article="M")
		self.ctx = dict(article=dict(name="M", description="5 bar"), variantes=[], images=[], sources=[],
			redaction_agent=dict(auteur="agent", constats=[], justifications=[]))
		self.c = S.normaliser(dict(titre="Filtre", caracteristiques=[dict(nom="Pression", valeur="7", unite="bar",
			source="Article M")]), self.ctx)
		self.v = frappe._dict(name="V", dossier="D", langue="fr", statut="Brouillon", type_document=V.GENRE,
			rtl=0, numero=1, has_permission=lambda droit: False, as_dict=lambda: dict(name="V"))
		for module, nom, objet in (
			(service, "document", Mock(return_value=self.v)), (service, "dossier", Mock(return_value=self.d)),
			(redaction, "contexte_document", Mock(return_value=S.contexte_version(self.ctx))),
			(redaction, "ouvrir", Mock(return_value=(self.d, frappe._dict(name="M")))),
			(V, "mere_courante", Mock(return_value=self.v))):
			self.enterContext(patch.object(module, nom, objet))
		self.figer()

	def figer(self):
		self.v.update(contenu_json=json.dumps(self.c), contexte_json=json.dumps(self.ctx),
			empreinte_context=S.empreinte(S.contexte_version(self.ctx)))

	def test_meme_resultat_par_code_document_et_ecran(self):
		diagnostic = D.diagnostiquer_fiche(document="V")
		self.assertEqual(diagnostic, D.diagnostiquer_fiche(code="M"))
		self.assertEqual(diagnostic, inspect.unwrap(service.lire_document)("V", avec_controles=1)["diagnostic"])
		self.assertNotIn("diagnostic", inspect.unwrap(service.lire_document)("V"))
		self.assertEqual(diagnostic["resume"], {"nombre_absent": 1})
		self.assertTrue(diagnostic["controle_ecran"])
		self.assertFalse(diagnostic["pret_a_valider"])
		p, = diagnostic["constats"]
		self.assertEqual((p["endroit"], p["libelle_endroit"]), ("caracteristiques.0", "Caractéristique 1 — Pression"))
		self.assertEqual(p["source_citee"], "Article M")
		self.assertEqual((p["valeur"], p["gravite"], p["cause"]), ("7", "bloquant", "nombre_non_justifie"))
		self.assertTrue(p["solution"])
		self.assertEqual(K.qualifier(dict(code="inconnu", gravite="avertissement"))["gravite"], "bloquant")

	def test_justification_points_et_obsolescence(self):
		self.c["caracteristiques"][0]["valeur"] = "5"
		self.c["caracteristiques"][0]["source"] = "Consignes"
		self.ctx["consignes"] = "Information"
		self.ctx["redaction_agent"]["justifications"] = [dict(endroit="caracteristiques.0", valeur="5",
			source="Article M", raison="Valeur maximale")]
		self.figer()
		redaction.contexte_document.return_value = S.contexte_version(self.ctx)
		resultat = D.pour_version(self.v)
		self.assertTrue(resultat["pret_a_valider"])
		self.assertEqual(resultat["nombre_leves"], 1)
		p, = resultat["leves"]
		self.assertEqual((p["source"], p["source_citee"]), ("Article M", "Consignes"))
		self.c["points_a_verifier"] = ["Relire"]
		self.figer()
		self.assertFalse(D.pour_version(self.v)["pret_a_valider"])
		self.v.empreinte_context = "ancienne"
		self.assertEqual(D.pour_version(self.v)["resume"], {"actualisation": 1})
		self.figer()
		V.mere_courante.return_value = frappe._dict(name="plus recente")
		self.assertEqual(D.pour_version(self.v)["resume"], {"actualisation": 1})

	def test_confirmation_ancienne_avertit_seulement_si_date_et_contenu_valides(self):
		row = self.c["caracteristiques"][0]
		row["source"] = "Saisie manuelle"
		self.figer()
		p = F.preuve(self.v, "caracteristiques.0", row, row["source"], "direction", "2020-04-04", "mesuré", "V")
		with patch.object(F, "actives", return_value=[p]):
			r = D.pour_version(self.v)
			self.assertTrue(r["pret_a_valider"])
			self.assertEqual((r["bloquants"], r["avertissements"]), (0, 1))
			self.assertEqual(r["constats"][0]["gravite"], "avertissement")
			self.assertEqual(K.avertissements_ecran(self.v.dossier, self.c, self.ctx)[0]["code"], "confirmation_ancienne")
			p["confirme_le"] = F.INCONNU
			self.assertFalse(D.pour_version(self.v)["constats"])
			row["valeur"] = "6"
			self.figer()
			self.assertIn("confirmation_perimee", D.pour_version(self.v)["resume"])

	def test_pages_reelles_et_controles_ecran_sans_trace(self):
		self.ctx.pop("redaction_agent")
		self.ctx["mise_en_page"] = dict(modele="une_page")
		redaction.contexte_document.return_value = self.ctx
		self.figer()
		with pymupdf.open() as pdf:
			pdf.new_page()
			pdf.new_page()
			octets = pdf.tobytes()
		with patch.object(latex, "composer", return_value=("", octets, b"")) as composer:
			r = D.pour_version(self.v)
			self.assertIn("pages", r["resume"])
			self.assertFalse(r["controle_ecran"])
			self.v.pdf = "/private/files/test.pdf"
			with patch.object(D.C, "octets", return_value=octets):
				self.assertEqual(r, D.pour_version(self.v))
			composer.assert_called_once()

	def test_lecture_type_et_droits(self):
		for args in ({}, dict(code="M", document="V"), dict(document=1), dict(document="V", type_document=S.TYPES[1])):
			with self.assertRaises(ValueError):
				D.diagnostiquer_fiche(**args)
		redaction.ouvrir.return_value = (self.d, frappe._dict(name="A", variant_of="M"))
		with patch.object(redaction, "derniere", return_value=None) as lire, self.assertRaises(ValueError):
			D.diagnostiquer_fiche(code="A")
		lire.assert_called_once_with(self.d, V.GENRE, variante="A")
		service.document.side_effect = frappe.PermissionError()
		with self.assertRaises(frappe.PermissionError):
			D.diagnostiquer_fiche(document="V")

	def test_chaque_blocage_propose_un_parcours_mcp(self):
		for code, (gravite, cause, actions) in K.REGLES.items():
			if gravite != "bloquant":
				continue
			with self.subTest(code=code):
				self.assertTrue(actions)
				p = dict(code=code, endroit="sections.0", valeur="M")
				appels = list(D.issues(self.v, self.ctx, p))
				self.assertTrue(appels)
				self.assertIn(appels[-1]["outil"], {"enregistrer_fiches", "valider_fiches"})
				self.assertNotIn("confirmer_fiche", [a["outil"] for a in appels])

	def test_preparation_confirmation_sans_reponse_ni_choix_anticipe(self):
		self.c["caracteristiques"][0]["valeur"] = "NSF"
		self.figer()
		r = D.pour_version(self.v)
		p = next(p for p in r["constats"] if p["code"] == "conformite_absente")
		a = next(a for a in p["issues"] if a["outil"] == "confirmer_fiche")
		self.assertIn("NSF", a["question"])
		self.assertIn("composant", a["question"])
		self.assertEqual(a["a_completer"], ["paroles", "objet"])
		self.assertEqual(a["arguments"], dict(document="V", type_document=V.GENRE, appliquer=0, confirmations=[
			dict(code=p["code"], endroit=p["endroit"], valeur="NSF", sigle="NSF", genre="conformité")]))
		self.v.statut = "Validé"
		self.assertNotIn("confirmer_fiche", str(D.pour_version(self.v)["constats"]))

	def test_actions_pour_variante_et_mere(self):
		self.v.variante = "A"
		a, b, c = D.issues(self.v, self.ctx, dict(code="mere_non_validee", valeur="MERE"))
		self.assertEqual(a["arguments"]["document"], "MERE")
		self.assertEqual(b["a_completer"], ["empreinte"])
		self.assertEqual(c["arguments"]["variantes"], [dict(code="A", reprendre=1)])
		lecture, ecriture = D.issues(self.v, self.ctx, dict(code="point"))
		self.assertEqual(ecriture["arguments"]["code"], "M")
		self.assertEqual(ecriture["arguments"]["variantes"], [dict(code="A", precedente="V")])
		self.assertEqual(ecriture["a_completer"], ["variantes[0].contenu"])
