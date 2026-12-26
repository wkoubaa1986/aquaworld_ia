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
			(service, "dossier", Mock(return_value=self.d)), (service, "document", Mock(side_effect=lambda n, *a: self.docs[n])),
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

	def test_apercu_controle_contenu_final(self):
		a = agent.enregistrer("M", {**self.contenu, "resume": "Capacité 19 L"})
		self.assertEqual(a["constats"][0]["valeur"], "19")
		self.assertFalse(self.docs)

	def test_refus_avant_insertion(self):
		for valeur in (True, "1", 2):
			with self.assertRaises(ValueError):
				agent.enregistrer("M", self.contenu, appliquer=valeur)
		frappe.has_permission.side_effect = frappe.PermissionError
		with self.assertRaises(frappe.PermissionError):
			agent.enregistrer("M", self.contenu, appliquer=1)
		self.assertFalse(self.docs)

	def preparer_lot(self, codes=("V1", "V2")):
		infos = {a: {"name": a, "item_name": "Filtre", "attributs": []} for a in codes}
		self.ctx["variantes"] = list(infos.values())
		self.d.variantes = [frappe._dict(article=a, name="ligne-" + a) for a in codes]
		agent.enregistrer("M", self.contenu, appliquer=1)
		m = self.docs["DOC-1"]
		m.statut = "Validé"
		V.mere_courante.return_value = m
		frappe.db.get_value.side_effect = lambda dt, nom, *a, **k: nom[6:] if dt == "Dossier Produit Variante" else m.contenu_json
		frappe.db.sql.side_effect = lambda q, *a, **k: [self.d] if "lock in share mode" in q else [(len(self.docs),)]
		for module, nom, objet in (
			(V, "dernieres_fiches", Mock(return_value={})), (V, "logo_du_dossier", Mock(return_value=None)),
			(V.O, "photos_articles", lambda articles: {a: [] for a in articles}), (V.O, "charger", lambda photos: {}),
			(agent.C, "article_lisible", lambda a: a), (agent.C, "info_article", infos.__getitem__),
			(service, "categories_caracteristiques", lambda d: []),
			(service, "presentation_actuelle", lambda ctx, *args: ctx), (frappe, "enqueue", Mock()),
		):
			self.enterContext(patch.object(module, nom, objet))

	def test_lot_deux_modes_echec_isole_et_rejeu(self):
		self.preparer_lot()
		lot = [{"code": "V1", "specificites": {"specificites": "Cuve bleue", "caracteristiques": [
			{"nom": "Débit", "valeur": "20", "source": "S1 p.2"}]}}, {"code": "Hors", "specificites": {}},
			{"code": "V2", "contenu": {"titre": "Autre", "sections": []}}]
		apercu = agent.enregistrer("M", variantes=lot)
		self.assertIn("erreur", apercu["variantes"][1])
		self.assertEqual(len(self.docs), 1)
		frappe.enqueue.assert_not_called()
		r = agent.enregistrer("M", variantes=lot, appliquer=1)
		self.assertEqual(r["pdf_demandes"], ["DOC-2", "DOC-3"])
		frappe.enqueue.assert_called_once()
		self.assertTrue(frappe.enqueue.call_args.kwargs["enqueue_after_commit"])
		frappe.db.rollback.assert_not_called()
		frappe.db.commit.assert_not_called()
		f = json.loads(self.docs["DOC-2"].contenu_json)
		self.assertEqual([s["texte"] for s in f["sections"]], ["Cuve bleue", "Eau"])
		self.assertEqual(f["caracteristiques"][0]["source"], "S1 p.2")
		self.assertEqual(json.loads(self.docs["DOC-3"].contenu_json)["sections"], [])
		plan = V.plan(self.d)
		for v in list(self.docs.values())[1:]:
			self.assertEqual(v.empreinte_variante, plan["lignes"][v.variante]["empreinte"])
			self.assertEqual(v.version_mere, "DOC-1")
			V.dernieres_fiches.return_value[v.variante] = v
		self.docs["DOC-2"].pdf = "déjà fait"
		self.assertEqual(agent.enregistrer("M", variantes=lot, appliquer=1)["pdf_demandes"], ["DOC-3"])
		self.assertEqual(len(self.docs), 3)

	def test_modele_epargne_et_codes_distincts(self):
		self.preparer_lot()
		lot = [{"code": "V1", "specificites": {}}]
		with patch.object(V, "lire_modele", return_value=frappe._dict(name="F", variante="V1")):
			r = agent.enregistrer("M", variantes=lot, appliquer=1)
			self.assertIn("protégée", r["variantes"][0]["erreur"])
		with self.assertRaises(ValueError):
			agent.enregistrer("M", variantes=lot * 2)
		frappe.enqueue.assert_not_called()

	def test_verdict_hors_contenu_et_validation_recalculee(self):
		from aquaworld_ia.documents_produit import constats, latex
		import pymupdf

		donnees = dict(self.contenu, resume="Débit 765 L", points_a_verifier=[], redaction_agent={"constats": []})
		agent.enregistrer("M", donnees, appliquer=1)
		v = self.docs["DOC-1"]
		self.assertNotIn("redaction_agent", json.loads(v.contenu_json))
		ctx = json.loads(v.contexte_json)
		self.assertEqual(ctx["redaction_agent"]["constats"][0]["valeur"], "765")
		ctx["redaction_agent"]["constats"] = []
		v.contexte_json = json.dumps(ctx)
		self.assertTrue(constats.recalculer(v)["constats"])
		with pymupdf.open() as pdf:
			pdf.new_page()
			composition = ("", pdf.tobytes(), b"")
		with patch.object(latex, "composer", return_value=composition), patch.object(latex, "save_file") as sauver:
			with self.assertRaisesRegex(ValueError, "Constats ouverts"):
				latex.generer_pdf(v, valider=True)
			sauver.assert_not_called()
		self.assertEqual(v.statut, "Brouillon")

	def test_45_variantes_un_conflit_et_reprise_sans_reecriture(self):
		codes = [f"V{i}" for i in range(45)]
		self.preparer_lot(codes)
		lire = frappe.db.get_value.side_effect

		def occupe(dt, nom, *args, **kw):
			if dt == "Dossier Produit Variante":
				self.assertEqual(kw, {"for_update": True, "wait": False})
				if nom == "ligne-V5":
					raise frappe.QueryTimeoutError()
			return lire(dt, nom, *args, **kw)

		frappe.db.get_value.side_effect = occupe
		lot = [{"code": a, "specificites": {}} for a in codes]
		r = agent.enregistrer("M", variantes=lot, appliquer=1)
		self.assertIn("en cours", r["variantes"][5]["erreur"])
		self.assertEqual(len(r["pdf_demandes"]), 44)
		frappe.enqueue.assert_called_once()
		self.assertFalse(any(c.args[-1] is True for c in service.dossier.call_args_list[2:]))
		for v in list(self.docs.values())[1:]:
			V.dernieres_fiches.return_value[v.variante] = v
			v.pdf = "ok" if v.variante != "V6" else None
		frappe.db.get_value.side_effect = lire
		r = agent.enregistrer("M", variantes=[lot[5], {"code": "V6", "reprendre": 1}, lot[7]], appliquer=1)
		self.assertEqual(len(r["pdf_demandes"]), 2)
		self.assertEqual(len(self.docs), 46)
		self.assertTrue(r["variantes"][1]["identique"])

	def test_perte_d_acces_a_une_variante(self):
		self.preparer_lot()
		agent.C.article_lisible = Mock(side_effect=lambda a: a if a != "V1" else self.refuser())
		lot = [{"code": a, "specificites": {}} for a in ("V1", "V2")]
		r = agent.enregistrer("M", variantes=lot, appliquer=1)
		self.assertIn("Accès refusé", r["variantes"][0]["erreur"])
		self.assertTrue(r["variantes"][1]["applique"])

	@staticmethod
	def refuser():
		raise frappe.PermissionError()

	def test_erreur_insertion_isolee(self):
		self.preparer_lot()
		creer = service.nouvelle_version

		def inserer(*args, **kw):
			if kw["variante"] == "V1":
				raise ValueError("Échec d’insertion")
			return creer(*args, **kw)

		with patch.object(service, "nouvelle_version", side_effect=inserer):
			lot = [{"code": a, "specificites": {}} for a in ("V1", "V2")]
			r = agent.enregistrer("M", variantes=lot, appliquer=1)
			self.assertEqual(r["variantes"][0]["erreur"], "Échec d’insertion")
			self.assertTrue(r["variantes"][1]["applique"])
			frappe.db.rollback.assert_called_once_with(save_point="variante_agent")

	def test_paquets_en_parallele_verrou_exclusif_par_ligne(self):
		from concurrent.futures import ThreadPoolExecutor
		from threading import Barrier, Event, Lock

		self.preparer_lot()
		lire = frappe.db.get_value.side_effect
		verrous = {r.name: Lock() for r in self.d.variantes}
		ensemble, liberer = Barrier(3, timeout=5), Event()

		def verrou(dt, nom, *args, **kw):
			if dt == "Dossier Produit Variante":
				if not verrous[nom].acquire(blocking=kw["wait"]):
					raise frappe.QueryTimeoutError()
				ensemble.wait()
				if not liberer.wait(5):
					raise ValueError("Écriture non libérée")
			return lire(dt, nom, *args, **kw)

		def envoyer(code):
			return agent.enregistrer("M", variantes=[{"code": code, "specificites": {}}], appliquer=1)["variantes"][0]

		frappe.db.get_value.side_effect = verrou
		with ThreadPoolExecutor(max_workers=2) as pool:
			ecritures = [pool.submit(envoyer, a) for a in ("V1", "V2")]
			ensemble.wait()
			try:
				self.assertIn("en cours", envoyer("V1")["erreur"])
			finally:
				liberer.set()
			self.assertTrue(all(f.result()["applique"] for f in ecritures))

	def test_reprendre_seul_changement_de_statut_sans_reecrire_ni_effacer_un_point(self):
		self.preparer_lot()
		m = self.docs["DOC-1"]
		m.statut = "Brouillon"
		autre = V.POINT_MERE + " selon la notice"
		lot = [{"code": "V1", "specificites": {"resume": "Bleu", "points_a_verifier": [autre]}},
			{"code": "V2", "contenu": dict(self.contenu, resume="Vert")}]
		agent.enregistrer("M", variantes=lot, appliquer=1)
		for v in list(self.docs.values())[1:]:
			V.dernieres_fiches.return_value[v.variante] = v
		m.statut = "Validé"
		reprise = [dict(code=v["code"], reprendre=1) for v in lot]
		self.d.consignes_variantes = "Autre règle"
		refus = agent.enregistrer("M", variantes=reprise, appliquer=1)
		self.assertTrue(all("changé" in v["erreur"] for v in refus["variantes"]))
		self.d.consignes_variantes = ""
		agent.enregistrer("M", variantes=reprise)
		self.assertEqual(len(self.docs), 3)
		r = agent.enregistrer("M", variantes=reprise, appliquer=1)
		self.assertEqual(r["pdf_demandes"], ["DOC-4", "DOC-5"], r)
		for i, code in enumerate(("V1", "V2")):
			ancien, nouveau = self.docs[f"DOC-{2+i}"], self.docs[f"DOC-{4+i}"]
			contenu = json.loads(ancien.contenu_json)
			contenu["points_a_verifier"] = [autre] if not i else []
			self.assertEqual(json.loads(nouveau.contenu_json), contenu)
			self.assertEqual(nouveau.empreinte_variante, V.plan(self.d)["lignes"][code]["empreinte"])
			self.assertFalse(json.loads(ancien.contexte_json)["fiche_variante"]["mere_validee"])
			self.assertTrue(json.loads(nouveau.contexte_json)["fiche_variante"]["mere_validee"])
