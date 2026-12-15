"""Fiches de variantes, sans site, sans fournisseur et sans les fichiers de travail."""
import copy
import json
import unittest
from unittest.mock import patch

import frappe

from aquaworld_ia.assistant import methode
from aquaworld_ia.documents_produit import service as api, structure as S, variantes as V


class TestVarianteModele(unittest.TestCase):
	def setUp(self):
		self.info = dict(name="CIBLE", item_name="Osmoseur", brand="Marque", description="Débit de 50 GPD",
			attributs=[dict(nom="Marque de membrane", valeur="Alpha"), dict(nom="Option", valeur="UV")])
		self.mere = dict(titre="Gamme", sections=[dict(titre=t, texte=t, source="Article AP-P", article="")
			for t in ["Application", "Équipements communs", "Étapes de filtration", "Installation et entretien"]])
		self.contexte = dict(article=dict(name="AP-P", item_name="Osmoseur"), variantes=[self.info],
			consignes="Pompe de 30 W. Ne pas reprendre les spécifications de la gamme voisine.")
		self.photos = [dict(id="P1", nom="face", image="/files/face.jpg", empreinte="abc", legende="Vue observée")]
		self.ctx = V.contexte_variante(self.contexte, self.info, self.photos, "M", "spec")
		self.modele = V.exemple_modele(dict(titre="AUTRE — Titre court", resume="Débit de 75 GPD",
			sections=[dict(titre=V.TITRE_SPECIFICITES, texte="Douze options", article="AUTRE"),
				dict(titre="Équipements communs et spécifiques", texte="Variante avec équipement", article="AUTRE")],
			caracteristiques=[dict(nom="Marque de membrane", valeur="Autre marque", article="AUTRE")],
			legendes=["Vue d’ensemble"]), "AUTRE", self.mere["sections"])
		self.consignes_variantes = "Si l’option UV est présente, préciser la puissance du module UV de 6 W."
		self.requete = V.requete_specificites(self.contexte, self.mere, self.info, self.photos, {},
			modele=self.modele, consignes=self.consignes_variantes)
		self.data = dict(titre="Osmoseur court", resume="Débit de 50 GPD", specificites="En un paragraphe.",
			rubriques_adaptees=[dict(origine="Équipements communs", titre="Équipement propre", texte="Choisi")],
			caracteristiques=[dict(nom="Marque de membrane", valeur="Alpha", source="Article CIBLE")],
			legendes=["Vue du filtre"])

	def reponse(self, **kw):
		return V.specificites_depuis_reponse({**self.data, **kw}, self.requete, self.info, self.photos, ["AutreMarque"])

	def test_consignes_de_la_mere_et_des_variantes_distinctes(self):
		self.assertEqual(self.requete["consignes"], self.contexte["consignes"])
		self.assertEqual(self.requete["consignes_variantes"], self.consignes_variantes)
		for modele in (False, True):
			self.assertIn("consignes_variantes", V.systeme(modele))
			self.assertNotIn("jamais une preuve technique", V.systeme(modele))

	def test_nombres_des_deux_consignes_avec_et_sans_modele(self):
		lignes = [dict(nom="Pompe", valeur="30", unite="W", source="Fiche du produit — consignes"),
			dict(nom="Module UV", valeur="6", unite="W", source="Consignes des variantes — Article CIBLE")]
		for modele in (self.modele, None):
			with self.subTest(modele=bool(modele)):
				requete = V.requete_specificites(self.contexte, self.mere, self.info, self.photos, {},
					modele=modele, consignes=self.consignes_variantes)
				sans_consignes = dict(requete, consignes="", consignes_variantes="")
				self.assertFalse({6, 30} & V.nombres_connus(sans_consignes))
				spec = V.specificites_depuis_reponse(dict(self.data, caracteristiques=lignes), requete, self.info, self.photos)
				self.assertEqual(spec["caracteristiques"], [dict(c, article="CIBLE") for c in lignes])
				self.assertFalse(spec["points_a_verifier"])

	def test_les_consignes_ne_justifient_pas_une_mention_de_conformite(self):
		self.requete.update(consignes="Ne pas annoncer CE", consignes_variantes="Ne pas annoncer NSF")
		points = self.reponse(resume="Certifié CE et NSF")["points_a_verifier"]
		self.assertIn("CE, NSF", str(points))

	def test_exemple_isole_des_donnees_techniques(self):
		self.assertEqual(self.modele["titre"], "Titre court")
		self.assertEqual(self.modele["rubriques_adaptees"][0]["origine"], "Équipements communs")
		self.assertNotIn("Autre marque", str(self.modele))
		self.assertIn("variante_modele", V.systeme(True))
		self.assertNotIn("variante_modele", V.systeme())
		self.requete["gamme"]["valeurs_attributs"]["Débit"] = ["85 GPD"]
		connus = V.nombres_connus(self.requete)
		self.assertFalse({75, 12, 85} & connus)
		self.assertIn(50, connus)
		with self.assertRaisesRegex(ValueError, "85"):
			self.reponse(resume="Débit de 85 GPD")
		for champ in ("resume", "specificites", "titre"):
			with self.subTest(champ=champ), self.assertRaisesRegex(ValueError, "75"):
				self.reponse(**{champ: "75 GPD"})
		with self.assertRaisesRegex(ValueError, "75"):
			self.reponse(caracteristiques=[dict(nom="Débit", valeur="75", unite="GPD", source="Article CIBLE")])
		self.modele["resume"] = "Certifié NSF"
		self.assertIn("NSF", str(self.reponse(resume="Certifié NSF")["points_a_verifier"]))

	def test_titre_legendes_rubriques_et_lignes_cibles(self):
		c = V.deriver(self.mere, self.ctx, self.reponse(titre="CIBLE — Osmoseur court"))
		self.assertEqual(c["titre"], "CIBLE — Osmoseur court")
		self.assertEqual(c["legendes"], ["Vue du filtre"])
		self.assertEqual(c["sections"][0]["texte"], "En un paragraphe.")
		self.assertEqual(c["sections"][2]["origine"], "Équipements communs")
		self.assertEqual(c["sections"][2]["titre"], "Équipement propre")
		self.assertEqual(c["caracteristiques"][0]["valeur"], "Alpha")
		self.assertFalse(c["points_a_verifier"])
		for valeur in ([], [""], ["a", "b"], ["Marque"], ["Membrane Alpha"], ["AutreMarque"],
				["Vue 2"], ["un deux trois quatre cinq six sept huit neuf"]):
			with self.subTest(legendes=valeur), self.assertRaises(ValueError):
				self.reponse(legendes=valeur)

	def test_sans_modele_empreinte_et_presentation_historiques(self):
		requete = V.requete_specificites(self.contexte, self.mere, self.info, self.photos, {})
		self.assertNotIn("variante_modele", requete)
		self.assertEqual(requete["consignes"], self.contexte["consignes"])
		self.assertEqual(requete["consignes_variantes"], "")
		self.assertIn(30, V.nombres_connus(requete))
		spec = V.specificites_depuis_reponse(self.data, requete, self.info, self.photos)
		c = V.deriver(self.mere, self.ctx, spec)
		self.assertEqual(c["titre"], V.titre_variante(self.info))
		self.assertEqual(c["legendes"], ["Vue observée"])
		self.assertFalse(c["caracteristiques"])
		ancienne = S.empreinte(dict(article=self.info, photos=["abc"], observations={"abc": ""}, commune="", format=3))
		def empreinte(**options):
			return V.empreinte_specifiques(self.info, self.photos, {}, **options)
		self.assertEqual(empreinte(), ancienne)
		self.assertEqual(V.empreinte_variante("M", True, self.info, self.photos, {}),
			S.empreinte(dict(mere="M", validee=True, specifiques=ancienne)))
		self.assertEqual(len({ancienne, empreinte(modele="D1"), empreinte(modele="D2"), empreinte(consignes="Texte")}), 4)

	def test_correction_ancienne_ap_p_apres_validation_de_la_mere(self):
		# Cas réduit des versions 00017 et 00020 antérieures à la clé origine.
		contenu = V.deriver(self.mere, self.ctx, self.reponse(), False, 5)
		contenu["titre"] = "CIBLE — Titre court relu"
		contenu["legendes"] = ["Légende corrigée"]
		contenu["sections"][2].pop("origine")
		contenu["sections"][2]["titre"] = "Équipements communs et spécifiques à la variante"
		contenu["points_a_verifier"].append("Autre point")
		actuel = V.deriver(self.mere, self.ctx, V.reprendre_specificites(contenu, "CIBLE", self.ctx))
		self.assertEqual(actuel["points_a_verifier"], ["Autre point"])
		self.assertEqual(actuel["sections"][2]["origine"], "Équipements communs")
		self.assertEqual([s["titre"] for s in actuel["sections"]], [s["titre"] for s in contenu["sections"]])
		for champ in ("titre", "legendes", "caracteristiques", "resume"):
			self.assertEqual(actuel[champ], contenu[champ])

	def test_correction_remplace_a_sa_place_et_legende_suit_la_photo(self):
		c = V.deriver(self.mere, self.ctx, self.reponse())
		ancien = json.dumps(c)
		c["sections"][2].pop("origine")
		c["sections"][2]["titre"] = "Autre intitulé"
		c["legendes"] = ["Correction"]
		v = frappe._dict(name="V", dossier="D", type_document=V.GENRE, langue="fr", variante="CIBLE",
			contenu_json=ancien, contexte_json=json.dumps(self.ctx))
		with patch.object(frappe.local, "flags", frappe._dict(), create=True), \
				patch.object(api, "document", return_value=v), patch.object(api, "nouvelle_version") as nouvelle:
			api.corriger("V", c)
		spec = V.reprendre_specificites(nouvelle.call_args.args[2], "CIBLE", self.ctx)
		ctx = copy.deepcopy(self.ctx)
		ctx["images"].insert(0, dict(ctx["images"][0], hash="def", legende="Nouvelle image"))
		resultat = V.deriver(self.mere, ctx, spec)
		self.assertEqual(resultat["legendes"], ["Nouvelle image", "Correction"])
		self.assertEqual(resultat["sections"][2]["titre"], "Autre intitulé")
		self.assertEqual(len(resultat["sections"]), 5)

	def test_version_exacte_validee_et_du_dossier(self):
		d = frappe._dict(name="D", variante_modele="V", variantes=[frappe._dict(article="A")])
		v = frappe._dict(name="V", dossier="D", statut="Validé", type_document=V.GENRE, langue="fr", variante="A")
		with patch.object(api, "document", return_value=v) as lire:
			self.assertIs(V.lire_modele(d), v)
			lire.assert_called_once_with("V")
			with patch.object(V.O, "photos_articles") as photos:
				self.assertIn("conservée", V.creer_fiches(d, ["A"], 1, None))
				photos.assert_not_called()
		for champ, valeur in (("dossier", "B"), ("statut", "Brouillon"), ("langue", "en"),
				("variante", ""), ("variante", "B"), ("type_document", S.TYPES[1])):
			with self.subTest(champ=champ), patch.object(api, "document", return_value=frappe._dict(v, **{champ: valeur})):
				with self.assertRaises(ValueError):
					V.lire_modele(d)
		self.assertFalse(methode.a_produire([dict(protegee=True, fiche={"a_actualiser": True})]))

	def test_nouvelle_redaction_identifie_les_legendes_corrigees_par_empreinte(self):
		spec = self.reponse()
		c = V.deriver(self.mere, self.ctx, spec)
		self.ctx["fiche_variante"]["legendes_ia"] = spec["legendes"]
		self.assertEqual(V.corrections_legendes(c, self.ctx), {})
		c["legendes"][0] = "Correction"
		self.assertEqual(V.corrections_legendes(c, self.ctx), {"abc": "Correction"})
		del self.ctx["fiche_variante"]["legendes_ia"]
		self.assertEqual(V.corrections_legendes(c, self.ctx), {"abc": "Correction"})

	def test_diagnostic_cout_de_la_reprise_et_de_la_redaction(self):
		mere = frappe._dict(name="M", statut="Validé")
		ligne = dict(info=self.info, photos=self.photos, lues=1, empreinte_specifiques="spec",
			protegee=False, redaction=dict(variante_modele="D1", consignes_variantes="règles"))
		raison, action, ia = V.diagnostic_variante(self.ctx, ligne, mere)
		self.assertIn("validation", raison)
		self.assertIn("Reprise", action)
		self.assertFalse(ia)
		ligne["empreinte_specifiques"] = "autre"
		raison, action, ia = V.diagnostic_variante(self.ctx, ligne, mere)
		self.assertIn("modèle", raison)
		self.assertIn("consignes", raison)
		self.assertTrue(ia)
		self.assertFalse(V.diagnostic_variante(self.ctx, dict(ligne, protegee=True), mere)[2])

	def test_diagnostic_du_dossier_sans_renvoyer_les_instantanes(self):
		ctx = {"consignes": "nouvelle"}
		v = frappe._dict(name="M", type_document=V.GENRE, langue="fr", empreinte_context="autre")
		ancien = frappe._dict(name="M", contexte_json=json.dumps({"consignes": "ancienne", "preuves": ["texte"]}))
		with patch.object(frappe, "get_list", return_value=[ancien]):
			api.actualisations({}, [v], {V.GENRE: ctx})
		self.assertTrue(v.a_actualiser and v.appel_ia)
		self.assertIn("mère", v.actualisation)
		self.assertIn("consignes", v.raison_actualisation)
		self.assertNotIn("contexte_json", v)
