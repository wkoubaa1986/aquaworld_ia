import inspect
import json
import unittest
from unittest.mock import patch

from aquaworld_ia.documents_produit import constats, diagnostic, service
from aquaworld_ia.tests import test_synchronisation_fiches as sync


class AttenteMere(unittest.TestCase):
	def setUp(self):
		self.t = sync.TestSynchronisation()
		self.t.setUp()
		self.addCleanup(self.t.doCleanups)
		self.v = self.t.fiches["A"]
		self.v.update(as_dict=lambda: dict(name=self.v.name), has_permission=lambda droit: False)

	def test_un_seul_blocage_avant_toute_lecture_du_contenu_herite(self):
		self.t.nouvelle()
		m = self.t.courante
		m.statut = "Brouillon"
		c = json.loads(self.v.contenu_json)
		c["points_a_verifier"] = ["Ancien point"]
		self.v.contenu_json = json.dumps(c)
		with patch.object(constats, "examiner", side_effect=AssertionError), patch.object(
				diagnostic, "_pages", side_effect=AssertionError):
			r = diagnostic.diagnostiquer_fiche(document=self.v.name)
			self.assertEqual(r, inspect.unwrap(service.lire_document)(self.v.name, avec_controles=1)["diagnostic"])
			self.assertEqual(constats.recalculer(self.v)["constats"][0]["valeur"], m.name)
		self.assertFalse(r["pret_a_valider"])
		self.assertEqual((r["bloquants"], r["avertissements"], r["points_a_verifier"]), (1, 0, []))
		self.assertEqual(r["resume"], {"mere_non_validee": 1})
		p, = r["constats"]
		self.assertEqual((p["valeur"], p["cause"], p["libelle_endroit"]), (m.name, "validation_mere", "Fiche du produit"))
		self.assertIn(f"V{m.numero}", p["raison"])
		self.assertEqual([a["outil"] for a in p["issues"]], ["diagnostiquer_fiche", "synchroniser_variantes"])
		self.assertEqual(r["suivant"], "diagnostiquer_fiche")
		self.assertEqual(r["suite"]["arguments"], {"document": m.name})
		self.assertEqual(p["issues"][1]["arguments"], {"code": "M", "appliquer": 0})

	def test_mere_validee_controle_normal_et_reprise_apres_validation(self):
		with patch.object(constats, "examiner", wraps=constats.examiner) as examiner:
			diagnostic.pour_version(self.v)
			examiner.assert_called_once()
		self.t.nouvelle()
		self.assertIsNone(constats.attente_mere(self.v))
		self.assertEqual(sync.Y.synchroniser_variantes("M")["resume"], {"rattachement": 3})
		self.t.courante = self.t.m
		self.t.m.statut = "Brouillon"
		self.assertIsNone(constats.attente_mere(self.v))
