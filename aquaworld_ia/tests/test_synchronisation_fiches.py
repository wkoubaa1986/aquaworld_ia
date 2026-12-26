"""Synchronisation sous les droits du demandeur, avec versions immuables simulées."""

import json
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import redaction, service, structure as S
from aquaworld_ia.documents_produit import synchronisation as Y, validation_agent, variantes as V


class TestSynchronisation(unittest.TestCase):
	def setUp(self):
		self.infos = {a: dict(name=a, item_name="Filtre", attributs=[], description="Pression 8 bar") for a in "ABC"}
		self.d = frappe._dict(article="M", name="D", variantes=[frappe._dict(article=a) for a in self.infos])
		self.ctx = dict(article=dict(name="M", description="Pression 5 bar"), variantes=list(self.infos.values()),
			images=[], sources=[], logo="")
		self.c = S.normaliser(dict(titre="Filtre", sections=[dict(titre="Usage", texte="Eau", source="Article M"),
			dict(titre="Pose", texte="Droite", source="Article M")],
			caracteristiques=[dict(nom="Pression", valeur="5", unite="bar", source="Article M")]), self.ctx)
		self.docs, self.fiches, self.photos = {}, {}, {k: [] for k in self.infos}
		self.m = self.creer("D", V.GENRE, self.c, self.ctx)
		self.m.statut = "Validé"
		self.courante = self.m
		self.modele = None
		self.obs = {}
		for module, nom, f in ((frappe, "has_permission", Mock()), (frappe, "db", Mock()),
				(service, "dossier", Mock(return_value=self.d)), (service, "document", self.lire),
				(service, "nouvelle_version", self.creer), (V, "mere_courante", lambda nom: self.courante),
				(V, "dernieres_fiches", lambda nom: self.fiches), (V, "logo_du_dossier", lambda d: None),
				(V, "lire_modele", lambda d: self.modele), (V.O, "photos_articles", lambda codes: self.photos),
				(V.O, "charger", lambda cles: self.obs), (Y.C, "article_lisible", lambda a: frappe._dict(name=a, check_permission=Mock())),
				(Y.C, "info_article", lambda a: self.infos[a.name]), (Y.gamme_agent, "oublier", Mock()),
				(redaction, "ouvrir", lambda code: (self.d, frappe._dict())), (redaction, "contexte_fiche", lambda d: self.ctx),
				(service, "presentation_actuelle", self.presentation)):
			self.enterContext(patch.object(module, nom, f))
		frappe.db.get_value.side_effect = lambda dt, nom, champ: self.docs[nom][champ]
		p = V.plan(self.d)
		for a in self.infos:
			ctx, c, liens = V.preparer_fiche(self.d, p, a, self.ctx, self.c,
				dict(sections=[], caracteristiques=[], resume="Résumé", points_a_verifier=[]))
			c["sections"][0].update(texte="Eau froide", source="Article " + a)
			c["sections"].insert(0, dict(titre="Ajout manuel", texte="Rincer", source="Article " + a, article=a))
			self.creer("D", V.GENRE, c, ctx, **liens)

	def presentation(self, ctx, *args):
		return dict(ctx, mise_en_page=self.d.mise_en_page) if self.d.mise_en_page else ctx

	def lire(self, nom, *args):
		if nom not in self.docs:
			raise frappe.DoesNotExistError()
		return self.docs[nom]

	def creer(self, d, genre, c, ctx, **kw):
		v = frappe._dict(name=f"V{len(self.docs)}", dossier=d, statut="Brouillon", type_document=genre, langue="fr",
			empreinte_context=S.empreinte(S.contexte_version(ctx)), numero=len(self.docs)+1,
			contexte_json=json.dumps(ctx), contenu_json=json.dumps(c), **kw)
		self.docs[v.name] = v
		if v.variante:
			self.fiches[v.variante] = v
		return v

	def nouvelle(self):
		self.courante = self.creer("D", V.GENRE, self.c, self.ctx)
		self.courante.statut = "Validé"

	def test_rattachement_sans_peremption_et_rejeu(self):
		self.nouvelle()
		r = Y.synchroniser_variantes("M")
		self.assertEqual(r["resume"], {"rattachement": 3})
		self.assertFalse(any(v["a_actualiser"] for v in r["variantes"]))
		self.assertEqual(len(self.docs), 5)
		self.assertEqual(Y.synchroniser_variantes("M", appliquer=1)["succes"], list("ABC"))
		self.assertEqual(self.fiches["A"].version_mere, self.courante.name)
		self.assertEqual(Y.synchroniser_variantes("M", appliquer=1)["resume"], {"a_jour": 3})
		self.assertEqual(len(self.docs), 8)

	def test_partie_commune_avec_correction_ajout_retrait_et_alerte(self):
		avant = json.loads(self.fiches["A"].contenu_json)
		avant["sections"].pop()
		self.fiches["A"].contenu_json = json.dumps(avant)
		self.c["sections"][0]["texte"] = "Eau de ville"
		self.c["sections"][1]["texte"] = "Horizontale"
		self.c["caracteristiques"][0]["valeur"] = "7"
		self.nouvelle()
		r = Y.synchroniser_variantes("M", ["A"], appliquer=1)
		self.assertEqual(r["resume"], {"commune": 1}, r)
		ligne = r["variantes"][0]
		self.assertEqual(ligne["lignes"], dict(reprises=1, adaptees=1, ajoutees=1, retirees=1, a_revoir=1))
		self.assertEqual(ligne["a_revoir"][0]["avant"]["texte"], "Eau")
		self.assertEqual(ligne["a_revoir"][0]["apres"]["texte"], "Eau de ville")
		apres = json.loads(self.fiches["A"].contenu_json)
		self.assertEqual(apres["sections"], [dict(row, article="A") for row in avant["sections"]])
		self.assertEqual(apres["caracteristiques"], self.c["caracteristiques"])
		self.assertEqual(self.fiches["B"].version_mere, self.m.name)

	def test_changement_isole_des_photos_observations_et_donnees(self):
		self.photos["A"] = [dict(empreinte="abc", image="/files/p.jpg", nom="p.jpg")]
		r = Y.synchroniser_variantes("M", appliquer=1)
		self.assertEqual(r["resume"], {"presentation": 1, "a_jour": 2}, r)
		self.assertEqual(r["succes"], ["A"])
		self.obs["abc"] = {"description": "Autre"}
		self.infos["B"]["description"] = "Autre"
		r = Y.synchroniser_variantes("M", appliquer=1)
		self.assertEqual(r["resume"], {"specificites": 2, "a_jour": 1})
		self.assertIn("observations", r["echecs"][0]["raison"])
		self.assertIn("données", r["echecs"][1]["raison"])
		self.assertFalse(r["succes"])

	def test_partiel_sans_faux_rattachement(self):
		self.c["sections"][1]["texte"] = "Nouvelle"
		self.nouvelle()
		self.d.mise_en_page = {"hauteur_photo": 40}
		for attendu in (["A"], []):
			r = Y.synchroniser_variantes("M", ["A"], ["mise_en_page"], 1)
			self.assertEqual(r["succes"], attendu)
			self.assertEqual(self.fiches["A"].version_mere, self.m.name)
		self.assertFalse(Y.synchroniser_variantes("M", ["A"], ["rattachement"], 1)["succes"])
		self.assertEqual(Y.synchroniser_variantes("M", ["A"], ["commune"], 1)["succes"], ["A"])
		self.assertEqual(self.fiches["A"].version_mere, self.courante.name)
		self.assertEqual(Y.synchroniser_variantes("M", ["A"])["resume"], {"a_jour": 1})

	def test_photo_ajoutee_et_observation_corrigee_sur_une_autre_vue(self):
		self.photos["A"] = [dict(empreinte="abc", image="/files/p.jpg", nom="p.jpg")]
		Y.synchroniser_variantes("M", appliquer=1)
		self.photos["A"].append(dict(empreinte="def", image="/files/q.jpg", nom="q.jpg"))
		self.assertEqual(Y.synchroniser_variantes("M", ["A"])["resume"], {"presentation": 1})
		self.obs["abc"] = {"description": "Autre"}
		r = Y.synchroniser_variantes("M", ["A"], appliquer=1)
		self.assertEqual(r["resume"], {"specificites": 1})
		self.assertIn("observations", r["echecs"][0]["raison"])
		self.assertFalse(r["succes"])

	def test_mere_illisible_droits_et_echec_isole(self):
		self.nouvelle()
		self.fiches["A"].version_mere = "absente"
		creer = self.creer

		def sauver(*args, **kw):
			if kw["variante"] == "B":
				raise frappe.PermissionError()
			return creer(*args, **kw)

		with patch.object(service, "nouvelle_version", sauver):
			r = Y.synchroniser_variantes("M", appliquer=1)
		self.assertIn("illisible", r["echecs"][0]["raison"])
		self.assertIn("Accès refusé", r["echecs"][1]["raison"])
		self.assertEqual(r["succes"], ["C"])
		frappe.db.rollback.assert_called_once_with(save_point="synchroniser_fiche")

	def test_modele_protege_et_consignes(self):
		self.modele = self.fiches["A"]
		self.d.consignes_variantes = "Détailler"
		r = Y.synchroniser_variantes("M", appliquer=1)
		self.assertTrue(r["variantes"][0]["protegee"])
		self.assertEqual(r["resume"], {"a_jour": 1, "specificites": 2})
		self.assertFalse(r["succes"])

	def test_derniere_validee_et_changements_sans_effet(self):
		self.ctx["variantes"][1]["description"] = "Sans effet sur A"
		self.ctx["images"] = [{"image": "/files/photo.jpg"}]
		self.nouvelle()
		self.courante.statut = "Brouillon"
		with patch.object(frappe, "get_all", return_value=[self.m]):
			validation_agent.verifier_derniere(self.d, self.fiches["A"])
			self.assertEqual(Y.synchroniser_variantes("M")["mere"], self.m.name)
			self.ctx["article"]["description"] = "Modification commune"
			with self.assertRaisesRegex(ValueError, "dossier"):
				validation_agent.verifier_derniere(self.d, self.fiches["A"])

	def test_ancienne_citation_seule_et_source_mixte(self):
		v = self.fiches["A"]
		contenu = json.loads(v.contenu_json)
		contenu["sections"][1]["source"] = self.m.name + " ; Article A"
		contenu["sections"][2].update(titre="Poses", texte="Abrégé", source=self.m.name)
		v.contenu_json = json.dumps(contenu)
		self.nouvelle()
		r = Y.synchroniser_variantes("M", ["A"], appliquer=1)
		self.assertEqual(r["succes"], ["A"])
		c = json.loads(self.fiches["A"].contenu_json)
		self.assertEqual(c["sections"][2], self.c["sections"][1])
		self.assertEqual(c["sections"][1], dict(contenu["sections"][1], article="A"))

	def test_ancienne_legende_manuelle_conservee_par_contenu(self):
		self.photos["A"] = [dict(empreinte="abc", image="/files/p.jpg", nom="p.jpg")]
		Y.synchroniser_variantes("M", appliquer=1)
		v = self.fiches["A"]
		c = json.loads(v.contenu_json)
		c["legendes"] = ["Légende corrigée"]
		v.contenu_json = json.dumps(c)
		self.photos["A"][0].update(image="/files/vue.jpg", nom="vue.jpg")
		r = Y.synchroniser_variantes("M", appliquer=1)
		self.assertEqual(r["succes"], ["A"])
		self.assertEqual(json.loads(self.fiches["A"].contenu_json)["legendes"], c["legendes"])
