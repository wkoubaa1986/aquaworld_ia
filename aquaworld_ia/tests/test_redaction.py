import json
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import contexte as C, photos, redaction as R, service, structure as S
from aquaworld_ia.documents_produit import traitement as T, variantes as V, une_page as UP


class TestRedaction(unittest.TestCase):
	def setUp(self):
		self.articles = {
			nom: frappe._dict(name=nom, item_name="Produit " + nom, variant_of="M" if nom.startswith("V") else "",
				description="<p>Débit</p>", attributes=[frappe._dict(attribute="Couleur", attribute_value=nom)])
			for nom in ("M", "V1", "V2", "A")
		}
		self.d = frappe._dict(variantes=[], sources=[], images=[], insert=Mock(), save=Mock())
		self.d.append = lambda k, v: self.d[k].append(frappe._dict(v))
		self.db = self.enterContext(patch.object(frappe, "db", Mock()))
		self.db.get_value.return_value = None
		self.enterContext(patch.object(C, "article_lisible", side_effect=self.articles.__getitem__))
		self.enterContext(patch.object(frappe, "get_list", side_effect=self.liste))
		self.enterContext(patch.object(frappe, "new_doc", return_value=self.d))
		self.enterContext(patch.object(frappe, "has_permission", return_value=True))
		self.enterContext(patch.object(photos, "initiales", return_value=[]))
		self.enterContext(patch.object(R.medias.O, "photos_articles", side_effect=lambda codes: {n: [] for n in codes}))
		self.enterContext(patch.object(C, "lien_woocommerce", return_value={}))
		self.enterContext(patch.object(T, "chat_json", side_effect=AssertionError))
		self.enterContext(patch.object(C, "chat_json_image", side_effect=AssertionError))
		self.versions = []

	def liste(self, dt, **kwargs):
		if dt == "Item":
			codes = ["V1", "V2"] if kwargs["filters"]["variant_of"] == "M" else []
			return codes if kwargs.get("pluck") else [frappe._dict(name=n) for n in codes]
		self.assertEqual(dt, C.DOCUMENT)
		if "name" in kwargs["filters"]:
			return [frappe._dict(name="F", contexte_json="{}")]
		return self.versions

	def tearDown(self):
		self.d.insert.assert_not_called()
		self.d.save.assert_not_called()
		self.db.commit.assert_not_called()

	def test_avant_dossier_simple_et_schema(self):
		r = R.dossier_redaction("A")
		self.assertIsNone(r["dossier"])
		self.assertEqual(r["article"]["description"], "Débit")
		self.assertEqual(r["variantes"], [])
		self.assertEqual(r["versions"], [])
		fiche = S.normaliser({"titre": "A", "sections": [{"titre": "Usage"}]}, R.contexte_fiche(self.d))
		self.assertTrue(set(fiche) <= r["schema"]["properties"].keys())
		self.assertEqual(r["schema"]["properties"]["sections"]["maxItems"], 40)
		self.assertEqual(r["schema"]["required"], ["titre"])
		self.assertNotIn(UP.CONSIGNE, r["regles"]["fiche"])
		self.assertEqual(r["regles"]["variante"], V.systeme())
		json.dumps(r)

	def test_variante_avant_dossier_a_les_choix_de_creation(self):
		with patch.object(service, "presentation_base", return_value={"mises_en_page": {"fiche": {"modele": UP.CLE}}, "entete": ""}):
			r = R.dossier_redaction("V2")
		self.assertEqual(r["article"]["name"], "M")
		self.assertEqual(r["selection"], ["V1", "V2"])
		self.assertEqual(r["variantes"][1]["attributs"][0]["valeur"], "V2")
		self.assertEqual(r["modele"], UP.CLE)
		self.assertIn(UP.CONSIGNE, r["regles"]["fiche"])

	def test_dossier_existant_hors_selection_et_diagnostic_natif(self):
		self.d.update(name="D", article="M", consignes="Produit", consignes_variantes="Options",
			plans={"fiche": ["Utilisation"]}, variantes=[frappe._dict(article="V1")],
			mises_en_page={"variante": {"hauteur_photo_principale": 34}},
			connaissances_generales=1, variante_modele="EX", marque_document="Marque")
		self.db.get_value.return_value = "D"
		self.versions = [frappe._dict(name=n, langue="fr", type_document=V.GENRE, empreinte_context="avant") for n in ("F", "F0")]
		with patch.object(service, "dossier", return_value=self.d), patch.object(R, "TAILLE_PAGE", 1), \
				patch("aquaworld_ia.documents_produit.marques.logo", return_value={}):
			r = R.dossier_redaction("M")
			suite = R.dossier_redaction("V2", r["debut_suivant"])
		self.assertFalse(suite["variantes"][0]["selectionne"])
		self.assertEqual(r["marque"], "Marque")
		self.assertEqual(r["consignes_variantes"], "Options")
		self.assertEqual(r["mise_en_page_variantes"]["hauteur_photo"], 34)
		self.assertEqual(r["mise_en_page"]["hauteur_photo"], 65)
		self.assertEqual(r["plan"][0]["titre"], "Utilisation")
		self.assertIn(T.PL.CONSIGNE, r["regles"]["fiche"])
		self.assertIn(T.CONNAISSANCES_GENERALES, r["regles"]["fiche"])
		self.assertEqual(r["regles"]["variante"], V.systeme(True))
		self.assertEqual(len(r["versions"]), 1)
		self.assertTrue(r["versions"][0]["a_actualiser"])

	def test_refus_et_pagination(self):
		with self.assertRaises(ValueError):
			R.dossier_redaction("A", False)
		self.db.get_value.return_value = "D"
		with patch.object(service, "dossier", side_effect=frappe.PermissionError), self.assertRaises(frappe.PermissionError):
			R.dossier_redaction("M")


class TestFichesValidees(unittest.TestCase):
	def setUp(self):
		self.docs = [frappe._dict(name=n, dossier="D", type_document=V.GENRE, statut="Validé", titre="Filtre",
			numero=1, variante=variante, langue=langue, rtl=0, contexte_json=json.dumps({
				"article": {"name": "A"}, "mise_en_page": {"modele": UP.CLE, "qr_url": "https://exemple.invalid/a"},
				"entete": {"nom": "Bandeau"}, "plan": [{"titre": "Usage", "sous": []}]}),
			contenu_json=json.dumps({"sections": [{"titre": "Entretien", "texte": "## Rinçage\nRincer"}]}))
			for n, variante, langue in (("F1", "V", "fr"), ("F2", None, "ar"), ("F3", None, "fr"), ("F4", "X", "fr"))]
		self.enterContext(patch.object(frappe, "get_list", side_effect=self.liste))
		self.enterContext(patch.object(service, "dossier", return_value=frappe._dict(article="A")))
		self.enterContext(patch.object(C, "article_lisible", side_effect=self.article))

	def article(self, code):
		if code == "X":
			raise frappe.PermissionError()
		return frappe._dict(item_name="Produit " + code, item_group="Filtres")

	def liste(self, dt, filters, fields, order_by, limit_start, limit_page_length):
		self.assertEqual(dt, C.DOCUMENT)
		self.assertEqual(filters, {"statut": "Validé", "type_document": V.GENRE})
		return self.docs[limit_start:limit_start + limit_page_length]

	def test_recherche_contenu_groupe_modele_et_droits(self):
		with patch.object(R, "TAILLE_PAGE", 2):
			r = R.fiches_validees(texte="RINÇAGE", groupe="Filtres", format_fiche=UP.CLE, limite=1)
			self.assertEqual([x["document"] for x in r["fiches"]], ["F1"])
			self.assertEqual(r["debut_suivant"], 1)
			suite = R.fiches_validees(format_fiche=UP.CLE, debut=1)
		self.assertEqual([x["document"] for x in suite["fiches"]], ["F3"])
		self.assertIsNone(suite["debut_suivant"])
		self.assertNotIn("contexte_json", suite["fiches"][0])
		self.assertEqual(R.fiches_validees(format_fiche="detaillee")["fiches"][0]["document"], "F2")
		self.assertEqual(R.fiches_validees(groupe="Autre")["fiches"], [])
		self.assertEqual(R.fiches_validees(texte="sections")["fiches"], [])
		with self.assertRaises(ValueError):
			R.fiches_validees(limite=1000)

	def test_exemple_fige_et_plan_effectivement_redige(self):
		fiche = self.docs[0]
		with patch.object(service, "document", return_value=fiche):
			r = R.exemple("F1")
			self.assertEqual(r["plan_prevu"][0]["titre"], "Usage")
			self.assertEqual(r["plan"], [{"titre": "Entretien", "sous": ["Rinçage"]}])
			self.assertEqual(r["presentation"]["entete"], "Bandeau")
			self.assertNotIn("qr_url", r["presentation"]["base_reutilisable"])
			self.assertIn("qr_url", r["presentation"]["mise_en_page"])
			fiche.statut = "Brouillon"
			with self.assertRaises(ValueError):
				R.exemple("F1")
