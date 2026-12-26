import json
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import agent, redaction, report, service, structure as S, traitement, variantes as V


class TestFichesAgent(unittest.TestCase):
	def setUp(self):
		self.d = frappe._dict(article="M", name="D", insert=Mock(), variantes=[])
		self.ctx = {"article": {"name": "M"}, "variantes": [], "images": [], "sources": []}
		self.contenu = {"titre": "Filtre", "sections": [{"titre": "Usage", "texte": "Eau", "source": "Article M"}]}
		self.docs = {}
		for module, nom, objet in (
			(frappe, "session", frappe._dict(user="rédacteur")),
			(frappe, "has_permission", Mock()), (frappe, "db", Mock()), (frappe, "get_doc", self.creer),
			(redaction, "ouvrir", Mock(return_value=(self.d, frappe._dict(name="M")))),
			(redaction, "contexte_fiche", Mock(return_value=self.ctx)),
			(service, "dossier", Mock(return_value=self.d)), (service, "document", Mock(side_effect=self.docs.__getitem__)),
			(V, "mere_courante", Mock(return_value=None)), (traitement, "chat_json", Mock(side_effect=AssertionError)),
			(V.O, "lire_manquantes", Mock(side_effect=AssertionError)),
		):
			self.enterContext(patch.object(module, nom, objet))
		frappe.db.sql.side_effect = lambda *a, **k: [(len(self.docs),)]

	def creer(self, obj):
		v = frappe._dict(obj, flags=frappe._dict(), name="DOC-" + str(len(self.docs) + 1), check_permission=Mock())
		v.insert = lambda: self.docs.update({v.name: v})
		return v

	def test_premiere_version_et_empreinte(self):
		self.d.name = None
		self.d.insert.side_effect = lambda: self.d.update(name="D")
		a = agent.enregistrer("M", self.contenu)
		self.assertFalse(a["applique"])
		self.d.insert.assert_not_called()
		self.assertFalse(self.docs)
		r = agent.enregistrer("M", self.contenu, appliquer=1)
		self.d.insert.assert_called_once()
		v = self.docs[r["document"]]
		ctx = json.loads(v.contexte_json)
		self.assertEqual(ctx["redaction_agent"]["auteur"], "agent")
		self.assertEqual(ctx["redaction_agent"]["compte"], "rédacteur")
		self.assertTrue(service.mere_corrigee(v))
		self.assertEqual(v.numero, 1)
		self.assertEqual(v.statut, "Brouillon")
		self.assertEqual(v.empreinte_context, S.empreinte(self.ctx))
		self.assertEqual(report._empreinte(ctx), S.empreinte(self.ctx))
		self.assertNotIn("redaction_agent", V.contexte_variante(ctx, {"name": "V"}, [], v.name, "E"))
		self.assertEqual(a["contenu"], json.loads(v.contenu_json))

	def test_rejeu_et_correction_concurrente(self):
		agent.enregistrer("M", self.contenu, appliquer=1)
		V.mere_courante.return_value = self.docs["DOC-1"]
		self.assertTrue(agent.enregistrer("M", self.contenu, appliquer=1)["identique"])
		with self.assertRaisesRegex(ValueError, "precedente"):
			agent.enregistrer("M", {"titre": "Correction"}, "DOC-0", 1)
		r = agent.enregistrer("M", {"titre": "Correction"}, "DOC-1", 1)
		self.assertEqual(r["numero"], 2)

	def test_refus_avant_insertion(self):
		for valeur in (True, "1", 2):
			with self.assertRaises(ValueError):
				agent.enregistrer("M", self.contenu, appliquer=valeur)
		frappe.has_permission.side_effect = frappe.PermissionError
		with self.assertRaises(frappe.PermissionError):
			agent.enregistrer("M", self.contenu, appliquer=1)
		self.assertFalse(self.docs)
