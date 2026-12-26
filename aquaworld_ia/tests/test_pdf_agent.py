import json
import threading
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import pdf_agent as P


class TestFilePDF(unittest.TestCase):
	def setUp(self):
		self.docs = {n: frappe._dict(name=n, pdf_agent_demande_par="agent", type_document=P.V.GENRE,
			variante="V" + str(n), statut="Brouillon", contexte_json=json.dumps({"redaction_agent": {"auteur": "agent"}}),
			contenu_json="{}", numero=n, langue="fr") for n in range(1, 46)}
		self.thread = threading.get_ident()
		self.hors_thread = []
		self.traitees = []
		self.verrou = Mock()
		cache = Mock()
		cache.lock.return_value = self.verrou
		self.db = Mock()
		self.db.get_value.return_value = 1
		self.db.set_value.side_effect = self.enregistrer
		for module, nom, objet in (
			(frappe, "cache", cache), (frappe, "db", self.db), (frappe, "session", frappe._dict(user="auteur")),
			(frappe, "get_all", self.attente), (frappe, "set_user", Mock()), (frappe, "enqueue", Mock()),
			(P.C, "article_lisible", Mock()), (P.service, "document", self.lire),
			(P.latex, "preparer", self.preparer), (P.latex, "enregistrer_pdf", self.sauver),
		):
			self.enterContext(patch.object(module, nom, objet))

	def controler_thread(self):
		if self.thread != threading.get_ident():
			self.hors_thread.append(True)

	def attente(self, dt, filters, fields, order_by, limit_page_length):
		self.controler_thread()
		return [v for v in self.docs.values() if v.pdf_agent_demande_par][:limit_page_length]

	def lire(self, nom, droit):
		self.controler_thread()
		return self.docs[nom]

	def preparer(self, c, ctx, langue, rtl, numero):
		self.controler_thread()
		return str(numero), {}

	def enregistrer(self, dt, filtres, champs, **kw):
		self.controler_thread()
		self.docs[filtres["name"]].update(champs)

	def sauver(self, v, tex, pdf, archive):
		self.controler_thread()
		self.traitees.append(v.name)
		v.pdf = "prêt"
		return {"pages": 2}

	def test_45_trois_compilations_et_reprise_apres_echec(self):
		barriere = threading.Barrier(3, timeout=3)
		threads = set()

		def compiler(tex, fichiers):
			threads.add(threading.get_ident())
			barriere.wait()
			if tex == "13":
				raise ValueError("Police absente")
			return b"pdf", b"zip"

		with patch.object(P.latex, "compiler", side_effect=compiler):
			P.traiter()
		self.assertEqual(len(threads), 3)
		self.assertNotIn(self.thread, threads)
		self.assertFalse(self.hors_thread)
		self.assertEqual(len(self.traitees), 44)
		self.assertEqual(self.docs[13].pdf_agent_erreur, "Police absente")
		self.assertEqual(self.docs[45].pdf_agent_pages, 2)
		self.verrou.release.assert_called_once()
		frappe.set_user.assert_called_with("auteur")
		self.docs[13].pdf_agent_demande_par = "agent"
		self.docs[12].pdf_agent_demande_par = "agent"
		with patch.object(P.latex, "compiler", return_value=(b"pdf", b"zip")) as compilation:
			P.traiter()
		compilation.assert_called_once_with("13", {})
		self.assertEqual(len(self.traitees), 45)

	def test_pas_de_second_travailleur_et_pas_de_pdf_si_compte_desactive(self):
		self.verrou.acquire.return_value = False
		P.traiter()
		self.db.commit.assert_not_called()
		self.verrou.acquire.return_value = True
		self.db.get_value.return_value = False
		self.docs = {1: self.docs[1]}
		P.traiter()
		self.assertIn("Accès refusé", self.docs[1].pdf_agent_erreur)
		self.assertFalse(self.traitees)
