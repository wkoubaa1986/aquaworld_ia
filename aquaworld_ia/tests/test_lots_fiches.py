import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import lots_fiches as L
from aquaworld_ia.tests import test_actualisation_fiche as mere


class Actualiser(unittest.TestCase):
	def setUp(self):
		self.t = mere.TestActualisation()
		self.t.setUp()
		self.addCleanup(self.t.doCleanups)
		self.enterContext(patch.object(frappe, "session", frappe._dict(user="auteur")))
		self.article = self.enterContext(patch.object(L.C, "article_lisible"))
		self.commentaire = self.enterContext(patch.object(L, "commenter"))

	def test_reprise_et_suite(self):
		self.t.ctx["mise_en_page"] = {"hauteur_photo": 40}
		r = L.actualiser_fiche(code="M", domaines=["presentation"])
		self.assertEqual(len(self.t.docs), 1)
		self.assertEqual(r["suivant"], "actualiser_fiche")
		self.assertEqual(r["bloquants"], 0)
		self.commentaire.assert_not_called()
		for _ in range(2):
			b = L.actualiser_fiche(**r["suite"]["arguments"])
			self.assertEqual(b["suivant"], "apercu_fiche")
		self.assertEqual(len(self.t.docs), 2)
		self.commentaire.assert_called_once()

	def test_donnees_seules_et_droits(self):
		self.t.ctx["article"]["description"] = "Pompe"
		self.t.ctx["mise_en_page"] = {"hauteur_photo": 40}
		r = L.actualiser_fiche(document="V0", domaines=["donnees"], appliquer=1)
		self.assertFalse(r["pret_a_valider"])
		self.assertEqual(r["suivant"], "dossier_redaction")
		self.assertEqual(r["redaction"]["arguments"]["precedente"], "V0")
		self.assertEqual(len(self.t.docs), 1)
		self.article.return_value.check_permission.side_effect = frappe.PermissionError()
		with self.assertRaises(frappe.PermissionError):
			L.actualiser_fiche(code="M", appliquer=1)


class Synchroniser(unittest.TestCase):
	def setUp(self):
		from aquaworld_ia.tests import test_synchronisation_fiches as sync

		self.t = sync.TestSynchronisation()
		self.t.setUp()
		self.addCleanup(self.t.doCleanups)
		self.t.nouvelle()
		self.commenter = self.enterContext(patch.object(L, "commenter"))
		self.enterContext(patch.object(frappe, "session", frappe._dict(user="auteur")))
		self.enterContext(patch.object(frappe, "get_doc", return_value=Mock(name="R")))
		self.enterContext(patch.object(L.R, "conserver"))
		self.enterContext(patch.object(L.R, "dernier", return_value=None))
		self.enterContext(patch.object(L.constats, "recalculer", return_value={"constats": [], "leves": []}))

	def test_simulation_sans_ecriture_rejeu_et_reprise(self):
		r = L.synchroniser_variantes("M", [])
		self.assertEqual(r["classes"], {"rattachement": 3})
		self.assertEqual(r["suivant"], L.SYNC)
		self.commenter.assert_not_called()
		frappe.get_doc.assert_not_called()
		with patch.object(L.Y.service, "nouvelle_version", side_effect=lambda *a, **kw:
				self.t.creer(*a, **kw) if kw["variante"] != "B" else self.refuser()):
			r = L.synchroniser_variantes(**r["suite"]["arguments"])
		self.assertEqual(r["succes"], ["A", "C"])
		self.assertEqual(r["echecs"][0]["code"], "B")
		r = L.synchroniser_variantes("M", appliquer=1)
		self.assertEqual(r["succes"], ["B"])
		r = L.synchroniser_variantes("M", appliquer=1)
		self.assertEqual(r["classes"], {"a_jour": 3})
		self.assertEqual(r["suivant"], "valider_fiches_lot")
		self.assertEqual(r["suite"]["arguments"]["toutes"], 1)

	def refuser(self):
		raise frappe.PermissionError()

	def test_file_longue_et_verrou(self):
		with patch.object(L, "SEUIL_SYNC", 2), patch.object(L.service, "programmer", return_value="token") as file:
			r = L.synchroniser_variantes("M", appliquer=1)
			self.assertEqual(r["suivant"], "suivre_lot_fiches")
			file.assert_called_once()
			self.commenter.assert_not_called()
		with patch.object(L.R, "occupe", return_value=True), patch.object(L.R, "dernier", return_value=None):
			with self.assertRaisesRegex(ValueError, "traitement"):
				L.synchroniser_variantes("M", appliquer=1)

	def test_dossier_entier_au_dela_de_la_limite_des_listes_explicites(self):
		d = frappe._dict(variantes=[frappe._dict(article=str(i)) for i in range(251)])
		self.assertEqual(len(L.Y.selection(d, [])), 251)
		with self.assertRaises(ValueError):
			L.Y.selection(d, [v.article for v in d.variantes])


class File(unittest.TestCase):
	def setUp(self):
		from copy import deepcopy
		from aquaworld_ia.tests import test_synchronisation_fiches as sync
		import pymupdf

		self.t = sync.TestSynchronisation()
		self.t.setUp()
		self.addCleanup(self.t.doCleanups)
		self.d = self.t.d
		self.rapports = {}
		self.fichiers = {}
		self.a = L.validation_agent
		from datetime import datetime
		for module in (L, L.R, self.a):
			self.enterContext(patch.object(module, "now_datetime", datetime.now))
		self.enterContext(patch.object(frappe, "session", frappe._dict(user="auteur")))
		self.enterContext(patch.object(frappe, "only_for"))
		self.enterContext(patch.object(frappe, "set_user"))
		self.enterContext(patch.object(frappe, "has_permission"))
		self.enterContext(patch.object(frappe, "get_doc", side_effect=self.creer_lot))
		self.enterContext(patch.object(L.service, "programmer", side_effect=self.programmer))
		self.enterContext(patch.object(L.R, "conserver", side_effect=lambda r: self.rapports.update({r["lot"]: deepcopy(r)})))
		self.enterContext(patch.object(L.R, "dernier", side_effect=self.dernier))
		self.enterContext(patch.object(L.traitement, "_progres", side_effect=self.progres))
		self.enterContext(patch.object(L.V, "joindre_pdf_article", return_value=True))
		self.enterContext(patch.object(self.a.confirmations, "note_validation", return_value=""))
		self.enterContext(patch.object(L.constats, "recalculer", return_value={"constats": [], "leves": []}))
		self.enterContext(patch.object(self.a.latex, "preparer", side_effect=self.preparer))
		with pymupdf.open() as pdf:
			pdf.new_page()
			self.pdf = pdf.tobytes()
		self.enterContext(patch.object(self.a.latex, "compiler", return_value=(self.pdf, b"zip")))
		self.enterContext(patch.object(self.a.latex, "enregistrer_pdf", side_effect=self.enregistrer))
		frappe.db.get_value.side_effect = lambda *a, **kw: 1
		for v in self.t.docs.values():
			v.update(add_comment=Mock(), rtl=False)
		self.noms = [f.name for f in self.t.fiches.values()]

	def creer_lot(self, champs):
		return frappe._dict(champs, name=str(len(self.rapports)), flags=frappe._dict(), insert=Mock())

	def dernier(self, **filtres):
		from copy import deepcopy

		for r in reversed(list(self.rapports.values())):
			if all(r.get("lot" if k == "name" else k) == v for k, v in filtres.items()):
				return deepcopy(r)

	def programmer(self, d, methode, lot):
		d.update(etat_traitement="En attente", token_traitement=lot, debut_traitement=L.now_datetime())
		return lot

	def progres(self, nom, token, message, pourcentage, etat):
		self.d.update(etat_traitement=etat, progression=pourcentage)

	def preparer(self, c, ctx, *a, valide=False):
		return c["titre"] + str(valide), {}

	def enregistrer(self, v, tex, pdf, archive, valider=False):
		v.pdf = "/" + v.name + ".pdf"
		self.fichiers[v.pdf] = pdf
		if valider:
			v.statut = "Validé"
		return dict(pdf=v.pdf, pages=1)

	def executer(self, reponse):
		lot = reponse["lot"]
		L.executer(self.d.name, self.d.token_traitement, "auteur", lot)
		r = self.rapports[lot]
		self.assertEqual(r["etat"], "Terminé", r.get("erreur"))
		return L.resultat_documents(r)

	def test_empreinte_sur_chaque_apercu_et_rejeu(self):
		import json

		attente = L.valider_fiches_lot(code="M", toutes=1)
		self.assertEqual(attente, L.valider_fiches_lot(code="M", toutes=1))
		sim = self.executer(attente)
		self.assertEqual(sim["totaux"], {"admissible": 3}, sim)
		self.assertFalse(self.fichiers)
		self.assertEqual(sim["jeton_lot"], L.jeton(sim["documents"]))
		self.assertTrue(all(l["pages"] == 1 for l in sim["documents"]))
		v = self.t.fiches["B"]
		v.contenu_json = json.dumps(dict(json.loads(v.contenu_json), titre="Modification"))
		args = sim["suite"]["arguments"]
		rapport = self.executer(L.valider_fiches_lot(**args))
		self.assertEqual(rapport["totaux"], {"validé": 2, "refusé": 1}, rapport)
		self.assertIn("périmée", rapport["echecs"][0]["raison"])
		self.assertEqual(self.executer(L.valider_fiches_lot(**args))["totaux"], {"déjà validé": 2, "refusé": 1})
		self.assertEqual(self.a.latex.enregistrer_pdf.call_count, 2)
		self.assertEqual(self.a.latex.compiler.call_count, 5)
		self.assertIn(rapport["lot"], self.t.fiches["C"].add_comment.call_args.kwargs["text"])

	def test_selection_et_jeton(self):
		for args in (dict(code="M"), dict(documents=[]), dict(code="M", toutes=True),
				dict(code="M", variantes=["B", "B"]), dict(documents=self.noms, toutes=1),
				dict(code="M", toutes=1, appliquer=1)):
			with self.assertRaises(ValueError):
				L.valider_fiches_lot(**args)
		r = self.executer(L.valider_fiches_lot(documents=[*self.noms, self.t.m.name]))
		self.assertEqual(r["documents"][0]["document"], self.t.m.name)
		for changement in (dict(documents=self.noms), dict(jeton_lot="a" * 64)):
			with self.assertRaisesRegex(ValueError, "Jeton"):
				L.valider_fiches_lot(**dict(r["suite"]["arguments"], **changement))

	def test_simulations_equivalentes_par_code_et_par_liste(self):
		gamme = self.executer(L.valider_fiches_lot(code="M", toutes=1))
		liste = self.executer(L.valider_fiches_lot(code="M", variantes=["B", "A", "C"]))
		self.assertEqual(gamme["jeton_lot"], liste["jeton_lot"])
		for sim, statut in ((gamme, "validé"), (liste, "déjà validé")):
			rapport = self.executer(L.valider_fiches_lot(**sim["suite"]["arguments"]))
			self.assertEqual(rapport["totaux"], {statut: 3})

	def test_mere_non_validee_points_et_derniere_version(self):
		import json

		self.t.m.statut = "Brouillon"
		s = self.executer(L.valider_fiches_lot(code="M", toutes=1))
		self.assertEqual(s["totaux"], {"refusé": 3})
		self.assertIn("d’abord", s["echecs"][0]["raison"])
		self.t.m.statut = "Validé"
		v = self.t.fiches["A"]
		v.contenu_json = json.dumps(dict(json.loads(v.contenu_json), points_a_verifier=["Contrôle"]))
		s = self.executer(L.valider_fiches_lot(code="M", toutes=1))
		self.assertEqual(s["documents"][0]["points_a_verifier"], ["Contrôle"])
		self.t.fiches["B"] = frappe._dict(name="Autre")
		r = self.executer(L.valider_fiches_lot(**s["suite"]["arguments"]))
		self.assertEqual(r["totaux"], {"validé": 1, "refusé": 2})
		self.assertIn("dernière", r["echecs"][1]["raison"])

	def test_brouillon_plus_recent_aucune_ecriture_et_suivi_historique(self):
		with patch.object(L.V, "derniere_validee", return_value=self.t.m):
			ancien = self.executer(L.valider_fiches_lot(code="M", toutes=1))
			self.t.nouvelle()
			m = self.t.courante
			m.statut = "Brouillon"
			self.a.latex.compiler.reset_mock()
			L.service.programmer.reset_mock()
			frappe.get_doc.reset_mock()
			for appliquer in (0, 1):
				for r in (L.Y.synchroniser_variantes("M", appliquer=appliquer),
						L.synchroniser_variantes("M", appliquer=appliquer),
						L.valider_fiches_lot(code="M", toutes=1, appliquer=appliquer),
						L.valider_fiches_lot(documents=self.noms, appliquer=appliquer),
						L.valider_fiches_lot(**ancien["suite"]["arguments"])):
					self.assertEqual(r["mere_en_attente"]["document"], m.name)
					self.assertFalse(r["applique"])
					self.assertEqual(r["suite"], L.appel("diagnostiquer_fiche", document=m.name))
			r = L.suivre_lot_fiches(lot=ancien["lot"])
			self.assertEqual(r["totaux"], ancien["totaux"])
			self.assertEqual(r["mere_en_attente"]["numero"], m.numero)
			self.assertFalse(r["pret_a_valider"])
			self.assertEqual(r["suite"], L.appel("diagnostiquer_fiche", document=m.name))
			self.rapports.clear()
			self.assertEqual(L.suivre_lot_fiches(code="M")["suite"], r["suite"])
			self.a.latex.compiler.assert_not_called()
			frappe.get_doc.assert_not_called()
			L.service.programmer.assert_not_called()
			self.assertFalse(self.fichiers)
			self.assertEqual(len(self.t.docs), 5)
			self.assertEqual(L.valider_fiches_lot(documents=[m.name])["etat"], "En attente")

	def test_nouveau_brouillon_pendant_attente_en_file(self):
		sim = self.executer(L.valider_fiches_lot(code="M", toutes=1))
		lot = L.valider_fiches_lot(**sim["suite"]["arguments"])["lot"]
		self.t.nouvelle()
		self.t.courante.statut = "Brouillon"
		with patch.object(L.V, "derniere_validee", return_value=self.t.m):
			frappe.db.get_value.side_effect = lambda dt, *a, **kw: 1 if dt == "User" else lot
			L.executer(self.d.name, self.d.token_traitement, "auteur", lot)
			r = L.suivre_lot_fiches(lot=lot)
			self.assertEqual(r["etat"], "Échec")
			self.assertEqual(r["suite"]["arguments"]["document"], self.t.courante.name)
			self.assertEqual(r["traites"], 0)
			self.assertFalse(self.fichiers)

	def test_refus_conserve_et_erreur_isolee(self):
		p = L.constats.constat("nombre_absent", "titre", "8", "Absent", "Vérifier")
		L.constats.recalculer.side_effect = lambda v, pages: {"constats": [p] if v.variante == "B" else []}
		s = self.executer(L.valider_fiches_lot(code="M", variantes=["A", "B", "C", "X"]))
		self.assertEqual(s["resume"], {"nombre_absent": 1})
		self.assertEqual(s["bloquants"], 1)
		L.constats.recalculer.side_effect = None
		self.a.latex.enregistrer_pdf.side_effect = [frappe.PermissionError(), {"pdf": "/c", "pages": 1}]
		r = self.executer(L.valider_fiches_lot(**s["suite"]["arguments"]))
		self.assertEqual(r["totaux"], {"validé": 1, "refusé": 3})
		self.assertIn("Accès refusé", r["echecs"][0]["raison"])
		self.assertEqual(r["succes"], [self.t.fiches["C"].name])

	def test_pdf_seul_contenu_et_statut_intacts(self):
		self.enterContext(patch.object(L.C, "octets", side_effect=self.fichiers.__getitem__))
		avant = {n: (v.contenu_json, v.statut) for n, v in self.t.docs.items()}
		s = self.executer(L.regenerer_pdf_lot(code="M", toutes=1))
		self.assertEqual(s["totaux"], {"à régénérer": 4}, s)
		self.assertFalse(self.fichiers)
		for statut in ("régénéré", "inchangé"):
			r = self.executer(L.regenerer_pdf_lot(**s["suite"]["arguments"]))
			self.assertEqual(r["totaux"], {statut: 4}, r)
		self.assertEqual(self.a.latex.enregistrer_pdf.call_count, 4)
		for n, v in self.t.docs.items():
			self.assertEqual(avant[n], (v.contenu_json, v.statut))
			v.add_comment.assert_called_once()

	def test_pdf_erreur_isolee(self):
		L.constats.recalculer.side_effect = ValueError("Ancienne version")
		self.a.latex.compiler.side_effect = [ValueError("Police absente"), (self.pdf, b""), (self.pdf, b"")]
		r = self.executer(L.regenerer_pdf_lot(documents=self.noms, appliquer=1))
		self.assertEqual(r["totaux"], {"refusé": 1, "régénéré": 2})
		self.assertIn("Police absente", r["echecs"][0]["raison"])
		self.assertEqual(r["bloquants"], 2)

	def test_suivi_actif_archive_et_perte_de_droits(self):
		lancement = L.valider_fiches_lot(code="M", toutes=1)
		natif = Mock(return_value=dict(progression=12, message_traitement="En cours"))
		en_cours = L.suivre_lot_fiches(code="M", suivi=natif)
		natif.assert_called_once_with("D")
		self.assertEqual(en_cours["progression"], 12)
		self.assertEqual(en_cours["suite"], lancement["suite"])
		self.executer(lancement)
		ancien = L.suivre_lot_fiches(lot=lancement["lot"])
		self.assertEqual(ancien["suivant"], L.VALIDER)
		self.assertEqual(ancien["traites"], 3)
		L.regenerer_pdf_lot(documents=self.noms)
		with patch.object(L.C, "article_lisible", side_effect=frappe.PermissionError()):
			b = L.suivre_lot_fiches(lot=lancement["lot"])
		self.assertEqual(b["etat"], "Terminé")
		self.assertEqual(len(b["echecs"]), 3)
		self.assertFalse(b["succes"])
		self.assertNotIn("pdf", b["documents"][0])
		with self.assertRaises(ValueError):
			L.suivre_lot_fiches(lot="inconnu")

	def test_reprise_apres_panne_sans_recomposer_les_succes(self):
		s = self.executer(L.valider_fiches_lot(code="M", toutes=1))
		args = s["suite"]["arguments"]
		self.a.latex.compiler.side_effect = [(self.pdf, b""), ValueError("Échec PDF"), (self.pdf, b"")]
		r = self.executer(L.valider_fiches_lot(**args))
		self.assertEqual(r["totaux"], {"validé": 2, "refusé": 1})
		self.a.latex.compiler.reset_mock(side_effect=True)
		r = self.executer(L.valider_fiches_lot(**args))
		self.assertEqual(r["totaux"], {"déjà validé": 2, "validé": 1})
		self.a.latex.compiler.assert_called_once()
		self.assertEqual(sum(bool(l.get("deja_fait")) for l in r["documents"]), 2)

	def test_compte_desactive_et_travail_remplace(self):
		for remplace in (False, True):
			lot = L.valider_fiches_lot(code="M", toutes=1)["lot"]
			frappe.db.get_value.side_effect = lambda dt, *a, **kw: 0 if dt == "User" else ("autre" if remplace else lot)
			L.executer(self.d.name, lot, "auteur", lot)
			self.assertEqual(self.rapports[lot]["etat"], "En attente" if remplace else "Échec")
		self.a.latex.compiler.assert_not_called()

	def test_file_longue_continue_le_meme_rapport(self):
		lancement = L.valider_fiches_lot(code="M", toutes=1)
		lot = lancement["lot"]
		with patch.object(L, "monotonic", side_effect=[0, 1, 2750]):
			L.executer(self.d.name, self.d.token_traitement, "auteur", lot)
		self.assertEqual(len(self.rapports[lot]["documents"]), 1)
		self.assertEqual(self.rapports[lot]["etat"], "En attente")
		self.assertEqual(self.executer(lancement)["totaux"], {"admissible": 3})
		self.assertEqual(self.a.latex.compiler.call_count, 3)

	def test_45_variantes_simulation_application_et_rejeu(self):
		for i in range(42):
			code = f"X-{i}"
			v = frappe._dict(self.t.fiches["A"], name=f"F-{i}", variante=code, add_comment=Mock())
			self.t.fiches[code] = self.t.docs[v.name] = v
			self.d.variantes.append(frappe._dict(article=code))
		s = self.executer(L.valider_fiches_lot(code="M", toutes=1))
		self.assertEqual(s["totaux"], {"admissible": 45})
		self.assertFalse(self.fichiers)
		for statut in ("validé", "déjà validé"):
			r = self.executer(L.valider_fiches_lot(**s["suite"]["arguments"]))
			self.assertEqual(r["totaux"], {statut: 45})
			self.assertEqual(len(self.fichiers), 45)
		self.assertEqual(self.a.latex.compiler.call_count, 90)
		for v in self.t.fiches.values():
			v.add_comment.assert_called_once()
