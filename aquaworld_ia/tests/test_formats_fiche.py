import json
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.aquaworld_ia.doctype.format_fiche.format_fiche import FormatFiche
from aquaworld_ia.documents_produit import formats as F, mise_en_page as M, structure as S


class TestFormat(unittest.TestCase):
	def test_disposition_variante_facultative_dans_le_json_du_format(self):
		mise = {"hauteur_photo_principale": 40, "qr_url": "https://exemple.invalid/a", "photo_grande": "/files/a.jpg"}
		f = F.normaliser({"nom": "Deux", "mise_en_page_variantes": mise})
		champs = F.champs_doc(f)
		self.assertNotIn("mise_en_page_variantes", champs)
		self.assertEqual(F.valeurs_doc(frappe._dict(champs)), f)
		self.assertEqual(f["mise_en_page_variantes"], M.normaliser({"hauteur_photo": 40}))
		ancien = F.normaliser({"nom": "Un"})
		self.assertNotIn("mise_en_page_variantes", ancien)
		self.assertNotIn("variante", json.loads(F.champs_doc(ancien)["mise_en_page"]))
		with self.assertRaises(ValueError):
			F.normaliser({"nom": "Manuel", "type_document": S.TYPES[1], "mise_en_page_variantes": mise})

	def test_aller_retour_sans_donnees_de_produit(self):
		valeurs = F.normaliser({"nom": "  Filtre ", "modele": "une_page", "plan": [" Usage "],
			"categories": [" Débit", "débit"], "regles": "Concis", "entete": "Officiel",
			"mise_en_page": {"qr_url": "https://exemple.invalid/a", "qr_legende": "Voir A", "qr_taille": 17,
				"photo_grande": "/files/a.jpg", "largeurs_photos": {"/files/a.jpg": 50}}})
		self.assertEqual(valeurs["mise_en_page"], M.normaliser({"modele": "une_page", "qr_taille": 17}))
		self.assertEqual(valeurs["plan"], [{"titre": "Usage", "sous": []}])
		self.assertEqual(valeurs["categories"], ["Débit"])
		self.assertEqual(F.valeurs_doc(frappe._dict(F.champs_doc(valeurs))), valeurs)

	def test_refus_et_valeurs_initiales(self):
		self.assertEqual(F.normaliser({"nom": "Test"})["categories"], list(S.CATEGORIES_DEFAUT))
		for v in ({"modele": "inconnu"}, {"actif": 2}, {"nom": " "}, {"plan": ["A", "A"]},
				{"mise_en_page": {"largeur_photo": 1}}, {"defaut": True}, {"categories": [{}]}):
			with self.subTest(v=v), self.assertRaises(ValueError):
				F.normaliser({"nom": "Test", **v})

	def test_controle_entete_et_refus_de_modification(self):
		doc = frappe._dict(F.champs_doc(F.normaliser({"nom": "F", "entete": "E"})))
		doc.update(is_new=Mock(return_value=True), flags=frappe._dict(nouveau_format=True))
		with patch("aquaworld_ia.documents_produit.entetes.instantane", side_effect=frappe.PermissionError), \
				self.assertRaises(frappe.PermissionError):
			FormatFiche.validate(doc)
		doc.is_new.return_value = False
		with patch.object(frappe, "throw", side_effect=ValueError), self.assertRaises(ValueError):
			FormatFiche.validate(doc)


class TestVersions(unittest.TestCase):
	def test_nouvelle_version_et_edition_concurrente(self):
		valeurs = F.normaliser({"nom": "Filtre", "plan": ["Usage"]})
		avant = {**valeurs, **F.reference("Filtre · v1")}
		doc = frappe._dict(flags=frappe._dict(), insert=Mock(), name="Filtre · v2")
		with patch.object(F, "dernier", return_value=avant), patch.object(frappe, "has_permission"), \
				patch.object(frappe, "get_doc", return_value=doc) as creation:
			self.assertTrue(F.version_suivante(valeurs, avant["id"], True)["inchange"])
			nouveau = {**valeurs, "regles": "Concis"}
			self.assertFalse(F.version_suivante(nouveau, avant["id"])["applique"])
			for identifiant in (None, "Filtre · v0"):
				with self.assertRaises(ValueError):
					F.version_suivante(nouveau, identifiant, True)
			creation.assert_not_called()
			r = F.version_suivante(nouveau, avant["id"], True)
			self.assertEqual(creation.call_args.args[0]["version_format"], 2)
			doc.insert.assert_called_once_with()
			self.assertEqual(r["format"]["version"], 2)
			self.assertEqual(avant["regles"], "")

	def test_empreinte_sans_format_et_heritage(self):
		from aquaworld_ia.documents_produit import variantes as V

		ctx = {"article": {"name": "P"}}
		fiche = M.appliquer(ctx, {}, V.GENRE)
		self.assertEqual(S.empreinte(fiche), S.empreinte(ctx))
		self.assertNotIn("format_fiche", fiche)
		d = {"format_fiche": "Filtre · v1"}
		self.assertEqual(M.appliquer(ctx, d, S.TYPES[1]), ctx)
		mere = M.appliquer(ctx, d, V.GENRE)
		v = V.contexte_variante(mere, {"name": "V"}, [], "DOC", "empreinte")
		d["format_fiche"] = "Filtre · v2"
		self.assertEqual(v["format_fiche"], {"id": "Filtre · v1", "nom": "Filtre", "version": 1})
		self.assertNotEqual(S.empreinte(mere), S.empreinte(M.appliquer(ctx, d, V.GENRE)))


class TestApplication(unittest.TestCase):
	def setUp(self):
		self.f = {**F.normaliser({"nom": "Filtre", "modele": "une_page", "plan": ["Usage", "Pose"],
			"categories": ["Dimensions", "Matière"], "regles": "Concis"}), **F.reference("Filtre · v2")}
		self.d = frappe._dict(name="D", article="A", modified="hier", check_permission=Mock(), save=Mock(),
			consignes="Conserver", consignes_variantes="Aussi", variantes=["V"], plans={"manuel": ["Pose"]},
			mises_en_page={"fiche": {"qr_url": "https://exemple.invalid/a", "photo_grande": "/files/a.jpg"},
				"manuel": {"taille_police": 12}})
		self.enterContext(patch.object(F, "lire", return_value=self.f))
		self.dernier = self.enterContext(patch.object(F, "dernier", return_value=self.f))

	def test_variante_distincte_puis_retour_a_la_mere(self):
		from aquaworld_ia.documents_produit import service

		d = self.d
		disposition = M.normaliser({"style_galerie": "grille", "nombre_colonnes_galerie": 4, "taille_qr_code": 32})
		self.f["mise_en_page_variantes"] = disposition
		r = F.appliquer(d, self.f["id"])
		self.assertEqual(r["changements"]["mise_en_page_variantes"], {"actuel": None, "attendu": disposition})
		self.assertNotIn("variante", d.mises_en_page)
		F.affecter(d, self.f)
		self.assertEqual(F.ecarts(d, self.f), {})
		ctx = {"variante": "V", "images": [], "article": {"name": "A", "brand": ""}}
		with patch("aquaworld_ia.documents_produit.entetes.instantane", return_value={}), \
				patch("aquaworld_ia.documents_produit.marques.effective", return_value="autre"):
			v = service.presentation_actuelle(ctx, d, S.TYPES[0], "V")
		self.assertEqual(v["mise_en_page"]["qr_url"], "https://exemple.invalid/a")
		self.assertEqual(M.de_base(v["mise_en_page"]), disposition)
		self.assertEqual(M.pour_document(d, S.TYPES[0])["modele"], "une_page")
		self.assertEqual(M.pour_document(d, S.TYPES[1])["taille_police"], 12)
		c = {"sections": [{"titre": x, "texte": "Texte"} for x in ("Usage", "Pose")]}
		self.assertTrue(F.conformite(self.f, c, v, 2)["conforme"])
		del self.f["mise_en_page_variantes"]
		self.assertFalse(F.conformite(self.f, c, v, 2)["conforme"])
		self.assertIsNone(F.ecarts(d, self.f)["mise_en_page_variantes"]["attendu"])
		F.affecter(d, self.f)
		self.assertNotIn("variante", M.configuration(d.mises_en_page))
		self.assertEqual(M.pour_document(d, S.TYPES[0], "V"), M.pour_document(d, S.TYPES[0]))

	def test_apercu_puis_application_et_ecarts(self):
		d = self.d
		avant = dict(d)
		r = F.appliquer(d, self.f["id"])
		self.assertIn("plan", r["changements"])
		self.assertEqual(avant, d)
		d.save.assert_not_called()
		F.appliquer(d, self.f["id"], 1, "hier")
		d.save.assert_called_once()
		self.assertEqual(F.diagnostic(d)["ecarts"], {})
		self.assertEqual((d.consignes, d.consignes_variantes, d.variantes), ("Conserver", "Aussi", ["V"]))
		self.assertEqual(json.loads(d.plans)["manuel"][0]["titre"], "Pose")
		pages = json.loads(d.mises_en_page)
		self.assertEqual(pages["manuel"]["taille_police"], 12)
		self.assertEqual(pages["fiche"]["photo_grande"], "/files/a.jpg")
		self.assertIn("qr_url", pages["fiche"])
		pages["fiche"]["taille_police"] = 11
		d.mises_en_page = pages
		self.dernier.return_value = {**self.f, **F.reference("Filtre · v3")}
		self.assertIn("mise_en_page", F.diagnostic(d)["ecarts"])
		self.assertTrue(F.diagnostic(d)["ancienne_version"])
		with self.assertRaises(ValueError):
			F.appliquer(d, self.f["id"], 1, "hier")

	def test_refus_concurrence_et_inactif(self):
		for date in (None, "avant-hier"):
			with self.assertRaises(frappe.TimestampMismatchError):
				F.appliquer(self.d, self.f["id"], 1, date)
		self.f["actif"] = 0
		with self.assertRaises(ValueError):
			F.appliquer(self.d, self.f["id"])
		self.d.save.assert_not_called()

	def test_conformite_plan_categories_modele_et_pages(self):
		c = {"sections": [{"titre": x, "texte": "Texte"} for x in ("Usage", "Pose")],
			"caracteristiques": [{"categorie": x} for x in self.f["categories"]]}
		ctx = {"mise_en_page": self.f["mise_en_page"]}
		self.assertTrue(F.conformite(self.f, c, ctx, 1)["conforme"])
		for pages in (None, 0, 2):
			self.assertFalse(F.conformite(self.f, c, ctx, pages)["conforme"])
		self.assertFalse(F.conformite(self.f, c, ctx, 1, "ar", True)["conforme"])
		c["sections"].reverse()
		c["caracteristiques"].reverse()
		c["caracteristiques"].append({"categorie": "Autre"})
		self.assertGreaterEqual(len(F.conformite(self.f, c, {}, 1)["ecarts"]), 5)

	def test_fiches_anciennes_hors_archives_et_droits(self):
		from aquaworld_ia.documents_produit import service, contexte as C

		def fiche(nom, variante="", statut="Validé", version=1):
			return frappe._dict(name=nom, variante=variante, dossier="D", statut=statut, langue="fr",
				contexte_json=json.dumps({"format_fiche": F.reference(f"Filtre · v{version}")}))

		lot = [fiche("F3", statut="Brouillon", version=2), fiche("F2"), fiche("F1"), fiche("V2", "V"),
			fiche("V1", "V"), fiche("X", "interdit")]
		with patch.object(frappe, "get_list", return_value=lot), patch.object(service, "dossier", return_value=self.d), \
				patch.object(C, "article_lisible", side_effect=[True, frappe.PermissionError]):
			self.assertEqual([x["document"] for x in F.anciennes("Filtre")["fiches"]], ["F2", "V2"])

	def test_variante_change_sans_faire_des_regles_une_preuve(self):
		from aquaworld_ia.documents_produit import variantes as V

		base = V.base_variante("F", True, "S")
		self.assertNotIn("format_fiche", base)
		self.assertNotEqual(base, V.base_variante("F", True, "S", format_fiche=self.f["id"]))
		self.assertNotIn(999, V.nombres_connus({"regles_format": "999 mots"}))


class TestBibliotheque(unittest.TestCase):
	def setUp(self):
		self.f = {**F.normaliser({"nom": "Petit", "modele": "une_page"}), **F.reference("Petit · v1")}
		self.enterContext(patch.object(F, "lire", return_value=self.f))
		self.enterContext(patch.object(F, "catalogue", return_value=[self.f]))

	def test_creation_depuis_exemple_et_refus_de_copier_les_preuves(self):
		from aquaworld_ia.documents_produit import redaction

		exemple = {"format_fiche": "detaillee", "presentation": {"base_reutilisable": {}, "entete": ""},
			"plan": [{"titre": "Pose"}], "categories": ["Usages"], "contenu": {"resume": "Ne pas reprendre"}}
		with patch.object(redaction, "exemple", return_value=exemple), patch.object(F, "dernier", return_value=None), \
				patch.object(frappe, "has_permission"):
			r = F.enregistrer({"nom": "Nouveau"}, document="D")
		self.assertNotIn("Ne pas reprendre", str(r))
		self.assertEqual(r["format"]["plan"][0]["titre"], "Pose")
		self.assertEqual(r["format"]["categories"], ["Usages"])
		self.assertFalse(r["applique"])

	def test_ressemblance_et_modification_partielle(self):
		v = {"nom": "Copie", "modele": "une_page"}
		with patch.object(F, "version_suivante") as creer:
			self.assertFalse(F.enregistrer(v, appliquer=1)["applique"])
			v["mise_en_page"] = {"couleur": "#111111"}
			r = F.enregistrer(v, appliquer=1)
			self.assertEqual(r["proches"][0]["differences"], ["couleur"])
			creer.assert_not_called()
			F.enregistrer(v, appliquer=1, distinct_de=self.f["id"])
			creer.assert_called_once()
			F.enregistrer({"actif": 0}, precedente=self.f["id"], appliquer=1)
			self.assertEqual(creer.call_args.args[0]["modele"], "une_page")
			self.assertEqual(creer.call_args.args[0]["actif"], 0)

	def test_defaut_protege_et_interdit_dans_les_valeurs(self):
		from aquaworld_ia.aquaworld_ia.doctype.aquaworld_ia_reglages.aquaworld_ia_reglages import AquaworldIAReglages

		with self.assertRaises(ValueError):
			F.enregistrer({"nom": "Nom", "format_fiche_defaut": "Petit · v1"}, appliquer=1)
		reglages = frappe._dict(format_fiche_defaut=self.f["id"], get_doc_before_save=lambda: {})
		with patch.object(frappe, "only_for", side_effect=frappe.PermissionError) as garde, \
				self.assertRaises(frappe.PermissionError):
			AquaworldIAReglages.validate(reglages)
		garde.assert_called_once_with("System Manager")

	def test_dossier_neuf_avec_defaut_fige_et_plus_de_250_variantes(self):
		from aquaworld_ia.documents_produit import photos, service, contexte as C

		d = frappe._dict(variantes=[])
		d.append = lambda k, v: d[k].append(v)
		base = {"format_fiche": self.f["id"], "mises_en_page": {}, "entete": ""}
		with patch.object(service, "presentation_base", return_value=base), patch.object(frappe, "new_doc", return_value=d), \
				patch.object(C, "variantes_disponibles", return_value=[{"name": str(i)} for i in range(251)]), \
				patch.object(photos, "initiales", return_value=[]), patch.object(C, "lien_woocommerce", return_value={}):
			service.dossier_initial(frappe._dict(name="P"), frappe._dict(name="250"))
		self.assertEqual(d.variantes, [{"article": "250"}])
		self.assertEqual(d.format_fiche, self.f["id"])
		self.assertEqual(json.loads(d.mises_en_page)["fiche"]["modele"], "une_page")


class TestEcran(unittest.TestCase):
	def test_catalogue_filtre_apres_revision(self):
		lignes = [frappe._dict(name="A · v2", nom="A", actif=0), frappe._dict(name="A · v1", nom="A", actif=1),
			frappe._dict(name="B · v1", nom="B", actif=1)]
		with patch.object(frappe, "get_list", return_value=lignes):
			self.assertEqual([x["nom"] for x in F.consulter()["formats"]], ["B"])
			self.assertEqual(F.consulter(inactifs=1)["formats"][0]["id"], "A · v2")

	def test_assistant_necrit_quapres_confirmation(self):
		from aquaworld_ia.assistant import actions
		from aquaworld_ia.documents_produit import service

		d = frappe._dict(name="D", titre="A", modified="hier")
		identifiant = "F · v1"
		r = {"changements": {"plan": {}, "mise_en_page_variantes": {}}, "modifie_le": "hier", "format": {"id": identifiant}, "note": "Note"}
		with patch.object(actions, "_dossier_libre", return_value=d), patch.object(F, "appliquer", return_value=r) as voir, \
				patch.object(service, "appliquer_format") as ecrire:
			carte = actions._verifier("appliquer_format", {"nom": "D", "format_fiche": identifiant})
			self.assertIn("présentation des variantes", str(carte["lignes"]))
			voir.assert_called_once_with(d, identifiant)
			ecrire.assert_not_called()
			actions._executer("appliquer_format", carte["params"])
			ecrire.assert_called_once_with("D", identifiant, 1, "hier")


class TestDepart(unittest.TestCase):
	def test_patch_rejouable_sans_reecriture_ni_rattachement(self):
		from aquaworld_ia.patches import formats_fiche as patch_formats

		bibliotheque = {}

		def ajouter(valeurs, appliquer):
			self.assertTrue(appliquer)
			self.assertNotIn(valeurs["nom"], bibliotheque)
			bibliotheque[valeurs["nom"]] = F.normaliser(valeurs)

		base = {"mises_en_page": {"fiche": {"modele": "une_page", "qr_url": "https://exemple.invalid/a",
			"photo_grande": "/files/a.jpg", "couleur": "#CAB123"}}, "entete": "Officiel",
			"format_fiche": "Autre · v1"}
		with patch.object(patch_formats.service, "presentation_base", return_value=base), \
				patch.object(patch_formats.service, "categories_caracteristiques", return_value=["Exemple"]), \
				patch.object(F, "dernier", side_effect=bibliotheque.get), patch.object(F, "version_suivante", side_effect=ajouter), \
				patch.object(F, "affecter", side_effect=AssertionError), patch.object(frappe, "db", Mock()):
			patch_formats.execute()
			bibliotheque["Fiche détaillée"]["description"] = "Adaptée"
			patch_formats.execute()
			self.assertEqual(frappe.db.mock_calls, [])
		self.assertEqual(set(bibliotheque), {"Fiche détaillée", "Fiche 1 page"})
		self.assertEqual(bibliotheque["Fiche détaillée"]["description"], "Adaptée")
		for modele, nom in M.MODELES.items():
			f = bibliotheque[nom]
			self.assertEqual(f["mise_en_page"], M.normaliser({"modele": modele, "couleur": "#CAB123"}))
			self.assertEqual(f["entete"], "Officiel")
			self.assertEqual(f["categories"], ["Exemple"])
			self.assertTrue(f["regles"])
