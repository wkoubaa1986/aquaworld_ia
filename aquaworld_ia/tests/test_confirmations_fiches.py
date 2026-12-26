import copy
import datetime
import json
import unittest
from unittest.mock import Mock, call, patch

import frappe

from aquaworld_ia.documents_produit import confirmations as F, constats as K, redaction, service, structure as S
from aquaworld_ia.patches import confirmations_fiches as reprise


class TestConfirmations(unittest.TestCase):
	def setUp(self):
		self.ctx = dict(article={"name": "M"}, variantes=[dict(name=a, item_name=a, attributs=[]) for a in ("A", "B")],
			sources=[], images=[])
		self.row = dict(nom="Débit", valeur="50", unite="L", source="Saisie manuelle")
		self.c = S.normaliser(dict(titre="Filtre", caracteristiques=[self.row]), self.ctx)
		self.v = frappe._dict(name="V", dossier="D", type_document=S.TYPES[0], statut="Validé", langue="fr",
			contenu_json=json.dumps(self.c), contexte_json=json.dumps(self.ctx), empreinte_context=S.empreinte(self.ctx))
		self.preuve, = reprise.reprendre(self.v, [], [])
		self.actives = self.enterContext(patch.object(F, "actives", return_value=[self.preuve]))

	def test_reprise_origines_et_historique(self):
		self.assertEqual((self.preuve["confirme_par"], self.preuve["confirme_le"]), (F.INCONNU, F.INCONNU))
		self.assertEqual(self.preuve["origine"], "V")
		self.assertEqual(self.preuve, next(reprise.reprendre(self.v, [], [])))
		version = frappe._dict(data=json.dumps({"changed": [["statut", "Brouillon", "Validé"]]}),
			owner="relecteur", creation="2026-03-01")
		self.assertEqual(reprise.validation([version], []), ("relecteur", "2026-03-01"))
		self.assertFalse(list(reprise.reprendre(self.v, [version], ["<p>Validation par l’agent MCP Articles · …</p>"])))
		version.owner = "articles.chatgpt@aquaworld.local"
		self.assertFalse(list(reprise.reprendre(self.v, [version], [])))
		self.v.statut = "Brouillon"
		self.assertFalse(list(reprise.reprendre(self.v, [], [])))

	def test_reprise_sources_multiples_et_rejeu_patch(self):
		sources = ["Information de l’entreprise (13/11/2026)", "Confirmation de l’entreprise du 15/12/2026",
			"rubrique fournie « Entretien » — saisie manuelle"]
		self.v.contenu_json = json.dumps(dict(sections=[dict(titre=str(i), texte="info", source="Article M ; " + s)
			for i, s in enumerate([*sources, "Saisie manuelle imaginée", "Article M"])]))
		ecrites = {}
		def lire(dt, **kw):
			return {F.TABLE: list(ecrites), "Dossier Produit": ["D"], "Document Produit": ["V"]}.get(dt, [])
		with patch.object(frappe, "db", Mock()), patch.object(frappe, "get_all", lire), \
				patch.object(frappe, "get_doc", return_value=self.v), \
				patch.object(F, "enregistrer", side_effect=lambda p, _: ecrites.update({p["cle_reprise"]: p})) as ajout:
			reprise.execute()
			reprise.execute()
		self.assertEqual(ajout.call_count, 3)
		self.assertEqual([p["libelle"] for p in ecrites.values()], sources)

	def examiner(self, **champs):
		c = S.normaliser(dict(titre="Filtre", caracteristiques=[dict(self.row, **champs)]), self.ctx)
		return {p["code"] for p in K.examiner(c, self.ctx, dossier="D")["constats"]}

	def test_portee_intitule_et_valeurs(self):
		self.assertFalse(self.examiner(nom=" DEBIT "))
		self.assertFalse(self.examiner(article="A"))
		self.assertIn("source_inconnue", self.examiner(nom="Hauteur"))
		self.assertIn("source_inconnue", self.examiner(source="Information de l’entreprise (13/11/2026)"))
		self.preuve["article"] = "A"
		self.assertFalse(self.examiner(article="A"))
		for autre in ("", "B"):
			self.assertEqual(self.examiner(article=autre), {"source_inconnue", "nombre_absent"})
		self.assertIn("confirmation_perimee", self.examiner(article="A", valeur="51"))
		self.assertIn("confirmation_perimee", self.examiner(article="A", unite="kg"))
		self.preuve["nature"] = "sections"
		self.assertIn("source_inconnue", self.examiner(article="A"))

	def test_aucune_autopreuve_ni_conformite(self):
		self.preuve["texte"] = "50 NSF\nL"
		self.assertEqual(self.examiner(valeur="50 NSF"), {"conformite_absente"})
		self.actives.return_value = []
		self.ctx["confirmations"] = [self.preuve]
		j = dict(endroit="caracteristiques.0", valeur="50", source="Saisie manuelle", raison="Je confirme")
		bilan = K.examiner(self.c, self.ctx, dossier="D", justifications=[j])
		self.assertFalse(bilan["leves"])
		self.assertEqual([p["code"] for p in bilan["constats"]], ["source_inconnue", "nombre_absent"])

	def test_ecriture_sur_le_dossier_sans_role_particulier(self):
		with patch.object(frappe, "session", frappe._dict(user="relecteur")), patch.object(frappe, "has_permission") as droit, \
				patch.object(service, "document", return_value=self.v):
			droit.return_value = False
			self.assertFalse(F.habilite("D"))
			droit.assert_called_once_with("Dossier Produit", "write", doc="D")
			droit.return_value = True
			self.assertTrue(F.habilite("D"))
			with self.assertRaises(ValueError):
				F.confirmer("V", "", "", "", " ")
			for user in [*F.TECHNIQUES, "", "Guest"]:
				frappe.session.user = user
				with self.assertRaises(frappe.PermissionError):
					F.confirmer("V", "", "", "", "accord")

	def test_retrait_rejouable_du_role_de_dev(self):
		with patch.object(frappe, "db", Mock()), patch.object(frappe, "get_doc") as lire, \
				patch.object(frappe, "delete_doc") as supprimer:
			frappe.db.exists.side_effect = [True, False]
			reprise.retirer_ancien_role()
			reprise.retirer_ancien_role()
			lire.return_value.remove_roles.assert_called_once()
			supprimer.assert_called_once_with("Role", "Confirmation Fiches Produit", ignore_permissions=True)

	def test_geste_sur_dernier_brouillon_recontrole_et_sans_modifier_original(self):
		self.v.statut = "Brouillon"
		self.actives.return_value = []
		d = frappe._dict(name="D")
		for module, nom, objet in (
			(frappe, "session", frappe._dict(user="personne")), (frappe, "db", Mock()),
			(frappe, "has_permission", Mock(return_value=True)), (service, "document", Mock(return_value=self.v)),
			(service, "dossier", Mock(return_value=d)), (redaction, "derniere", Mock(return_value=self.v)),
			(redaction, "contexte_document", Mock(return_value=self.ctx)), (service, "corriger", Mock()),
			(F, "now_datetime", lambda: datetime.datetime(2026, 12, 1)), (F, "enregistrer", Mock())):
			self.enterContext(patch.object(module, nom, objet))
		avant = copy.deepcopy(self.v)
		for code in ("conformite_absente", "confirmation_perimee"):
			with self.assertRaises(ValueError):
				F.confirmer("V", "caracteristiques.0", code, "50", "test")
		F.enregistrer.assert_not_called()
		F.confirmer("V", "caracteristiques.0", "nombre_absent", "50", "Mesure consignée")
		p = F.enregistrer.call_args.args[0]
		self.assertEqual(p["confirme_par"], "personne")
		self.assertEqual(p["justification"], "Mesure consignée")
		self.assertIn("01/12/2026", p["libelle"])
		self.assertEqual(service.corriger.call_args.args[1]["caracteristiques"][0]["source"], p["libelle"])
		self.assertEqual(self.v, avant)
		service.dossier.assert_called_with("D")
		self.assertIn(unittest.mock.call("D", "write", verrou=True), service.dossier.call_args_list)
		redaction.derniere.return_value = frappe._dict(name="V2")
		with self.assertRaisesRegex(ValueError, "dernière"):
			F.confirmer("V", "caracteristiques.0", "nombre_absent", "50", "Mesure consignée")

	def test_remplacement_de_la_seule_ligne_et_du_seul_perimetre(self):
		actives = [dict(self.preuve, name="P"), dict(self.preuve, name="Variante", article="A")]
		doc = Mock()
		doc.name = "Nouvelle"
		with patch.object(frappe, "db", Mock()), patch.object(frappe, "get_doc", return_value=doc):
			F.enregistrer(dict(self.preuve, texte="60"), actives)
			frappe.db.set_value.assert_called_once_with(F.TABLE, "P", "etat", F.REMPLACE)
		self.assertEqual([p["name"] for p in actives], ["Variante", "Nouvelle"])
		self.preuve["etat"] = F.REMPLACE
		self.assertIn("source_inconnue", self.examiner())

	def test_agent_groupe_simule_rejoue_et_refuse_un_lot_invalide(self):
		self.v.statut = "Brouillon"
		contenu = dict(self.c, sections=[dict(titre="Usage", texte="Essai", source="")])
		self.v.contenu_json = json.dumps(contenu)
		docs = {"V": self.v}
		self.actives.return_value = []
		def corriger(name, c):
			docs["V2"] = frappe._dict(self.v, name="V2", contenu_json=json.dumps(c))
			return dict(name="V2")
		from aquaworld_ia.documents_produit import variantes as V
		dossier = frappe._dict(name="D")
		for module, nom, objet in (
			(frappe, "session", frappe._dict(user="articles.chatgpt@aquaworld.local")), (frappe, "db", Mock()),
			(service, "document", lambda nom, *a: docs[nom]), (service, "dossier", Mock(return_value=dossier)),
			(V, "mere_courante", lambda d: list(docs.values())[-1]),
			(redaction, "contexte_document", Mock(return_value=self.ctx)), (service, "corriger", Mock(side_effect=corriger)),
			(F, "now_datetime", lambda: datetime.datetime(2026, 12, 1)),
			(F, "enregistrer", Mock(side_effect=lambda p, liste: liste.append(p)))):
			self.enterContext(patch.object(module, nom, objet))
		lignes = [dict(endroit="caracteristiques.0", code="nombre_absent", valeur="50", paroles="Oui, 50 L."),
			dict(endroit="sections.0", code="source_inconnue", valeur="", paroles="Oui pour cet usage.")]
		def appeler(lot=lignes, appliquer=1):
			return F.confirmer_fiche("V", lot, appliquer)
		for changement in (dict(paroles="  "), dict(code="autre"), dict(valeur="51"), dict(origine="écran")):
			with self.assertRaises(ValueError):
				appeler([lignes[0], dict(lignes[1], **changement)])
		dossier.etat_traitement = "En cours"
		with self.assertRaisesRegex(ValueError, "traitement"):
			appeler()
		dossier.etat_traitement = ""
		r = appeler(appliquer=0)
		self.assertEqual(len(r["confirmations"]), 2)
		self.assertIn("50", r["confirmations"][0]["question"])
		F.enregistrer.assert_not_called()
		service.corriger.assert_not_called()
		r = appeler()
		self.assertEqual(r["document"], "V2")
		self.assertTrue(r["diagnostic"]["pret_a_valider"])
		self.assertEqual(r["suite"]["outil"], "apercu_fiche")
		self.assertEqual([p["justification"] for p in self.actives.return_value], [d["paroles"] for d in lignes])
		self.assertTrue(all(p["origine"] == "agent MCP" and p["confirme_par"] == frappe.session.user
			for p in self.actives.return_value))
		self.assertIn("agent MCP · 2", F.note_validation(docs["V2"]))
		self.assertTrue(appeler()["deja_confirme"])
		with self.assertRaisesRegex(ValueError, "dernière"):
			appeler([dict(lignes[0], paroles="Autre réponse")])
		self.assertEqual(F.enregistrer.call_count, 2)
		service.corriger.assert_called_once()
		frappe.db.commit.assert_not_called()

	def test_enregistrement_conformite_et_objet_explicite(self):
		self.v.statut = "Brouillon"
		row = dict(titre="Filtration", texte="Pré-filtre NSF et CE", source="Article M")
		c = S.normaliser(dict(titre="Filtre", sections=[row]), self.ctx)
		d = dict(code="conformite_absente", endroit="sections.0", valeur="NSF", paroles="Le préfiltre.")
		self.enterContext(patch.object(frappe, "session", frappe._dict(user="auteur")))
		self.enterContext(patch.object(F, "now_datetime", datetime.datetime.now))
		def preparer(**champs):
			return F._preparer(self.v, copy.deepcopy(c), K.verifier(c, self.ctx), [dict(d, **champs)], "écran", [])
		for champs in ({}, dict(objet="inconnu"), dict(objet="Composant"),
				dict(objet="Composant", composant="Membrane"), dict(objet="Composant", composant="pré-fil"),
				dict(objet="Produit complet", sigle="CE"), dict(objet="Produit complet", genre="information")):
			with self.assertRaises(ValueError):
				preparer(**champs)
		lignes, preuves = preparer(objet="Composant", composant="PRE filtre")
		p, = preuves
		self.assertEqual((p["genre"], p["composant"], p["sigle"]), ("conformité", "PRE filtre", "NSF"))
		self.assertIn("NSF", lignes[0]["question"])

	def test_definition_ne_couvre_que_son_sigle_sa_ligne_et_son_texte(self):
		row = dict(self.row, valeur="50 NSF CE")
		p = dict(self.preuve, texte="50 NSF CE\nL", genre="conformité", sigle="NSF", objet="Définition du sigle")
		self.actives.return_value = [p]
		def examiner(**modif):
			c = S.normaliser(dict(titre="Filtre", caracteristiques=[dict(row, **modif)]), self.ctx)
			return {(e["code"], e["valeur"]) for e in K.examiner(c, self.ctx, dossier="D")["constats"]}
		self.assertEqual(examiner(), {("conformite_absente", "CE"), ("nombre_absent", "50")})
		self.assertIn(("conformite_absente", "NSF"), examiner(nom="Produit certifié"))
		self.assertIn(("confirmation_perimee", row["source"]), examiner(valeur="50 NSF CE produit complet"))
		self.assertIn(("conformite_absente", "NSF"), examiner(valeur="50 NSF CE produit complet"))
		p["etat"] = F.REMPLACE
		self.assertIn(("conformite_absente", "NSF"), examiner())

	def test_declaration_heritee_et_variante_isolee(self):
		p = dict(self.preuve, texte="NSF\nL", genre="conformité", sigle="NSF", objet="Produit complet")
		self.actives.return_value = [p]
		def codes(variante):
			c = S.normaliser(dict(titre="Filtre", caracteristiques=[dict(self.row, valeur="NSF")]), self.ctx)
			r = K.examiner(c, dict(self.ctx, variante=variante), dossier="D")
			return {e["code"] for e in r["constats"]}
		for variante in ("", "A", "B"):
			self.assertFalse(codes(variante))
		p["article"] = "A"
		self.assertFalse(codes("A"))
		for variante in ("", "B"):
			self.assertIn("conformite_absente", codes(variante))

	def test_photo_et_legende_ne_prouvent_pas_un_sigle(self):
		self.ctx.update(images=[dict(legende="CE")], sources=[dict(fichier="photo")])
		c = S.normaliser(dict(titre="Filtre", sections=[dict(titre="Produit", texte="CE", source="S1 photo")]), self.ctx)
		self.assertIn("conformite_absente", {p["code"] for p in K.verifier(c, self.ctx) if p["endroit"] == "sections.0"})
		c["sections"][0]["source"] = "Article M"
		self.assertIn("conformite_absente", {p["code"] for p in K.verifier(c, self.ctx) if p["endroit"] == "sections.0"})

	def test_pas_de_reprise_comme_conformite_et_manuel_limite_aux_rubriques(self):
		self.assertEqual(self.preuve["genre"], "information")
		self.v.update(type_document=S.TYPES[1], statut="Brouillon")
		c = S.normaliser(dict(titre="Filtre", caracteristiques=[dict(self.row, valeur="CE")],
			sections=[dict(titre="Filtration", texte="CE", source="Article M")]), self.ctx)
		points = F.propositions(self.v, c, K.verifier(c, self.ctx))
		self.assertEqual([p["endroit"] for p in points], ["sections.0"])

	def test_suppression_uniquement_avec_le_dossier(self):
		from aquaworld_ia import hooks
		from aquaworld_ia.aquaworld_ia.doctype.dossier_produit.dossier_produit import DossierProduit
		from aquaworld_ia.aquaworld_ia.doctype.confirmation_fiche_produit.confirmation_fiche_produit import ConfirmationFicheProduit

		self.assertIn(F.TABLE, hooks.ignore_links_on_delete)
		with patch.object(frappe, "db", Mock()):
			with self.assertRaises(frappe.PermissionError):
				ConfirmationFicheProduit.on_trash(self.preuve)
			frappe.db.delete.assert_not_called()
			DossierProduit.after_delete(frappe._dict(name="D"))
			self.assertEqual(frappe.db.delete.call_args_list, [
				call(F.TABLE, {"dossier": "D"}), call("Rapport Lot Fiches", {"dossier": "D"})])
